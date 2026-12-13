"""Клиент GigaChat. Не проверен на реальных ключах: см. README."""
import threading

from config import get_settings

from .base import LLMError

_client = None
_lock = threading.Lock()


def _get_client():
    """Один клиент на процесс: SDK сам кэширует и обновляет OAuth-токен."""
    global _client
    with _lock:
        if _client is None:
            from gigachat import GigaChat
            s = get_settings()
            if not s.gigachat_credentials:
                raise LLMError("Не задан GIGACHAT_CREDENTIALS")
            kwargs = dict(
                credentials=s.gigachat_credentials,
                scope=s.gigachat_scope,
                model=s.gigachat_model,
                timeout=s.llm_timeout,
                verify_ssl_certs=s.gigachat_verify_ssl,
            )
            if s.gigachat_ca_bundle:
                kwargs["ca_bundle_file"] = s.gigachat_ca_bundle
            _client = GigaChat(**kwargs)
        return _client


class GigaChatLLM:
    def complete(self, system: str, user: str) -> str:
        try:
            from gigachat.models import Chat, Messages, MessagesRole
            chat = Chat(
                messages=[
                    Messages(role=MessagesRole.SYSTEM, content=system),
                    Messages(role=MessagesRole.USER, content=user),
                ],
                temperature=0.3,
                max_tokens=3000,
            )
            response = _get_client().chat(chat)
            return response.choices[0].message.content
        except LLMError:
            raise
        except Exception as exc:  # сеть, таймаут, 401/429/5xx
            raise LLMError(f"GigaChat: {type(exc).__name__}: {exc}") from exc
