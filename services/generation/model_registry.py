import logging
import os
from dataclasses import dataclass

from models import ModelCatalog, ModelInfo, ModelProvider
from provider import AuthorizationFileError, CompletionProvider, GigaChat, ProviderError, configured, load_authorization
from yandex_provider import YandexCloud, YandexModel


logger = logging.getLogger(__name__)
YANDEX_DEFAULT = "yandexgpt-5.1"
PROVIDER_DISABLED = {
    "gigachat": "Для подключения GigaChat настройте ключ авторизации или токен доступа на сервере.",
    "yandex": "Для подключения Yandex Cloud настройте API-ключ и идентификатор каталога на сервере.",
}


def generation_mode(
    requested: str | None = None, authorization: tuple[str, str] | None = None, *, yandex_configured: bool = False,
) -> str:
    requested = (requested if requested is not None else os.getenv("GENERATION_MODE", "auto")).strip().lower()
    if requested == "demo":
        return "demo"
    if requested not in {"auto", "gigachat", "yandex"}:
        return "unconfigured"
    if requested == "yandex" and yandex_configured:
        return "yandex"
    if configured(authorization):
        return "gigachat"
    return "yandex" if yandex_configured else "unconfigured"


@dataclass(frozen=True)
class ResolvedModel:
    info: ModelInfo
    chat: CompletionProvider


class ModelRegistry:
    def __init__(self, mode: str):
        self.requested = mode
        self.giga: GigaChat | None = None
        self.yandex: YandexCloud | None = None
        self.issues: dict[ModelProvider, str] = {}
        self.mode = "demo" if mode == "demo" else "unconfigured"

    @classmethod
    def from_env(cls) -> "ModelRegistry":
        registry = cls(os.getenv("GENERATION_MODE", "auto").strip().lower())
        if registry.requested not in {"auto", "gigachat", "yandex"}:
            return registry

        authorization = ("", "")
        try:
            candidate = load_authorization()
            if configured(candidate):
                registry.giga = GigaChat(candidate)
                authorization = candidate
        except AuthorizationFileError as exc:
            registry.issues["gigachat"] = str(exc)
        except (OSError, ValueError, ImportError) as exc:
            logger.warning("GigaChat initialization failed: %s", type(exc).__name__)
            registry.issues["gigachat"] = "Не удалось настроить подключение к GigaChat. Проверьте сертификат и параметры подключения."

        try:
            registry.yandex = YandexCloud.from_env()
        except (OSError, ValueError, ImportError) as exc:
            logger.warning("Yandex Cloud initialization failed: %s", type(exc).__name__)
            registry.issues["yandex"] = PROVIDER_DISABLED["yandex"]

        registry.mode = generation_mode(registry.requested, authorization, yandex_configured=registry.yandex is not None)
        return registry

    async def close(self) -> None:
        try:
            if self.giga:
                await self.giga.close()
        finally:
            if self.yandex:
                await self.yandex.close()

    def unconfigured_message(self) -> str:
        if self.requested not in {"auto", "gigachat", "yandex", "demo"}:
            return "Укажите GENERATION_MODE=auto, gigachat, yandex или demo на сервере."
        if self.requested != "auto":
            return self.issues.get(self.requested, PROVIDER_DISABLED.get(self.requested, "Генерация недоступна."))
        return next(iter(self.issues.values()), "Генерация недоступна. Настройте GigaChat или Yandex Cloud на сервере.")

    def _gigachat_model(self) -> ResolvedModel | None:
        if self.giga is None:
            return None
        return ResolvedModel(ModelInfo(id="gigachat", label=self.giga.model, provider="gigachat"), self.giga)

    async def catalog(self) -> ModelCatalog:
        giga = self._gigachat_model()
        models = [giga.info] if giga else []
        issues = self.issues.copy()
        yandex_models = []
        if self.yandex:
            try:
                yandex_models = await self.yandex.list_models()
                if not yandex_models:
                    issues["yandex"] = "В каталоге Yandex Cloud нет доступных текстовых моделей."
            except ProviderError as exc:
                issues["yandex"] = str(exc)
            models.extend(self.yandex_info(model) for model in yandex_models)
        default = self.default_yandex(yandex_models)
        if not models and self.mode != "demo":
            raise ProviderError(issues.get("yandex", self.unconfigured_message()), 503)
        default_model_id = models[0].id if models else None
        if default and self.mode == "yandex":
            default_model_id = default.id
        return ModelCatalog(models=models, default_model_id=default_model_id, provider_issues=issues)

    @staticmethod
    def yandex_info(model: YandexModel) -> ModelInfo:
        return ModelInfo(id=model.id, label=model.name, provider="yandex")

    @staticmethod
    def default_yandex(models: list[YandexModel]) -> YandexModel | None:
        return next(
            (model for model in models if model.id.removeprefix("yandex:").split("/", 1)[0] == YANDEX_DEFAULT),
            models[0] if models else None,
        )

    async def resolve(self, model_id: str | None = None) -> ResolvedModel:
        giga = self._gigachat_model()
        if giga and (model_id == "gigachat" or (model_id is None and self.mode == "gigachat")):
            return giga
        if model_id == "gigachat":
            raise ProviderError(self.issues.get("gigachat", PROVIDER_DISABLED["gigachat"]), 503)
        if model_id is not None and not model_id.startswith("yandex:"):
            raise ProviderError("Неизвестная модель. Выберите модель из списка.", 422)
        if self.yandex is None:
            detail = self.issues.get("yandex", PROVIDER_DISABLED["yandex"]) if model_id else self.unconfigured_message()
            raise ProviderError(detail, 503)
        try:
            models = await self.yandex.list_models()
        except ProviderError:
            if model_id is None and giga:
                return giga
            raise
        model = next((item for item in models if item.id == model_id), None) if model_id else self.default_yandex(models)
        if model is not None:
            return ResolvedModel(self.yandex_info(model), self.yandex.for_model(model))
        if model_id:
            raise ProviderError("Выбранная модель недоступна в каталоге Yandex Cloud. Выберите другую модель.", 422)
        if giga:
            return giga
        raise ProviderError("В каталоге Yandex Cloud нет доступных текстовых моделей.", 503)
