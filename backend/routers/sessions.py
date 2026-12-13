from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from config import get_settings
from deps import get_user_id
from schemas import GenerateRequest, PatchRequest, SessionOut
from services import credits, docx_builder, sessions as svc
from services.topics import get_topic_public

router = APIRouter()


@router.post("/api/generate", response_model=SessionOut)
def generate(req: GenerateRequest, user_id: str = Depends(get_user_id)):
    """Синхронная генерация: ответ приходит, когда лист готов (обычно 10-40 секунд).
    При сбое модели кредиты возвращаются, ответ 502."""
    if get_topic_public(req.topic_id) is None:
        raise HTTPException(status_code=404, detail="Тема не найдена")

    # Генерации, зависшие дольше таймаута, не должны блокировать пользователя.
    svc.fail_stale(svc.stale_seconds(), user_id)

    charged = get_settings().credits_per_generation
    try:
        reserved_on = credits.reserve_credits(user_id)
    except credits.InsufficientCreditsError:
        raise HTTPException(status_code=429, detail="Дневной лимит исчерпан. Лимит обновится завтра.")

    try:
        session_id = svc.create_pending(user_id, req.topic_id, req.model_dump(), charged, reserved_on)
    except svc.ActiveJobError:
        credits.refund_credits(user_id, charged, reserved_on)
        raise HTTPException(status_code=409, detail="Предыдущая генерация ещё выполняется")
    except Exception:
        credits.refund_credits(user_id, charged, reserved_on)
        raise

    svc.run_generation(session_id, user_id, req.model_dump())
    row = svc.get_row(session_id)
    if row is None or row["status"] != "done":
        raise HTTPException(status_code=502, detail=(row["error"] if row else None) or svc.USER_FAILURE_MESSAGE)
    return svc.to_out(row)


def _row_or_404(session_id: str):
    if not svc.is_valid_session_id(session_id):
        raise HTTPException(status_code=404, detail="Сессия не найдена или ссылка устарела")
    row = svc.get_row(session_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Сессия не найдена или ссылка устарела")
    return row


@router.get("/api/sessions/{session_id}", response_model=SessionOut)
def get_session(session_id: str):
    """Персональная ссылка: доступна без X-User-Id."""
    return svc.to_out(_row_or_404(session_id))


@router.patch("/api/sessions/{session_id}", response_model=SessionOut)
def patch_session(session_id: str, body: PatchRequest):
    _row_or_404(session_id)
    try:
        return svc.update_tasks(session_id, body.version, body.tasks)
    except svc.NotFound:
        raise HTTPException(status_code=404, detail="Сессия не найдена или ссылка устарела")
    except svc.NotReady:
        raise HTTPException(status_code=409, detail="Задания ещё не готовы")
    except svc.VersionConflict as exc:
        raise HTTPException(status_code=409,
                            detail=f"Лист был изменён в другом окне (актуальная версия: {exc.current})")


@router.get("/api/sessions/{session_id}/export")
def export_session(
    session_id: str,
    kind: Literal["student", "teacher"] = Query(...),
    format: Literal["docx"] = Query("docx"),
):
    row = _row_or_404(session_id)
    if row["status"] != "done":
        raise HTTPException(status_code=409, detail="Задания ещё не готовы")
    session = svc.to_out(row)
    if kind == "student":
        content, name, fallback = docx_builder.build_student(session), "Лист ученика.docx", "student_sheet.docx"
    else:
        content, name, fallback = docx_builder.build_teacher(session), "Лист ответов.docx", "answer_sheet.docx"
    credits.increment_exports(row["user_id"])
    disposition = f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(name)}"
    return Response(content=content, media_type=docx_builder.DOCX_MIME,
                    headers={"Content-Disposition": disposition})
