import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config import APP_TITLE, APP_VERSION, get_settings
from database import cleanup_expired_sessions, init_db
from routers import me, sessions, topics
from services import sessions as sessions_service

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    # После рестарта фоновых задач не осталось: зависшие генерации завершаем и возвращаем кредиты.
    stuck = sessions_service.fail_stale(0)
    expired = cleanup_expired_sessions()
    settings = get_settings()
    if settings.llm_provider != "gigachat":
        log.warning("LLM_PROVIDER=%s: используется заглушка, а не GigaChat", settings.llm_provider)
    log.info("Старт: зависших генераций %d, удалено устаревших сессий %d", stuck, expired)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=APP_TITLE,
        description="API для генерации учебных заданий через GigaChat",
        version=APP_VERSION,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,  # авторизация заголовком X-User-Id, cookie не используются
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Content-Type", "X-User-Id"],
        expose_headers=["Content-Disposition"],
    )
    app.include_router(topics.router)
    app.include_router(me.router)
    app.include_router(sessions.router)

    @app.get("/health")
    def health_check():
        return {"status": "ok", "version": APP_VERSION, "llm_provider": get_settings().llm_provider}

    @app.get("/")
    def root():
        return {"service": APP_TITLE, "docs": "/docs", "health": "/health"}

    return app


app = create_app()
