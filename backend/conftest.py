"""Общие фикстуры. Тесты работают через HTTP API; к БД обращаются только чтобы
подготовить состояние (например, «вчерашний» день или зависшую генерацию)."""
import uuid

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    monkeypatch.setenv("DB_PATH", str(path))
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("FAKE_LLM_MODE", "ok")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173")
    monkeypatch.setenv("CREDITS_PER_DAY", "400")
    monkeypatch.setenv("CREDITS_PER_GENERATION", "5")
    return path


@pytest.fixture
def make_client(db_path):
    """Каждый вызов = запуск сервера на одной и той же БД."""
    from main import create_app
    clients = []

    def _make():
        c = TestClient(create_app())
        c.__enter__()
        clients.append(c)
        return c

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


@pytest.fixture
def client(make_client):
    return make_client()


@pytest.fixture
def uid():
    return str(uuid.uuid4())


@pytest.fixture
def h(uid):
    return {"X-User-Id": uid}
