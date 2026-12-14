import asyncio
import json
import logging
import os
import re
import time
from dataclasses import dataclass
from hashlib import sha256

import httpx

from provider import InvalidCompletion, ProviderError, inference_schema


logger = logging.getLogger("uvicorn.error.yandex_cloud")
DEFAULT_BASE_URL = "https://ai.api.cloud.yandex.net/v1"
CATALOG_TTL = 300
MODEL_PATH = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._/-]{0,117}(?:@[a-zA-Z0-9_-]+)?")
NON_TEXT_PREFIXES = ("speech-", "tts-", "audio-", "realtime-", "text-embeddings", "aliceai-image-")
REASONING_MODELS = {"deepseek-v4.1-flash", "glm-5.4", "qwen3.6-35b-a3b"}
REASONING_TOKEN_RESERVE = 4_608
REVIEW_SCHEMAS = {"LessonFindings", "TaskSolutions"}
MODEL_NAMES = {
    "aliceai-llm": "Alice AI LLM",
    "aliceai-llm-flash": "Alice AI LLM Flash",
    "deepseek-v4.1-flash": "DeepSeek V4.1 Flash",
    "glm-5.4": "GLM 5.4",
    "qwen3.6-35b-a3b": "Qwen3.6 35B",
    "yandexgpt-5.1": "YandexGPT 5.1 Pro",
    "yandexgpt-5-pro": "YandexGPT 5 Pro",
    "yandexgpt/latest": "YandexGPT 5 Pro",
    "yandexgpt/rc": "YandexGPT 5.1 Pro",
}
FORMATS = ("json_schema", "json_object", "text")
FORMAT_ERROR = re.compile(r"response[ _-]?format|json[ _-]?(schema|object)|structured[ _-]?outputs?", re.IGNORECASE)


class RejectedResponseFormat(ProviderError):
    pass


@dataclass(frozen=True)
class YandexModel:
    id: str
    uri: str
    name: str


@dataclass(frozen=True)
class ChatReply:
    content: str
    reason: str | None
    refused: bool
    output_tokens: int | None


def _read_model(uri: object, folder_id: str) -> YandexModel | None:
    prefix = f"gpt://{folder_id}/"
    if not isinstance(uri, str) or not uri.startswith(prefix):
        return None
    path = uri.removeprefix(prefix)
    bare_path = path.partition("@")[0]
    if (
        len(path) > 120 or not MODEL_PATH.fullmatch(path)
        or any(part in {"", ".", ".."} for part in bare_path.split("/"))
        or bare_path.lower().startswith(NON_TEXT_PREFIXES)
    ):
        return None
    name = MODEL_NAMES.get(bare_path, MODEL_NAMES.get(bare_path.removesuffix("/latest"), path))
    if path != bare_path and name != path:
        name = f"{name} · {path.partition('@')[2]}"
    return YandexModel(f"yandex:{path}", uri, name)


class YandexCloud:
    """The folder, credentials and model catalogue shared by all Yandex sessions."""

    def __init__(
        self, api_key: str, folder_id: str, *, temperature: float = 0.25,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key or any(char.isspace() for char in api_key) or not api_key.isascii():
            raise ValueError("Укажите API-ключ Yandex Cloud одной строкой.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", folder_id):
            raise ValueError("Укажите идентификатор каталога Yandex Cloud.")
        if not 0 <= temperature <= 2:
            raise ValueError("YANDEX_CLOUD_TEMPERATURE должна быть от 0 до 2.")
        self.folder_id = folder_id
        self.temperature = temperature
        self._headers = {"Authorization": f"Api-Key {api_key}", "x-data-logging-enabled": "false"}
        self._client = client if client is not None else httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=10.0))
        self._model_lock = asyncio.Lock()
        self._completion_limit = asyncio.Semaphore(3)
        self._models: tuple[YandexModel, ...] = ()
        self._models_expires_at = 0.0
        self._formats: dict[tuple[str, str], str] = {}

    @classmethod
    def from_env(cls) -> "YandexCloud | None":
        key = os.getenv("YANDEX_CLOUD_API_KEY", "").strip()
        folder = os.getenv("YANDEX_CLOUD_FOLDER_ID", "").strip()
        if not key and not folder:
            return None
        if not key or not folder:
            raise ValueError("Для Yandex Cloud укажите API-ключ и идентификатор каталога.")
        return cls(
            key, folder,
            temperature=float(os.getenv("YANDEX_CLOUD_TEMPERATURE", "").strip() or "0.25"),
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def list_models(self) -> list[YandexModel]:
        async with self._model_lock:
            if time.monotonic() >= self._models_expires_at:
                response = await self._request("GET", "models", project_header="OpenAI-Project", timeout=8.0)
                self._check_status(response, catalogue=True)
                try:
                    entries = response.json()["data"]
                    if not isinstance(entries, list):
                        raise ValueError("Invalid model list")
                except (KeyError, TypeError, ValueError) as exc:
                    raise ProviderError("Yandex Cloud вернул каталог моделей в неожиданном формате.") from exc

                models = {}
                for entry in entries:
                    if isinstance(entry, dict) and (model := _read_model(entry.get("id"), self.folder_id)):
                        models[model.id] = model
                self._models = tuple(sorted(models.values(), key=lambda item: (item.name.casefold(), item.id)))
                self._models_expires_at = time.monotonic() + CATALOG_TTL
            return list(self._models)

    def for_model(self, model: YandexModel) -> "YandexChat":
        return YandexChat(cloud=self, model=model)

    async def _request(self, method: str, endpoint: str, *, project_header: str, **kwargs) -> httpx.Response:
        try:
            return await self._client.request(
                method, f"{DEFAULT_BASE_URL}/{endpoint}",
                headers={**self._headers, project_header: self.folder_id},
                follow_redirects=False, **kwargs,
            )
        except httpx.TimeoutException as exc:
            raise ProviderError("Yandex Cloud не ответил вовремя. Повторите запрос.", 504) from exc
        except httpx.RequestError as exc:
            logger.warning("Yandex Cloud transport error: %s", type(exc).__name__)
            raise ProviderError("Не удалось подключиться к Yandex Cloud. Проверьте соединение с сетью.") from exc

    async def stream_completion(self, payload: dict) -> tuple[httpx.Response, ChatReply | None]:
        headers = {**self._headers, "OpenAI-Project": self.folder_id, "Accept": "text/event-stream"}
        try:
            async with self._completion_limit:
                async with self._client.stream(
                    "POST", f"{DEFAULT_BASE_URL}/chat/completions", headers=headers, json=payload, follow_redirects=False,
                ) as response:
                    if not response.is_success:
                        await response.aread()
                        return response, None
                    media_type = response.headers.get("content-type", "").partition(";")[0].strip().lower()
                    if media_type == "text/event-stream":
                        return response, await _read_stream(response)
                    await response.aread()
                    return response, _read_completion(response)
        except httpx.TimeoutException as exc:
            raise ProviderError("Yandex Cloud не ответил вовремя. Повторите запрос.", 504) from exc
        except httpx.RequestError as exc:
            logger.warning("Yandex Cloud completion stream interrupted: %s", type(exc).__name__)
            raise ProviderError("Соединение с Yandex Cloud прервалось во время генерации. Повторите запрос.") from exc

    @staticmethod
    def _check_status(response: httpx.Response, *, catalogue: bool = False) -> None:
        if response.is_success:
            return
        status = response.status_code
        if status in {401, 403}:
            scope = "yc.ai.models.viewer" if catalogue else "yc.ai.foundationModels.execute"
            raise ProviderError(f"Yandex Cloud отклонил запрос. Проверьте ключ, каталог и разрешение {scope}.", 503)
        if status == 404 and not catalogue:
            raise ProviderError("Выбранная модель недоступна в каталоге Yandex Cloud.", 422)
        if status == 402:
            raise ProviderError("Yandex Cloud отклонил запрос. Проверьте условия оплаты и доступные ресурсы.", 402)
        if status == 429:
            raise ProviderError("Достигнут лимит запросов Yandex Cloud. Повторите попытку позже.", 429)
        logger.warning("Yandex Cloud HTTP status: %d", status)
        action = "загрузить каталог моделей" if catalogue else "сгенерировать материал выбранной моделью"
        raise ProviderError(f"Yandex Cloud не смог {action}. Повторите попытку позже.")


def _output_tokens(usage: object) -> int | None:
    count = usage.get("completion_tokens") if isinstance(usage, dict) else None
    return count if type(count) is int and count >= 0 else None


def _read_completion(response: httpx.Response) -> ChatReply:
    try:
        data = response.json()
        choice = data["choices"][0]
        message = choice["message"]
        content = message.get("content") or ""
        if not isinstance(content, str):
            raise TypeError("Invalid completion content")
        return ChatReply(content, choice.get("finish_reason"), bool(message.get("refusal")), _output_tokens(data.get("usage")))
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:
        raise InvalidCompletion("Модель Yandex Cloud вернула материал в неожиданном формате. Повторите запрос.") from exc


async def _read_stream(response: httpx.Response) -> ChatReply:
    chunks: list[str] = []
    lines: list[str] = []
    reason = None
    refused = False
    output_tokens = None
    try:
        async for line in response.aiter_lines():
            if line.startswith("data:"):
                lines.append(line[5:].removeprefix(" "))
            if line or not lines:
                continue
            data = "\n".join(lines)
            lines.clear()
            if data.strip() == "[DONE]":
                return ChatReply("".join(chunks), reason, refused, output_tokens)
            event = json.loads(data)
            if "error" in event:
                error = event["error"]
                message = error.get("message", "") if isinstance(error, dict) else ""
                if isinstance(message, str) and FORMAT_ERROR.search(message[:2000]) and (
                    error.get("type") == "invalid_request_error" or "InvalidArgument" in message[:2000]
                ):
                    raise RejectedResponseFormat("Модель Yandex Cloud отклонила формат учебного материала.")
                raise ProviderError("Yandex Cloud сообщил об ошибке во время генерации. Повторите запрос.")
            count = _output_tokens(event.get("usage"))
            if count is not None:
                output_tokens = count
            for choice in event.get("choices", []):
                reason = choice.get("finish_reason") or reason
                delta = choice.get("delta") or {}
                refused = refused or bool(delta.get("refusal"))
                content = delta.get("content")
                if content is not None:
                    if not isinstance(content, str):
                        raise TypeError("Invalid completion chunk")
                    chunks.append(content)
    except (AttributeError, TypeError, ValueError) as exc:
        raise InvalidCompletion("Yandex Cloud передал повреждённый ответ. Повторите запрос.") from exc
    raise ProviderError("Соединение с Yandex Cloud прервалось до завершения генерации. Повторите запрос.")


def _parse_completion(reply: ChatReply) -> dict:
    if reply.reason == "length":
        raise ProviderError("Выбранная модель Yandex Cloud достигла ограничения длины ответа. Уменьшите объём запроса.")
    if reply.reason == "content_filter" or reply.refused:
        raise ProviderError("Модель Yandex Cloud отклонила содержание запроса. Уточните формулировку.", 422)
    try:
        if reply.reason not in (None, "stop"):
            raise ValueError("Completion did not stop")
        content = reply.content.strip()
        if content.startswith("```") and content.endswith("```"):
            content = content.partition("\n")[2].removesuffix("```").strip()
        result = json.loads(content)
        if not isinstance(result, dict):
            raise ValueError("An object is required")
        return result
    except ValueError as exc:
        raise InvalidCompletion("Модель Yandex Cloud вернула материал в неожиданном формате. Повторите запрос.") from exc


@dataclass(frozen=True)
class YandexChat:
    cloud: YandexCloud
    model: YandexModel

    async def complete(self, system: str, prompt: str, max_tokens: int, schema: dict) -> dict:
        schema_name = re.sub(r"[^a-zA-Z0-9_-]", "_", schema.get("title", "material"))[:64] or "material"
        schema = inference_schema(schema)
        schema_json = json.dumps(schema, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        key = (self.model.id, sha256(schema_json.encode()).hexdigest())
        preferred = self.cloud._formats.get(key, "json_schema")
        model_family = self.model.id.removeprefix("yandex:").partition("/")[0].partition("@")[0]
        reasoning_effort = None
        if model_family in REASONING_MODELS:
            reasoning_effort = "none" if model_family == "qwen3.6-35b-a3b" and schema_name in REVIEW_SCHEMAS else "low"
        output_limit = max_tokens + REASONING_TOKEN_RESERVE if reasoning_effort == "low" else max_tokens
        for kind in FORMATS[FORMATS.index(preferred):]:
            messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
            payload = {
                "model": self.model.uri, "messages": messages, "max_tokens": output_limit,
                "temperature": self.cloud.temperature, "stream": True, "stream_options": {"include_usage": True},
            }
            if reasoning_effort:
                payload["reasoning_effort"] = reasoning_effort
            if kind == "json_schema":
                payload["response_format"] = {"type": kind, "json_schema": {"name": schema_name, "schema": schema}}
            else:
                messages[1]["content"] += f"\nВерни только объект JSON по этой схеме:\n{schema_json}"
                if kind == "json_object":
                    payload["response_format"] = {"type": kind}

            try:
                response, reply = await self.cloud.stream_completion(payload)
            except RejectedResponseFormat:
                if kind == "text":
                    raise
                continue
            if kind != "text" and response.status_code in {400, 422} and FORMAT_ERROR.search(response.text[:2000]):
                continue
            self.cloud._check_status(response)
            if kind != preferred:
                cache = self.cloud._formats
                if len(cache) >= 128:
                    cache.pop(next(iter(cache)))
                cache[key] = kind
            assert reply is not None
            reason = reply.reason if reply.reason in (None, "stop", "length", "content_filter", "tool_calls") else "other"
            logger.info(
                "Yandex Cloud stage=%s model=%s format=%s finish=%s completion_tokens=%s max_tokens=%d",
                schema_name, self.model.id, kind, reason, reply.output_tokens, output_limit,
            )
            return _parse_completion(reply)

        raise InvalidCompletion("Модель Yandex Cloud не поддержала формат учебного материала.")
