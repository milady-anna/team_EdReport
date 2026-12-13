"""Настройки приложения (pydantic-settings): переменные окружения и файл .env.
Объект создаётся при каждом обращении, поэтому настройки легко подменять в тестах."""
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent

APP_VERSION = "0.2.1"
APP_TITLE = "Генератор раздаточного материала"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore", frozen=True,
    )

    db_path: str = str(BASE_DIR / "app.db")
    # Адреса фронтенда через запятую: CORS_ORIGINS=https://app.vercel.app,http://localhost:5173
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000",
    ]

    llm_provider: str = "fake"          # fake | gigachat
    fake_llm_mode: str = "ok"
    gigachat_credentials: str = ""
    gigachat_scope: str = "GIGACHAT_API_PERS"
    gigachat_model: str = "GigaChat"
    gigachat_ca_bundle: str = ""
    gigachat_verify_ssl: bool = True

    credits_per_day: int = 400
    credits_per_generation: int = 5
    llm_timeout: int = Field(60, validation_alias="LLM_TIMEOUT_SECONDS")
    session_ttl_days: int = 30
    timezone: str = "Europe/Moscow"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value):
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("llm_provider")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.lower()


def get_settings() -> Settings:
    return Settings()
