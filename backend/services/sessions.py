"""Работа с сессиями (результатами генерации) и фоновый пайплайн."""
import json
import logging
import uuid
from typing import Optional

from pydantic import TypeAdapter

from config import get_settings
from database import db
from schemas import GenerateRequest, Task
from services import credits
from services.llm import get_llm
from services.prompting import (
    GenerationValidationError, build_plan, build_prompts, parse_and_validate,
)
from services.topics import get_topic_full, get_topic_public

log = logging.getLogger(__name__)
_tasks_adapter = TypeAdapter(list[Task])

USER_FAILURE_MESSAGE = "Не удалось сгенерировать задания. Кредиты возвращены, попробуйте ещё раз."


class SessionError(Exception):
    pass


class ActiveJobError(SessionError):
    pass


class NotFound(SessionError):
    pass


class NotReady(SessionError):
    pass


class VersionConflict(SessionError):
    def __init__(self, current: int):
        super().__init__("version conflict")
        self.current = current


def stale_seconds() -> int:
    return get_settings().llm_timeout * 3


def is_valid_session_id(value: str) -> bool:
    try:
        return str(uuid.UUID(value)) == value.lower()
    except (ValueError, AttributeError, TypeError):
        return False


def create_pending(user_id: str, topic_id: str, params: dict, credits_charged: int,
                   reserved_on: str) -> str:
    """Атомарно проверяет, что у пользователя нет активной генерации, и создаёт сессию."""
    session_id = str(uuid.uuid4())
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        active = conn.execute(
            "SELECT 1 FROM sessions WHERE user_id = ? AND status = 'pending' "
            "AND created_at > datetime('now', ?)",
            (user_id, f"-{stale_seconds()} seconds"),
        ).fetchone()
        if active:
            raise ActiveJobError()
        conn.execute(
            "INSERT INTO sessions (session_id, user_id, topic_id, params, credits_charged, "
            "reserved_on, status, result_data) VALUES (?, ?, ?, ?, ?, ?, 'pending', '[]')",
            (session_id, user_id, topic_id, json.dumps(params, ensure_ascii=False),
             credits_charged, reserved_on),
        )
    return session_id


def get_row(session_id: str):
    with db() as conn:
        return conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()


def to_out(row) -> dict:
    return {
        "session_id": row["session_id"],
        "status": row["status"],
        "topic": get_topic_public(row["topic_id"]),
        "params": json.loads(row["params"]),
        "tasks": json.loads(row["result_data"]) if row["status"] == "done" else [],
        "error": row["error"],
        "version": row["version"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def load_tasks(row) -> list:
    return _tasks_adapter.validate_python(json.loads(row["result_data"]))


def mark_done(session_id: str, user_id: str, tasks: list) -> None:
    data = json.dumps([t.model_dump() for t in tasks], ensure_ascii=False)
    with db() as conn:
        cur = conn.execute(
            "UPDATE sessions SET status = 'done', result_data = ?, error = NULL, "
            "updated_at = CURRENT_TIMESTAMP WHERE session_id = ? AND status = 'pending'",
            (data, session_id),
        )
    if cur.rowcount:
        credits.record_request(user_id)


def mark_failed_and_refund(session_id: str, message: str = USER_FAILURE_MESSAGE) -> bool:
    """pending -> failed и возврат кредитов. Идемпотентно: второй вызов ничего не делает."""
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if row is None or row["status"] != "pending":
            return False
        conn.execute(
            "UPDATE sessions SET status = 'failed', error = ?, credits_charged = 0, "
            "updated_at = CURRENT_TIMESTAMP WHERE session_id = ?",
            (message, session_id),
        )
        credits.refund_in_txn(conn, row["user_id"], row["credits_charged"], row["reserved_on"])
    return True


def fail_stale(max_age_seconds: int, user_id: Optional[str] = None) -> int:
    """Завершает «зависшие» генерации (рестарт сервера, упавший поток)."""
    query = "SELECT session_id FROM sessions WHERE status = 'pending' AND created_at <= datetime('now', ?)"
    params: list = [f"-{max_age_seconds} seconds"]
    if user_id:
        query += " AND user_id = ?"
        params.append(user_id)
    with db() as conn:
        ids = [r["session_id"] for r in conn.execute(query, params)]
    return sum(1 for sid in ids if mark_failed_and_refund(sid))


def update_tasks(session_id: str, version: Optional[int], tasks: list) -> dict:
    data = json.dumps([t.model_dump() for t in tasks], ensure_ascii=False)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if row is None:
            raise NotFound()
        if row["status"] != "done":
            raise NotReady()
        if version is not None and row["version"] != version:
            raise VersionConflict(row["version"])
        conn.execute(
            "UPDATE sessions SET result_data = ?, version = version + 1, "
            "updated_at = CURRENT_TIMESTAMP WHERE session_id = ?",
            (data, session_id),
        )
    return to_out(get_row(session_id))


def run_generation(session_id: str, user_id: str, req_data: dict) -> None:
    """Выполняет генерацию. Любая ошибка переводит сессию в failed и возвращает кредиты."""
    try:
        req = GenerateRequest.model_validate(req_data)
        topic = get_topic_full(req.topic_id)
        plan = build_plan(req)
        system, user_prompt = build_prompts(topic, plan, req.wishes, topic["grade"])
        llm = get_llm()

        last_error: Exception = GenerationValidationError("нет ответа")
        tasks = None
        for attempt in (1, 2):
            prompt = user_prompt if attempt == 1 else (
                user_prompt + f"\n\nПредыдущий ответ не подошёл: {last_error}. "
                "Верни только корректный JSON по заданному плану."
            )
            raw = llm.complete(system, prompt)  # ошибка сервиса модели: без повтора, запрос синхронный
            try:
                tasks = parse_and_validate(raw, plan)
                break
            except GenerationValidationError as exc:
                last_error = exc
                log.warning("Генерация %s, попытка %d: ответ не подошёл: %s", session_id, attempt, exc)
        if tasks is None:
            raise last_error
        mark_done(session_id, user_id, tasks)
    except Exception:
        log.exception("Генерация %s завершилась ошибкой", session_id)
        try:
            mark_failed_and_refund(session_id)
        except Exception:
            log.exception("Не удалось пометить сессию %s как failed", session_id)
