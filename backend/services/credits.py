"""Кредиты: резервирование до генерации, возврат при ошибке.

Схема: reserve_credits() -> генерация -> record_request() при успехе
или refund_credits() при неудаче. Параллельные запросы не могут потратить
больше лимита: проверка и списание выполняются одним UPDATE.
"""
from datetime import datetime
from zoneinfo import ZoneInfo

from config import get_settings
from database import db


class CreditsError(Exception):
    pass


class InsufficientCreditsError(CreditsError):
    pass


def _today() -> str:
    return datetime.now(ZoneInfo(get_settings().timezone)).date().isoformat()


def _ensure_and_reset(conn, user_id: str, today: str) -> None:
    conn.execute(
        "INSERT INTO users (user_id, credits_used, last_reset) VALUES (?, 0, ?) "
        "ON CONFLICT(user_id) DO NOTHING",
        (user_id, today),
    )
    conn.execute(
        "UPDATE users SET credits_used = 0, last_reset = ? "
        "WHERE user_id = ? AND last_reset != ?",
        (today, user_id, today),
    )


def get_credits(user_id: str) -> dict:
    total = get_settings().credits_per_day
    with db() as conn:
        _ensure_and_reset(conn, user_id, _today())
        row = conn.execute(
            "SELECT credits_used, requests_count, exports_count FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()
    used = int(row["credits_used"])
    left = max(0, total - used)
    return {
        "credits_left": left,
        "credits_used": used,
        "credits_total": total,
        "percent_left": round(100 * left / total) if total else 0,
        "requests_count": int(row["requests_count"]),
        "exports_count": int(row["exports_count"]),
    }


def reserve_credits(user_id: str, amount: int | None = None) -> str:
    """Списывает кредиты. Возвращает дату резерва (нужна для корректного возврата)."""
    s = get_settings()
    amount = s.credits_per_generation if amount is None else amount
    today = _today()
    with db() as conn:
        _ensure_and_reset(conn, user_id, today)
        cur = conn.execute(
            "UPDATE users SET credits_used = credits_used + ? "
            "WHERE user_id = ? AND credits_used + ? <= ?",
            (amount, user_id, amount, s.credits_per_day),
        )
        if cur.rowcount == 0:
            raise InsufficientCreditsError("Дневной лимит исчерпан")
    return today


def refund_in_txn(conn, user_id: str, amount: int, reserved_on: str | None) -> None:
    """Возврат внутри чужой транзакции. Если сутки сменились, возвращать нечего."""
    if not amount:
        return
    conn.execute(
        "UPDATE users SET credits_used = MAX(0, credits_used - ?) "
        "WHERE user_id = ? AND last_reset = ?",
        (amount, user_id, reserved_on),
    )


def refund_credits(user_id: str, amount: int, reserved_on: str) -> None:
    with db() as conn:
        refund_in_txn(conn, user_id, amount, reserved_on)


def record_request(user_id: str) -> None:
    with db() as conn:
        conn.execute("UPDATE users SET requests_count = requests_count + 1 WHERE user_id = ?",
                     (user_id,))


def increment_exports(user_id: str) -> None:
    with db() as conn:
        conn.execute("UPDATE users SET exports_count = exports_count + 1 WHERE user_id = ?",
                     (user_id,))
