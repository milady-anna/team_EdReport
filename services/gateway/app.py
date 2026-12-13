import hashlib
import os
import re
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path, PureWindowsPath
from typing import Annotated, Literal, TypeVar
from uuid import uuid4

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from models import (
    APIModel,
    BatchGenerateRequest,
    DailyUsage,
    GeneratedBatch,
    GeneratedMaterial,
    GenerateRequest,
    Grade,
    Kind,
    LegacyBatchGenerateRequest,
    Material,
    Mode,
    Program,
    ProgramImport,
    Project,
    RelatedProject,
    RestoreRequest,
    RevisionRequest,
    Settings,
    Statistics,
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
GENERATION_TIMEOUT = float(os.getenv("GENERATION_TIMEOUT", "1800"))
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
    if not database.reserve_usage(owner, peer, day, DAILY_LIMIT, DAILY_PEER_LIMIT):
        raise HTTPException(429, "Дневной лимит ИИ исчерпан. Он обновится в полночь по Москве.")
    try:
        response = await call_service(
            request,
            "POST",
            f"{GENERATION_URL}/{operation}",
            unavailable="Сервис генерации сейчас недоступен. Повторите попытку позже.",
            json=payload,
            timeout=httpx.Timeout(GENERATION_TIMEOUT, connect=5),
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


def select_program_topics(program: Program, settings: Settings) -> list[Topic]:
    available = {topic.id: topic for topic in program.topics if topic.grade == settings.grade}
    if any(topic_id not in available for topic_id in settings.topic_ids):
        raise HTTPException(422, "Выберите темы из программы для указанного класса.")
    return [available[topic_id] for topic_id in settings.topic_ids]


def new_project(
    program_id: str,
    settings: Settings,
    topics: list[Topic],
    material: Material,
    mode: Mode,
    *,
    batch_id: str | None = None,
) -> Project:
    now = datetime.now(timezone.utc).isoformat()
    return Project(
        id=uuid4().hex,
        program_id=program_id,
        settings=settings,
        topics=topics,
        material=material,
        mode=mode,
        revision=1,
        created_at=now,
        updated_at=now,
        batch_id=batch_id,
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
    if mode in {"demo", "gigachat", "unconfigured"}:
        return {"status": "ok", "mode": mode}
    return {"status": "degraded", "mode": "unconfigured"}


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


@app.get("/api/materials", response_model=list[Project])
def get_materials(request: Request):
    return database.get_materials(session_owner(request))


@app.get("/api/materials/{material_id}", response_model=Project)
def get_material(request: Request, material_id: str):
    return require_project(session_owner(request), material_id)


@app.post("/api/materials", response_model=Project, status_code=201)
async def create_material(request: Request, payload: GenerateRequest):
    owner = session_owner(request)
    settings = payload.settings
    topics = select_program_topics(require_program(owner, payload.program_id), settings)
    generated = await load_generated(
        request,
        "generate",
        {
            "settings": settings.model_dump(mode="json"),
            "topics": [topic.model_dump(mode="json") for topic in topics],
        },
        GeneratedMaterial,
    )
    project = new_project(payload.program_id, settings, topics, generated.material, generated.mode)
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
        (settings, select_program_topics(program, settings))
        for settings in payload.selections()
    ]
    generated = await load_generated(
        request,
        "generate-batch",
        {
            "materials": [
                {
                    "settings": settings.model_dump(mode="json"),
                    "topics": [topic.model_dump(mode="json") for topic in topics],
                }
                for settings, topics in selections
            ],
        },
        GeneratedBatch,
    )
    materials = {item.kind: item.material for item in generated.materials}
    if (
        len(materials) != len(generated.materials)
        or set(materials) != {settings.kind for settings, _ in selections}
        or any(not has_material_content(kind, material) for kind, material in materials.items())
    ):
        raise HTTPException(502, "Сервис генерации вернул неполный комплект.")
    batch_id = uuid4().hex
    projects = [
        new_project(
            program.id,
            settings,
            topics,
            materials[settings.kind],
            generated.mode,
            batch_id=batch_id,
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
    if not has_material_content(project.settings.kind, payload.material):
        raise HTTPException(422, "Добавьте содержание в материал перед сохранением.")
    if project.material == payload.material:
        return project
    return database.update_material(owner, project, payload.material)


@app.post("/api/materials/{material_id}/revise", response_model=Project)
async def revise_material(request: Request, material_id: str, payload: RevisionRequest):
    owner = session_owner(request)
    project = require_project(owner, material_id, payload.revision)
    generated = await load_generated(
        request,
        "revise",
        {
            "settings": project.settings.model_dump(mode="json"),
            "topics": [topic.model_dump(mode="json") for topic in project.topics],
            "material": project.material.model_dump(mode="json"),
            "instruction": payload.instruction,
        },
        GeneratedMaterial,
    )
    return database.update_material(owner, project.model_copy(update={"mode": generated.mode}), generated.material)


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
    return database.update_material(owner, project, source.material)


@app.get("/api/materials/{material_id}/export/{audience}/{file_format}")
async def export_material(
    request: Request,
    material_id: str,
    audience: Literal["students", "answers"],
    file_format: Literal["docx", "pdf", "pptx"],
):
    owner = session_owner(request)
    project = require_project(owner, material_id)
    if file_format == "pptx" and (project.settings.kind != "theory" or audience != "students"):
        raise HTTPException(422, "Презентация доступна для теории.")
    response = await call_service(
        request,
        "POST",
        f"{DOCUMENTS_URL}/export/{audience}/{file_format}",
        unavailable="Не удалось подготовить файл. Повторите попытку позже.",
        json=project.model_dump(mode="json", include={"settings", "topics", "material"}),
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
