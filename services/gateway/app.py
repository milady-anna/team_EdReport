import hashlib
import os
import re
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path, PureWindowsPath
from time import time
from typing import Annotated, Literal, TypeVar
from uuid import uuid4

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError

from models import (
    APIModel,
    ApproveTheoryRequest,
    BatchGenerateRequest,
    DailyUsage,
    GeneratedBatch,
    GeneratedMaterial,
    GenerateRequest,
    Grade,
    Kind,
    LegacyBatchGenerateRequest,
    Material,
    MaterialFeedback,
    MaterialFeedbackRequest,
    ModelCatalog,
    ModelInfo,
    Mode,
    Program,
    ProgramImport,
    Project,
    RelatedProject,
    RestoreRequest,
    RevisionRequest,
    Settings,
    Statistics,
    SubtopicDiscovery,
    TheoryApproval,
    Topic,
    UpdateRequest,
    Version,
)
from storage import Database, RevisionConflict


DOCUMENTS_URL = os.getenv("DOCUMENTS_URL", "http://127.0.0.1:8001").rstrip("/")
GENERATION_URL = os.getenv("GENERATION_URL", "http://127.0.0.1:8002").rstrip("/")
DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
DAILY_LIMIT = max(1, int(os.getenv("DAILY_LIMIT", "20")))
DAILY_PEER_LIMIT = max(DAILY_LIMIT, int(os.getenv("DAILY_PEER_LIMIT", str(DAILY_LIMIT * 10))))
DAILY_SUBTOPIC_LIMIT = max(1, int(os.getenv("DAILY_SUBTOPIC_LIMIT", "60")))
DAILY_SUBTOPIC_PEER_LIMIT = max(
    DAILY_SUBTOPIC_LIMIT, int(os.getenv("DAILY_SUBTOPIC_PEER_LIMIT", str(DAILY_SUBTOPIC_LIMIT * 10)))
)
GENERATION_TIMEOUT = float(os.getenv("GENERATION_TIMEOUT", "1800"))
SUBTOPIC_TIMEOUT = 120
SUBTOPIC_CLAIM_SECONDS = SUBTOPIC_TIMEOUT + 60
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "").lower() in {"1", "true", "yes"}
SESSION_COOKIE = "handout_session"
SESSION_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
MAX_UPLOAD_SIZE = 15 * 1024 * 1024
MOSCOW = timezone(timedelta(hours=3))
ResponseModel = TypeVar("ResponseModel", bound=APIModel)

database = Database(DATA_DIR / "gateway.sqlite3")


@asynccontextmanager
async def lifespan(app: FastAPI):
    database.initialize()
    async with httpx.AsyncClient(trust_env=False, timeout=60) as client:
        app.state.client = client
        yield


app = FastAPI(title="Генератор раздаточного материала", lifespan=lifespan, docs_url=None, redoc_url=None)


@app.middleware("http")
async def session(request: Request, call_next):
    if not request.url.path.startswith("/api/"):
        return await call_next(request)

    token = request.cookies.get(SESSION_COOKIE, "")
    is_new = SESSION_TOKEN.fullmatch(token) is None
    if is_new:
        token = secrets.token_urlsafe(32)
    request.state.owner = hashlib.sha256(token.encode()).hexdigest()

    content_length = request.headers.get("content-length", "")
    if (
        request.method == "POST"
        and request.url.path.rstrip("/") == "/api/programs"
        and content_length.isdecimal()
        and int(content_length) > MAX_UPLOAD_SIZE + 64 * 1024
    ):
        response = JSONResponse({"detail": "Размер файла должен быть не больше 15 МБ"}, status_code=413)
    else:
        response = await call_next(request)

    if is_new:
        response.set_cookie(
            SESSION_COOKIE,
            token,
            max_age=365 * 24 * 60 * 60,
            path="/api",
            httponly=True,
            samesite="lax",
            secure=COOKIE_SECURE or request.url.scheme == "https",
        )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, exc: RequestValidationError):
    error = exc.errors()[0]
    contextual_error = error.get("ctx", {}).get("error")
    if isinstance(contextual_error, ValueError):
        detail = str(contextual_error)
    elif "file" in error["loc"]:
        detail = "Прикрепите файл программы"
    else:
        detail = "Проверьте параметры запроса"
    return JSONResponse({"detail": detail}, status_code=422)


@app.exception_handler(RevisionConflict)
async def revision_conflict(_request: Request, _exc: RevisionConflict):
    return JSONResponse(
        {"detail": "Материал уже изменён. Откройте последнюю версию и повторите правку."},
        status_code=409,
    )


def current_day() -> str:
    return datetime.now(MOSCOW).date().isoformat()


def session_owner(request: Request) -> str:
    return request.state.owner


def peer_key(request: Request) -> str:
    address = request.client.host if request.client else "unknown"
    return "peer:" + hashlib.sha256(address.encode()).hexdigest()


async def call_service(request: Request, method: str, url: str, *, unavailable: str, **kwargs):
    try:
        response = await request.app.state.client.request(method, url, **kwargs)
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        raise HTTPException(503, unavailable) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "Сервис не успел ответить. Повторите попытку позже.") from exc
    except httpx.RequestError as exc:
        raise HTTPException(502, unavailable) from exc
    if response.is_success:
        return response
    try:
        payload = response.json()
    except ValueError:
        payload = None
    detail = payload.get("detail") if isinstance(payload, dict) else None
    if not isinstance(detail, str):
        detail = unavailable
    status = response.status_code
    if status not in {400, 413, 415, 422, 429, 502, 503, 504}:
        status = 502
    raise HTTPException(status, detail)


def validate_service_response(response: httpx.Response, model: type[ResponseModel]) -> ResponseModel:
    try:
        return model.model_validate_json(response.content)
    except ValidationError as exc:
        raise HTTPException(502, "Сервис вернул данные в неподдерживаемом формате.") from exc


async def load_generated(
    request: Request,
    operation: str,
    payload: dict,
    response_model: type[ResponseModel],
) -> ResponseModel:
    owner = session_owner(request)
    peer = peer_key(request)
    day = current_day()
    if operation == "subtopics":
        owner, peer = f"subtopic:{owner}", f"subtopic:{peer}"
        limit, peer_limit = DAILY_SUBTOPIC_LIMIT, DAILY_SUBTOPIC_PEER_LIMIT
        timeout = SUBTOPIC_TIMEOUT
        quota_error = "Дневной лимит подбора подтем исчерпан. Он обновится в полночь по Москве."
    else:
        limit, peer_limit = DAILY_LIMIT, DAILY_PEER_LIMIT
        timeout = GENERATION_TIMEOUT
        quota_error = "Дневной лимит ИИ исчерпан. Он обновится в полночь по Москве."
    if not database.reserve_usage(owner, peer, day, limit, peer_limit):
        raise HTTPException(429, quota_error)
    try:
        response = await call_service(
            request,
            "POST",
            f"{GENERATION_URL}/{operation}",
            unavailable="Сервис генерации сейчас недоступен. Повторите попытку позже.",
            json=payload,
            timeout=httpx.Timeout(timeout, connect=5),
        )
    except HTTPException as exc:
        if exc.status_code in {400, 413, 415, 422, 503}:
            database.release_usage(owner, peer, day)
        raise
    return validate_service_response(response, response_model)


def require_project(owner: str, material_id: str, revision: int | None = None) -> Project:
    project = database.get_material(owner, material_id)
    if project is None:
        raise HTTPException(404, "Материал не найден.")
    if revision is not None and revision != project.revision:
        raise RevisionConflict
    return project


def has_material_content(kind: Kind, material: Material) -> bool:
    match kind:
        case "theory":
            return bool(material.theory)
        case "practice":
            return bool(material.practice)
        case "test" | "independent":
            return bool(material.works)


def require_program(owner: str, program_id: str) -> Program:
    program = database.get_program(owner, program_id)
    if program is None:
        raise HTTPException(404, "Программа не найдена.")
    return program


def select_program_topics(owner: str, program: Program, settings: Settings) -> list[Topic]:
    available = {topic.id: topic for topic in program.topics if topic.grade == settings.grade}
    if any(topic_id not in available for topic_id in settings.topic_ids):
        raise HTTPException(422, "Выберите темы из программы для указанного класса.")
    topics = []
    for topic_id in settings.topic_ids:
        topic = available[topic_id]
        selected_ids = settings.subtopic_ids.get(topic_id, [])
        if not selected_ids:
            topics.append(topic)
            continue
        discoveries = database.get_subtopic_history(owner, program.id, topic_id)
        if not discoveries:
            raise HTTPException(422, f"Сначала подберите подтемы для темы «{topic.title}».")
        by_id = {subtopic.id: subtopic for discovery in discoveries for subtopic in discovery.subtopics}
        if any(subtopic_id not in by_id for subtopic_id in selected_ids):
            raise HTTPException(422, f"Выберите подтемы из списка для темы «{topic.title}».")
        topics.append(topic.model_copy(update={"subtopics": [by_id[subtopic_id] for subtopic_id in selected_ids]}))
    scope_count = sum(max(1, len(topic.subtopics)) for topic in topics)
    if settings.kind != "theory" and settings.task_count < scope_count:
        raise HTTPException(422, f"Для выбранных тем и подтем укажите не меньше {scope_count} заданий.")
    return topics


def generation_payload(owner: str, program_id: str, settings: Settings, topics: list[Topic]) -> dict:
    payload = {
        "settings": settings.model_dump(mode="json", exclude_none=True),
        "topics": [topic.model_dump(mode="json") for topic in topics],
    }
    if approved := database.approved_rules(owner, program_id, topics):
        payload["approved_rules"] = approved
    return payload


def generation_settings(settings: Settings, mode: Mode, model: ModelInfo | None) -> Settings:
    if model is not None and model.provider != mode:
        raise HTTPException(502, "Сервис генерации вернул несовместимые данные о модели.")
    if settings.model_id is not None and (model is None or settings.model_id != model.id):
        raise HTTPException(502, "Сервис генерации вернул результат для другой модели.")
    if model is not None:
        return settings.model_copy(update={"model_id": model.id})
    return settings


def new_project(
    program_id: str,
    settings: Settings,
    topics: list[Topic],
    material: Material,
    mode: Mode,
    *,
    batch_id: str | None = None,
    model: ModelInfo | None = None,
) -> Project:
    now = datetime.now(timezone.utc).isoformat()
    return Project(
        id=uuid4().hex,
        program_id=program_id,
        settings=generation_settings(settings, mode, model),
        topics=topics,
        material=material,
        mode=mode,
        revision=1,
        created_at=now,
        updated_at=now,
        batch_id=batch_id,
        model=model,
    )


@app.get("/health")
async def service_health():
    return {"status": "ok"}


@app.get("/api/health")
async def health(request: Request):
    try:
        response = await request.app.state.client.get(f"{GENERATION_URL}/health", timeout=3)
        mode = response.json().get("mode") if response.is_success else None
    except (httpx.RequestError, ValueError, AttributeError):
        mode = None
    if mode in {"demo", "gigachat", "yandex", "unconfigured"}:
        return {"status": "ok", "mode": mode}
    return {"status": "degraded", "mode": "unconfigured"}


@app.get("/api/models", response_model=ModelCatalog)
async def list_models(request: Request):
    response = await call_service(
        request,
        "GET",
        f"{GENERATION_URL}/models",
        unavailable="Список моделей сейчас недоступен. Повторите попытку позже.",
        timeout=httpx.Timeout(15, connect=5),
    )
    return validate_service_response(response, ModelCatalog)


@app.get("/api/usage", response_model=DailyUsage)
def usage(request: Request):
    used = database.get_usage(session_owner(request), current_day())
    return DailyUsage(used=used, limit=DAILY_LIMIT, remaining=max(DAILY_LIMIT - used, 0))


@app.get("/api/statistics", response_model=Statistics)
def statistics(request: Request):
    return database.get_statistics(session_owner(request))


@app.get("/api/programs", response_model=list[Program])
def get_programs(request: Request):
    return database.get_programs(session_owner(request))


@app.post("/api/programs/sample", response_model=Program)
async def use_example(request: Request):
    owner = session_owner(request)
    example = database.get_sample(owner)
    if example is not None:
        return example
    response = await call_service(
        request,
        "GET",
        f"{DOCUMENTS_URL}/example",
        unavailable="Не удалось загрузить готовую программу.",
    )
    return database.add_program(owner, validate_service_response(response, ProgramImport), sample=True)


@app.post("/api/programs", response_model=Program, status_code=201)
async def upload_program(
    request: Request,
    file: Annotated[UploadFile, File()],
    grade: Annotated[Grade | None, Form()] = None,
):
    filename = PureWindowsPath(file.filename or "").name
    if not filename or len(filename) > 512:
        raise HTTPException(422, "Проверьте имя файла программы.")
    try:
        content = await file.read(MAX_UPLOAD_SIZE + 1)
    finally:
        await file.close()
    if len(content) > MAX_UPLOAD_SIZE:
        raise HTTPException(413, "Размер файла должен быть не больше 15 МБ")
    if not content:
        raise HTTPException(422, "В загруженном файле нет данных.")
    response = await call_service(
        request,
        "POST",
        f"{DOCUMENTS_URL}/import",
        unavailable="Сервис чтения документов сейчас недоступен.",
        files={"file": (filename, content, file.content_type or "application/octet-stream")},
        data={"grade": str(grade)} if grade is not None else None,
    )
    return database.add_program(session_owner(request), validate_service_response(response, ProgramImport))


@app.post("/api/programs/{program_id}/topics/{topic_id}/subtopics", response_model=SubtopicDiscovery)
async def discover_subtopics(request: Request, program_id: str, topic_id: str):
    owner = session_owner(request)
    program = require_program(owner, program_id)
    topic = next((topic for topic in program.topics if topic.id == topic_id), None)
    if topic is None:
        raise HTTPException(404, "Тема не найдена в программе.")

    cache_key = (owner, program.id, topic.id)
    cached = database.get_subtopics(*cache_key)
    if cached is not None:
        return cached

    claim_id = uuid4().hex
    now = time()
    if not database.claim_subtopics(*cache_key, claim_id, now, now + SUBTOPIC_CLAIM_SECONDS):
        cached = database.get_subtopics(*cache_key)
        if cached is not None:
            return cached
        raise HTTPException(409, "Подтемы уже подбираются. Повторите запрос немного позже.")

    try:
        payload = {"topic": topic.model_dump(mode="json")}
        response = await call_service(
            request,
            "POST",
            f"{GENERATION_URL}/textbook-subtopics",
            unavailable="Сервис подбора параграфов сейчас недоступен. Повторите попытку позже.",
            json=payload,
            timeout=httpx.Timeout(5.0, connect=3.0),
        )
        if response.content.strip() == b"null":
            result = await load_generated(request, "subtopics", payload, SubtopicDiscovery)
        else:
            result = validate_service_response(response, SubtopicDiscovery)
            if result.origin != "textbook":
                raise HTTPException(502, "Сервис подбора параграфов вернул данные в неподдерживаемом формате.")
        if database.save_subtopics(*cache_key, claim_id, result):
            return result
        cached = database.get_subtopics(*cache_key)
        if cached is not None:
            return cached
        raise HTTPException(409, "Подтемы ещё подбираются. Повторите запрос немного позже.")
    finally:
        database.release_subtopic_claim(*cache_key, claim_id)


@app.get("/api/materials", response_model=list[Project])
def get_materials(request: Request):
    return database.get_materials(session_owner(request))


@app.get("/api/materials/{material_id}", response_model=Project)
def get_material(request: Request, material_id: str):
    return require_project(session_owner(request), material_id)


@app.get("/api/materials/{material_id}/feedback", response_model=MaterialFeedback | None)
def get_material_feedback(request: Request, material_id: str):
    owner = session_owner(request)
    project = require_project(owner, material_id)
    return database.get_material_feedback(owner, material_id, project.revision)


@app.put("/api/materials/{material_id}/feedback", response_model=MaterialFeedback)
def save_material_feedback(request: Request, material_id: str, payload: MaterialFeedbackRequest):
    owner = session_owner(request)
    project = require_project(owner, material_id, payload.revision)
    return database.save_material_feedback(owner, project, payload)


@app.get("/api/materials/{material_id}/approved-theory", response_model=TheoryApproval | None)
def get_theory_approval(request: Request, material_id: str):
    owner = session_owner(request)
    require_project(owner, material_id)
    return database.get_theory_approval(owner, material_id)


@app.put("/api/materials/{material_id}/approved-theory", response_model=TheoryApproval)
def approve_theory(request: Request, material_id: str, payload: ApproveTheoryRequest):
    owner = session_owner(request)
    project = require_project(owner, material_id, payload.revision)
    if project.settings.kind != "theory" or not project.material.theory:
        raise HTTPException(422, "В банк можно добавить готовую теорию.")
    try:
        return database.approve_theory(owner, project)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.delete("/api/materials/{material_id}/approved-theory", status_code=204)
def withdraw_theory(request: Request, material_id: str, revision: Annotated[int, Query(ge=1)]):
    owner = session_owner(request)
    require_project(owner, material_id)
    database.withdraw_theory(owner, material_id, revision)
    return Response(status_code=204)


@app.get("/api/approved-theory/corpus")
def download_approved_corpus(request: Request):
    if not (corpus := database.approved_corpus(session_owner(request))):
        raise HTTPException(404, "Сначала добавьте проверенную теорию в банк.")
    return StreamingResponse(
        corpus, media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="approved-theory.jsonl"'},
    )


@app.post("/api/materials", response_model=Project, status_code=201)
async def create_material(request: Request, payload: GenerateRequest):
    owner = session_owner(request)
    settings = payload.settings
    topics = select_program_topics(owner, require_program(owner, payload.program_id), settings)
    generated = await load_generated(
        request,
        "generate",
        generation_payload(owner, payload.program_id, settings, topics),
        GeneratedMaterial,
    )
    project = new_project(payload.program_id, settings, topics, generated.material, generated.mode, model=generated.model)
    database.add_material(owner, project)
    return project


@app.post("/api/materials/batch", response_model=list[Project], status_code=201)
async def create_material_batch(
    request: Request,
    payload: BatchGenerateRequest | LegacyBatchGenerateRequest,
):
    owner = session_owner(request)
    program = require_program(owner, payload.program_id)
    selections = [
        (settings, select_program_topics(owner, program, settings))
        for settings in payload.selections()
    ]
    generated = await load_generated(
        request,
        "generate-batch",
        {
            "materials": [
                generation_payload(owner, program.id, settings, topics)
                for settings, topics in selections
            ],
        },
        GeneratedBatch,
    )
    materials = {item.kind: item for item in generated.materials}
    if (
        len(materials) != len(generated.materials)
        or set(materials) != {settings.kind for settings, _ in selections}
        or any(not has_material_content(kind, item.material) for kind, item in materials.items())
    ):
        raise HTTPException(502, "Сервис генерации вернул неполный комплект.")
    batch_id = uuid4().hex
    projects = [
        new_project(
            program.id,
            settings,
            topics,
            materials[settings.kind].material,
            materials[settings.kind].mode or generated.mode,
            batch_id=batch_id,
            model=materials[settings.kind].model,
        )
        for settings, topics in selections
    ]
    database.add_material_batch(owner, batch_id, projects)
    return projects


@app.get("/api/materials/{material_id}/related", response_model=list[RelatedProject])
def get_related_materials(request: Request, material_id: str):
    owner = session_owner(request)
    project = require_project(owner, material_id)
    return database.get_related_materials(owner, project.batch_id) if project.batch_id else []


@app.put("/api/materials/{material_id}", response_model=Project)
def update_material(request: Request, material_id: str, payload: UpdateRequest):
    owner = session_owner(request)
    project = require_project(owner, material_id, payload.revision)
    material = payload.material.model_copy(update={
        "sources": project.material.sources, "quality_review": project.material.quality_review,
    })
    if not has_material_content(project.settings.kind, material):
        raise HTTPException(422, "Добавьте содержание в материал перед сохранением.")
    if project.material == material:
        return project
    return database.update_material(owner, project, material.model_copy(update={"quality_review": None}))


@app.post("/api/materials/{material_id}/revise", response_model=Project)
async def revise_material(request: Request, material_id: str, payload: RevisionRequest):
    owner = session_owner(request)
    project = require_project(owner, material_id, payload.revision)
    settings = project.settings
    if project.model is not None:
        settings = settings.model_copy(update={"model_id": project.model.id})
    generated = await load_generated(
        request,
        "revise",
        {
            **generation_payload(owner, project.program_id, settings, project.topics),
            "material": project.material.model_dump(mode="json", exclude={"quality_review"}),
            "instruction": payload.instruction,
        },
        GeneratedMaterial,
    )
    revised = project.model_copy(update={
        "settings": generation_settings(settings, generated.mode, generated.model),
        "mode": generated.mode,
        "model": generated.model,
    })
    return database.update_material(owner, revised, generated.material)


@app.get("/api/materials/{material_id}/versions", response_model=list[Version])
def get_versions(request: Request, material_id: str):
    owner = session_owner(request)
    require_project(owner, material_id)
    return database.get_versions(owner, material_id)


@app.post("/api/materials/{material_id}/restore", response_model=Project)
def restore_material(request: Request, material_id: str, payload: RestoreRequest):
    owner = session_owner(request)
    project = require_project(owner, material_id, payload.revision)
    source = database.get_version(owner, material_id, payload.source_revision)
    if source is None:
        raise HTTPException(404, "Версия материала не найдена.")
    if source.revision == project.revision:
        return project
    restored = project.model_copy(update={
        "settings": project.settings.model_copy(update={"model_id": source.model.id if source.model else None}),
        "mode": source.mode or project.mode,
        "model": source.model,
    })
    return database.update_material(owner, restored, source.material)


@app.get("/api/materials/{material_id}/export/{audience}/{file_format}")
async def export_material(
    request: Request,
    material_id: str,
    audience: Literal["students", "answers"],
    file_format: Literal["docx", "pdf", "pptx"],
):
    owner = session_owner(request)
    project = require_project(owner, material_id)
    if file_format == "pptx" and (project.settings.kind not in {"theory", "practice"} or audience != "students"):
        raise HTTPException(422, "PPTX доступен для учебных материалов по теории и практике.")
    response = await call_service(
        request,
        "POST",
        f"{DOCUMENTS_URL}/export/{audience}/{file_format}",
        unavailable="Не удалось подготовить файл. Повторите попытку позже.",
        json=project.model_dump(mode="json", include={"settings", "topics", "material"}, exclude={
            "material": {"quality_review"}, "settings": {"model_id"},
        }),
    )
    signature, media_type = {
        "docx": (b"PK", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        "pdf": (b"%PDF-", "application/pdf"),
        "pptx": (b"PK", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    }[file_format]
    if not response.content.startswith(signature):
        raise HTTPException(502, "Сервис вернул повреждённый документ.")
    disposition = response.headers.get("Content-Disposition", "")
    if not disposition.lower().startswith("attachment"):
        disposition = f'attachment; filename="{audience}.{file_format}"'
    database.record_export(owner)
    return Response(
        response.content,
        media_type=media_type,
        headers={"Content-Disposition": disposition},
    )
