from pathlib import Path, PurePosixPath
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse

from export import MEDIA_TYPES, Audience, ExportRequest, Format, docx_bytes, pdf_bytes
from presentation import pptx_bytes
from program_import import MAX_UPLOAD_SIZE, ProgramError, import_program

app = FastAPI(title="Сервис документов")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/example")
def example():
    return FileResponse(Path(__file__).with_name("program.json"), media_type="application/json")


@app.post("/import")
def import_file(file: Annotated[UploadFile, File()], grade: Annotated[int | None, Form(ge=5, le=9)] = None):
    filename = PurePosixPath((file.filename or "программа").replace("\\", "/")).name
    payload = file.file.read(MAX_UPLOAD_SIZE + 1)
    if len(payload) > MAX_UPLOAD_SIZE:
        raise HTTPException(413, "Размер файла превышает 15 МБ.")
    try:
        return import_program(filename, payload, grade)
    except ProgramError as error:
        raise HTTPException(422, str(error)) from error


@app.post("/export/{audience}/{format}")
def export_file(audience: Audience, format: Format, request: ExportRequest):
    kind, material = request.settings.kind, request.material
    if format == "pptx" and (kind not in {"theory", "practice"} or audience != "students"):
        raise HTTPException(422, "PPTX доступен для учебных материалов по теории и практике.")
    if kind == "theory" and audience == "answers":
        raise HTTPException(422, "Лист ответов доступен для материалов с заданиями.")
    if kind == "theory" and not material.theory or kind == "practice" and not material.practice:
        raise HTTPException(422, "Добавьте содержание перед скачиванием.")
    if kind in {"test", "independent"} and (
        not material.works or any(not work.variants or any(not variant.tasks for variant in work.variants) for work in material.works)
    ):
        raise HTTPException(422, "Добавьте задания перед скачиванием.")
    if format == "pptx":
        content = pptx_bytes(request)
    elif format == "docx":
        content = docx_bytes(request, audience)
    else:
        content = pdf_bytes(request, audience)
    filename = f"russian-{request.settings.grade}-{kind}-{audience}.{format}"
    return Response(
        content, media_type=MEDIA_TYPES[format],
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )
