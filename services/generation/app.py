import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

import demo
import engine
from models import GenerateBatchRequest, GenerateBatchResponse, GenerateRequest, GenerateResponse, LegacyGenerateBatchRequest, MaterialEntry, ReviseRequest
from provider import AuthorizationFileError, GigaChat, ProviderError, configured, load_authorization


logger = logging.getLogger(__name__)


def generation_mode(requested: str | None = None, authorization: tuple[str, str] | None = None) -> str:
    requested = (requested if requested is not None else os.getenv("GENERATION_MODE", "auto")).strip().lower()
    if requested == "demo":
        return "demo"
    if requested in {"auto", "gigachat"} and configured(authorization):
        return "gigachat"
    return "unconfigured"


@asynccontextmanager
async def lifespan(app: FastAPI):
    requested = os.getenv("GENERATION_MODE", "auto").strip().lower()
    app.state.mode = "unconfigured"
    app.state.chat = None
    app.state.generation_issue = None
    try:
        authorization = load_authorization() if requested in {"auto", "gigachat"} else ("", "")
        app.state.mode = generation_mode(requested, authorization)
        if app.state.mode == "gigachat":
            app.state.chat = GigaChat(authorization)
        elif requested == "gigachat":
            logger.warning("GigaChat production mode requires authorization settings")
            app.state.generation_issue = "Для режима GigaChat укажите ключ авторизации или токен доступа на сервере."
        elif requested == "auto":
            app.state.generation_issue = "Генерация недоступна. Настройте ключ GigaChat или явно включите деморежим."
        elif requested != "demo":
            logger.warning("Invalid generation mode")
            app.state.generation_issue = "Укажите GENERATION_MODE=gigachat, auto или demo на сервере."
    except AuthorizationFileError as exc:
        logger.warning("GigaChat authorization file is unavailable or invalid")
        app.state.generation_issue = str(exc)
    except (OSError, ValueError, ImportError) as exc:
        logger.warning("GigaChat client initialization failed: %s", type(exc).__name__)
        app.state.mode = "unconfigured"
        app.state.generation_issue = "Не удалось настроить подключение к GigaChat. Проверьте сертификат и параметры подключения."
    try:
        yield
    finally:
        if app.state.chat:
            await app.state.chat.close()


app = FastAPI(title="Генерация учебных материалов", lifespan=lifespan)


@app.exception_handler(ProviderError)
async def provider_error(_request: Request, exc: ProviderError):
    return JSONResponse(status_code=exc.status, content={"detail": str(exc)})


@app.exception_handler(RequestValidationError)
async def invalid_input(_request: Request, exc: RequestValidationError):
    error = exc.errors()[0]
    custom_error = error.get("ctx", {}).get("error")
    location = ".".join(str(part) for part in error["loc"] if part != "body")
    detail = str(custom_error) if custom_error else f"Проверьте параметры материала{f' ({location})' if location else ''}."
    return JSONResponse(status_code=422, content={"detail": detail})


@app.get("/health")
async def health(request: Request):
    if request.app.state.generation_issue:
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "mode": request.app.state.mode, "detail": request.app.state.generation_issue},
        )
    return {"status": "ok", "mode": request.app.state.mode}


def _chat(request: Request) -> GigaChat:
    if not request.app.state.chat:
        raise HTTPException(503, request.app.state.generation_issue)
    return request.app.state.chat


@app.post("/generate", response_model=GenerateResponse)
async def generate(data: GenerateRequest, request: Request):
    if request.app.state.mode == "demo":
        return GenerateResponse(material=demo.generate(data), mode="demo")
    return GenerateResponse(material=await engine.generate(_chat(request), data), mode="gigachat")


@app.post("/generate-batch", response_model=GenerateBatchResponse)
async def generate_batch(data: GenerateBatchRequest | LegacyGenerateBatchRequest, request: Request):
    requests = data.requests()
    mode = request.app.state.mode
    if mode == "demo":
        materials = demo.generate_materials(requests)
    else:
        materials = await engine.generate_materials(_chat(request), requests)
    return GenerateBatchResponse(
        mode=mode,
        materials=[MaterialEntry(kind=entry.settings.kind, material=material) for entry, material in zip(requests, materials, strict=True)],
    )


@app.post("/revise", response_model=GenerateResponse)
async def revise(data: ReviseRequest, request: Request):
    if request.app.state.mode == "demo":
        return GenerateResponse(material=demo.revise(data), mode="demo")
    return GenerateResponse(material=await engine.revise(_chat(request), data), mode="gigachat")
