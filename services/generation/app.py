from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

import demo
import engine
from model_registry import ModelRegistry, generation_mode
from models import (
    GenerateBatchRequest, GenerateBatchResponse, GenerateRequest, GenerateResponse, LegacyGenerateBatchRequest,
    MaterialEntry, ModelCatalog, ReviseRequest, SuggestSubtopicsRequest, SuggestSubtopicsResponse,
)
from provider import ProviderError


@asynccontextmanager
async def lifespan(app: FastAPI):
    registry = ModelRegistry.from_env()
    app.state.registry = registry
    try:
        yield
    finally:
        await registry.close()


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
    registry = _registry(request)
    if registry.mode == "unconfigured":
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "mode": registry.mode, "detail": registry.unconfigured_message()},
        )
    return {"status": "ok", "mode": registry.mode}


def _registry(request: Request) -> ModelRegistry:
    return request.app.state.registry


@app.get("/models", response_model=ModelCatalog)
async def list_models(request: Request):
    return await _registry(request).catalog()


def _check_demo_scope(requests: list[GenerateRequest]) -> None:
    if any(item.settings.model_id is not None for item in requests):
        raise ProviderError("Выбор модели доступен после подключения ИИ на сервере.", 422)
    if any(topic.subtopics for item in requests for topic in item.topics):
        raise ProviderError("Для генерации по выбранным подтемам подключите модель ИИ.", 503)


@app.post("/textbook-subtopics", response_model=SuggestSubtopicsResponse | None)
async def textbook_subtopics(data: SuggestSubtopicsRequest):
    return engine.direct_textbook_subtopics(data.topic)


@app.post("/subtopics", response_model=SuggestSubtopicsResponse)
async def suggest_subtopics(data: SuggestSubtopicsRequest, request: Request):
    if suggestions := engine.direct_textbook_subtopics(data.topic):
        return suggestions
    registry = _registry(request)
    if registry.mode == "demo":
        raise ProviderError("Для подбора подтем подключите модель ИИ.", 503)
    selected = await registry.resolve()
    suggestions = await engine.suggest_subtopics(selected.chat, data.topic)
    return suggestions.model_copy(update={"origin": selected.info.provider})


@app.post("/generate", response_model=GenerateResponse)
async def generate(data: GenerateRequest, request: Request):
    registry = _registry(request)
    if registry.mode == "demo":
        _check_demo_scope([data])
        return GenerateResponse(material=demo.generate(data), mode="demo")
    selected = await registry.resolve(data.settings.model_id)
    material = await engine.generate(selected.chat, data)
    return GenerateResponse(material=material, mode=selected.info.provider, model=selected.info)


@app.post("/generate-batch", response_model=GenerateBatchResponse)
async def generate_batch(data: GenerateBatchRequest | LegacyGenerateBatchRequest, request: Request):
    requests = data.requests()
    registry = _registry(request)
    if registry.mode == "demo":
        _check_demo_scope(requests)
        materials = demo.generate_materials(requests)
        return GenerateBatchResponse(mode="demo", materials=[
            MaterialEntry(kind=entry.settings.kind, material=material) for entry, material in zip(requests, materials, strict=True)
        ])
    selected = [await registry.resolve(entry.settings.model_id) for entry in requests]
    materials = await engine.generate_routed_materials([(item.chat, entry) for item, entry in zip(selected, requests, strict=True)])
    return GenerateBatchResponse(mode=selected[0].info.provider, materials=[
        MaterialEntry(kind=entry.settings.kind, material=material, mode=item.info.provider, model=item.info)
        for entry, item, material in zip(requests, selected, materials, strict=True)
    ])


@app.post("/revise", response_model=GenerateResponse)
async def revise(data: ReviseRequest, request: Request):
    registry = _registry(request)
    if registry.mode == "demo":
        _check_demo_scope([data])
        return GenerateResponse(material=demo.revise(data), mode="demo")
    selected = await registry.resolve(data.settings.model_id)
    material = await engine.revise(selected.chat, data)
    return GenerateResponse(material=material, mode=selected.info.provider, model=selected.info)
