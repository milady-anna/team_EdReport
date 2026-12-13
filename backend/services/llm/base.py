"""Интерфейс клиента LLM и выбор реализации."""
from typing import Protocol

from config import get_settings


class LLMError(Exception):
    """Ошибка обращения к модели (сеть, таймаут, лимиты, авторизация)."""


class LLMClient(Protocol):
    def complete(self, system: str, user: str) -> str:
        """Возвращает сырой текст ответа модели."""


def get_llm() -> LLMClient:
    settings = get_settings()
    if settings.llm_provider == "gigachat":
        from .gigachat_client import GigaChatLLM
        return GigaChatLLM()
    from .fake import FakeLLM
    return FakeLLM(settings.fake_llm_mode)
