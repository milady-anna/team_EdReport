import asyncio
import json
import logging
import os
import re
import ssl
import time
from dataclasses import asdict, dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Protocol
from uuid import uuid4

import httpx


logger = logging.getLogger(__name__)
metrics_logger = logging.getLogger("uvicorn.error.gigachat")


class ProviderError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


class AuthorizationFileError(Exception):
    pass


class CompletionProvider(Protocol):
    async def complete(self, system: str, prompt: str, max_tokens: int, schema: dict) -> dict: ...


@dataclass
class CompletionMetrics:
    stage: str
    requested_model: str
    temperature: float
    reported_model: str | None = None
    status: int | None = None
    attempts: int = 0
    schema_fallback_status: int | None = None
    usage: dict[str, int] = field(default_factory=dict)


def _authorization_value(raw: str, scheme: str) -> str:
    raw = raw.strip()
    parts = raw.split(maxsplit=1)
    if parts and parts[0].lower() == scheme:
        return parts[1] if len(parts) == 2 else ""
    return raw


def load_authorization() -> tuple[str, str]:
    credentials_file = os.getenv("GIGACHAT_CREDENTIALS_FILE", "").strip()
    if credentials_file:
        try:
            contents = Path(credentials_file).read_text(encoding="utf-8-sig").strip()
        except (OSError, UnicodeError) as exc:
            raise AuthorizationFileError("Не удалось прочитать файл авторизации GigaChat. Проверьте путь и права доступа.") from exc
        credentials = _authorization_value(contents, "basic")
        if len(contents.splitlines()) != 1 or not credentials or any(char.isspace() for char in credentials):
            raise AuthorizationFileError("Файл авторизации GigaChat должен содержать один ключ в одной строке.")
        return credentials, ""
    return (
        _authorization_value(os.getenv("GIGACHAT_CREDENTIALS", ""), "basic"),
        _authorization_value(os.getenv("GIGACHAT_ACCESS_TOKEN", ""), "bearer"),
    )


def configured(authorization: tuple[str, str] | None = None) -> bool:
    try:
        return any(authorization if authorization is not None else load_authorization())
    except AuthorizationFileError:
        return False


def inference_schema(schema: dict) -> dict:
    definitions = schema.get("$defs", {})

    # Keep the generation grammar small. The engine validates all length and shape limits again locally.
    def compact(node: dict) -> dict:
        reference = node.get("$ref")
        if reference:
            return compact(definitions[reference.rsplit("/", 1)[-1]])
        result = {
            key: node[key]
            for key in ("type", "enum", "additionalProperties", "minItems", "minLength")
            if key in node
        }
        if "maxItems" in node and node["maxItems"] == node.get("minItems"):
            result["maxItems"] = node["maxItems"]
        if "properties" in node:
            result["properties"] = {key: compact(value) for key, value in node["properties"].items()}
            result["required"] = list(result["properties"])
        if "items" in node:
            result["items"] = compact(node["items"])
        return result

    return compact(schema)


class GigaChat:
    def __init__(self, authorization: tuple[str, str] | None = None, *, temperature: float | None = None) -> None:
        self.model = os.getenv("GIGACHAT_MODEL") or "GigaChat-2"
        self.temperature = float(os.getenv("GIGACHAT_TEMPERATURE", "0.25")) if temperature is None else temperature
        if not 0 <= self.temperature <= 2:
            raise ValueError("GIGACHAT_TEMPERATURE must be between 0 and 2")
        self.base_url = (os.getenv("GIGACHAT_BASE_URL") or "https://api.giga.chat/v1").rstrip("/")
        self.auth_url = os.getenv("GIGACHAT_AUTH_URL") or "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
        self.credentials, self.access_token = authorization if authorization is not None else load_authorization()
        self.scope = os.getenv("GIGACHAT_SCOPE") or "GIGACHAT_API_PERS"
        self.token = ""
        self.expires_at = 0.0
        self.auth_lock = asyncio.Lock()
        self.request_limit = asyncio.Semaphore(1 if self.scope == "GIGACHAT_API_PERS" else 3)
        self.native_schemas = os.getenv("GIGACHAT_NATIVE_SCHEMAS", "true").strip().lower() not in {"0", "false", "no", "off"}
        self.unsupported_schemas: set[str] = set()
        ca_bundle = os.getenv("GIGACHAT_CA_BUNDLE_FILE")
        self.client = httpx.AsyncClient(
            verify=self._ssl_context(ca_bundle),
            timeout=httpx.Timeout(70.0, connect=10.0),
        )

    async def close(self) -> None:
        await self.client.aclose()

    @staticmethod
    def _ssl_context(ca_bundle: str | None) -> ssl.SSLContext | bool:
        if not ca_bundle:
            return True
        context = ssl.create_default_context()
        context.load_verify_locations(cafile=ca_bundle)
        return context

    @staticmethod
    def _transport_error(stage: str, exc: httpx.RequestError) -> ProviderError:
        logger.warning("GigaChat %s transport error: %s", stage, type(exc).__name__)
        if isinstance(exc, httpx.TimeoutException):
            return ProviderError("GigaChat не ответил вовремя. Повторите запрос.", 504)
        if stage == "stream" and not isinstance(exc, (httpx.ConnectError, httpx.ProxyError)):
            return ProviderError("Соединение с GigaChat прервалось во время генерации. Повторите запрос.")
        return ProviderError("Не удалось подключиться к GigaChat. Проверьте сеть и сертификат сервиса.")

    async def _authorize(self) -> httpx.Response:
        try:
            async with self.request_limit:
                return await self.client.post(
                    self.auth_url,
                    headers={"Authorization": f"Basic {self.credentials}", "RqUID": str(uuid4()), "Accept": "application/json"},
                    data={"scope": self.scope},
                )
        except httpx.RequestError as exc:
            raise self._transport_error("oauth", exc) from exc

    async def _token(self, rejected: str | None = None) -> str:
        if self.access_token:
            return self.access_token
        if not self.credentials:
            raise ProviderError("Ключ GigaChat не настроен.", 503)
        async with self.auth_lock:
            if self.token != rejected and time.time() + 30 < self.expires_at:
                return self.token
            response = await self._authorize()
            if response.status_code == 429:
                raise ProviderError("Достигнут лимит запросов GigaChat. Повторите попытку позже.", 429)
            if response.is_error:
                raise ProviderError("Не удалось получить токен GigaChat. Проверьте ключ и область доступа.")
            try:
                data = response.json()
                token = data["access_token"]
                expires_at = float(data["expires_at"])
                if not isinstance(token, str) or not token or expires_at <= 0:
                    raise ValueError("Invalid token metadata")
            except (KeyError, TypeError, ValueError) as exc:
                raise ProviderError("GigaChat вернул некорректный токен доступа.") from exc
            self.token = token
            self.expires_at = expires_at / 1000 if expires_at > 100_000_000_000 else expires_at
            return self.token

    async def complete(self, system: str, prompt: str, max_tokens: int, schema: dict) -> dict:
        metrics = CompletionMetrics(schema.get("title", "completion"), self.model, self.temperature)
        started = time.monotonic()
        try:
            return await self._complete(system, prompt, max_tokens, schema, metrics)
        finally:
            elapsed_ms = round((time.monotonic() - started) * 1000)
            metrics_logger.info(
                "GigaChat stage=%s model=%s temperature=%s status=%s attempts=%d fallback=%s tokens=%s elapsed_ms=%d",
                metrics.stage, metrics.reported_model or self.model, self.temperature, metrics.status,
                metrics.attempts, metrics.schema_fallback_status, metrics.usage.get("total_tokens"), elapsed_ms,
                extra={"gigachat_metrics": {**asdict(metrics), "elapsed_ms": elapsed_ms}},
            )

    async def _complete(self, system: str, prompt: str, max_tokens: int, schema: dict, metrics: CompletionMetrics) -> dict:
        token = await self._token()
        status, content = await self._chat(token, system, prompt, max_tokens, schema, metrics)
        if status == 401 and not self.access_token:
            token = await self._token(rejected=token)
            status, content = await self._chat(token, system, prompt, max_tokens, schema, metrics)
        if status == 429:
            raise ProviderError("Достигнут лимит запросов GigaChat. Повторите попытку позже.", 429)
        if status in {401, 403}:
            raise ProviderError("GigaChat отклонил запрос. Проверьте токен и доступ к модели.")
        if not 200 <= status < 300:
            logger.warning("GigaChat stream HTTP status: %d", status)
            raise ProviderError("GigaChat не смог обработать запрос. Повторите попытку позже.")
        try:
            content = content.strip()
            if content.startswith("```") and content.endswith("```"):
                content = content.partition("\n")[2].removesuffix("```").strip()
            parsed = json.loads(content)
            if not isinstance(parsed, dict):
                raise ValueError("An object is required")
            return parsed
        except ValueError as exc:
            raise InvalidCompletion("GigaChat вернул материал в неожиданном формате. Повторите запрос.") from exc

    async def _chat(
        self, token: str, system: str, prompt: str, max_tokens: int, schema: dict, metrics: CompletionMetrics,
    ) -> tuple[int, str]:
        url = f"{self.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {token}", "Accept": "text/event-stream"}
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "temperature": self.temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }
        schema_key = None
        if self.native_schemas:
            compact = inference_schema(schema)
            schema_key = sha256(json.dumps(compact, sort_keys=True).encode()).hexdigest()
            if schema_key not in self.unsupported_schemas:
                payload["response_format"] = {"type": "json_schema", "schema": compact, "strict": True}
        status, content = await self._stream(url, headers, payload, metrics)
        if schema_key is not None and "response_format" in payload and status in {400, 422}:
            metrics.schema_fallback_status = status
            del payload["response_format"]
            status, content = await self._stream(url, headers, payload, metrics)
            if 200 <= status < 300:
                if len(self.unsupported_schemas) >= 64:
                    self.unsupported_schemas.pop()
                self.unsupported_schemas.add(schema_key)
        return status, content

    async def _stream(self, url: str, headers: dict, payload: dict, metrics: CompletionMetrics) -> tuple[int, str]:
        try:
            async with self.request_limit:
                metrics.attempts += 1
                async with self.client.stream("POST", url, headers=headers, json=payload) as response:
                    metrics.status = response.status_code
                    if not response.is_success:
                        return response.status_code, ""
                    content_type = response.headers.get("content-type", "").partition(";")[0].strip().lower()
                    if content_type != "text/event-stream":
                        logger.warning("GigaChat stream response is not SSE")
                        raise ProviderError("GigaChat вернул ответ в неожиданном формате. Повторите запрос.")
                    return response.status_code, await self._read_stream(response, metrics)
        except httpx.RequestError as exc:
            raise self._transport_error("stream", exc) from exc

    @staticmethod
    async def _read_stream(response: httpx.Response, metrics: CompletionMetrics | None = None) -> str:
        chunks: list[str] = []
        event_lines: list[str] = []
        async for line in response.aiter_lines():
            if line == "" and event_lines:
                logger.warning("GigaChat stream contains invalid event JSON")
                raise ProviderError("GigaChat передал повреждённый ответ. Повторите запрос.")
            if not line.startswith("data:"):
                continue
            data = line[5:].removeprefix(" ")
            if not data and not event_lines:
                continue
            if data.strip() == "[DONE]" and not event_lines:
                return "".join(chunks)
            event_lines.append(data)
            try:
                event = json.loads("\n".join(event_lines))
            except json.JSONDecodeError:
                continue
            event_lines.clear()
            try:
                if "error" in event:
                    raise ProviderError("GigaChat сообщил об ошибке во время генерации. Повторите запрос.")
                if metrics is not None:
                    reported_model = event.get("model")
                    if isinstance(reported_model, str) and re.fullmatch(r"[A-Za-z0-9._:+-]{1,100}", reported_model):
                        metrics.reported_model = reported_model
                    usage = event.get("usage")
                    if isinstance(usage, dict):
                        for key in ("prompt_tokens", "completion_tokens", "total_tokens", "precached_prompt_tokens"):
                            value = usage.get(key)
                            if type(value) is int and value >= 0:
                                metrics.usage[key] = value
                choices = event.get("choices", [])
                if not choices:
                    continue
                choice = choices[0]
                reason = choice.get("finish_reason")
                if reason == "blacklist":
                    raise ProviderError("GigaChat отклонил содержание запроса. Уточните формулировку или выберите другую тему.", 422)
                if reason == "length":
                    raise ProviderError("GigaChat достиг ограничения длины ответа. Уменьшите объём запроса.")
                if reason and reason != "stop":
                    raise ProviderError("GigaChat завершил генерацию до готовности материала. Повторите запрос.")
                content = choice.get("delta", {}).get("content")
                if content is not None:
                    if not isinstance(content, str):
                        raise TypeError("Invalid SSE content")
                    chunks.append(content)
            except (AttributeError, KeyError, TypeError) as exc:
                logger.warning("GigaChat stream contains an unexpected event shape")
                raise ProviderError("GigaChat передал повреждённый ответ. Повторите запрос.") from exc
        logger.warning("GigaChat stream ended without a terminal event")
        raise ProviderError("Соединение с GigaChat прервалось до завершения генерации. Повторите запрос.")


class InvalidCompletion(ProviderError):
    pass
