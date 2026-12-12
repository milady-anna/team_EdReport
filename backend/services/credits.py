import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

from database import get_connection

MSK = ZoneInfo("Europe/Moscow")

CREDITS_PER_DAY = 400
CREDITS_PER_GENERATION = 5


class CreditsError(Exception):
    """Базовая ошибка сервиса кредитов."""
    pass


class InsufficientCreditsError(CreditsError):
    """Недостаточно кредитов для генерации."""
    pass


def _get_today_msk() -> str:
    """Возвращает сегодняшнюю дату в часовом поясе Москвы."""
    return datetime.now(MSK).date().isoformat()


def _ensure_user_exists(user_id: str) -> None:
    """Гарантирует, что запись пользователя есть в БД (с сегодняшней датой)."""
    today = _get_today_msk()
    conn = get_connection()
    conn.execute(
        """
        INSERT INTO users (user_id, credits_used, last_reset, requests_count, exports_count)
        VALUES (?, 0, ?, 0, 0)
        ON CONFLICT(user_id) DO NOTHING
        """,
        (user_id, today),
    )
    conn.commit()
    conn.close()


def _reset_if_needed(user_id: str) -> None:
    """Сбрасывает счётчик, если дата в БД отличается от сегодняшней (по МСК)."""
    today = _get_today_msk()
    conn = get_connection()
    conn.execute(
        """
        UPDATE users
        SET credits_used = 0, last_reset = ?
        WHERE user_id = ? AND last_reset != ?
        """,
        (today, user_id, today),
    )
    conn.commit()
    conn.close()


def get_credits(user_id: str) -> dict:
    """Возвращает текущее состояние кредитов пользователя."""
    _ensure_user_exists(user_id)
    _reset_if_needed(user_id)

    conn = get_connection()
    row = conn.execute(
        "SELECT credits_used, requests_count, exports_count FROM users WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    conn.close()

    if row is None:
        return {
            "credits_left": CREDITS_PER_DAY,
            "credits_used": 0,
            "credits_total": CREDITS_PER_DAY,
            "requests_count": 0,
            "exports_count": 0,
        }

    credits_used = int(row["credits_used"])
    return {
        "credits_left": max(0, CREDITS_PER_DAY - credits_used),
        "credits_used": credits_used,
        "credits_total": CREDITS_PER_DAY,
        "requests_count": int(row["requests_count"]),
        "exports_count": int(row["exports_count"]),
    }


def charge_credits(user_id: str, amount: int = CREDITS_PER_GENERATION) -> None:
    """
    Атомарно списывает кредиты. Бросает InsufficientCreditsError, если лимит исчерпан.
    Использует UPDATE с условием — защита от гонки при параллельных запросах.
    """
    _ensure_user_exists(user_id)
    _reset_if_needed(user_id)

    conn = get_connection()
    try:
        cursor = conn.execute(
            """
            UPDATE users
            SET credits_used = credits_used + ?,
                requests_count = requests_count + 1
            WHERE user_id = ?
              AND (credits_used + ?) <= ?
            """,
            (amount, user_id, amount, CREDITS_PER_DAY),
        )
        conn.commit()

        if cursor.rowcount == 0:
            # Либо пользователь исчез, либо лимит превышен — считаем, что лимит
            raise InsufficientCreditsError(
                f"Дневной лимит исчерпан. Осталось 0 из {CREDITS_PER_DAY} кредитов."
            )
    except sqlite3.Error as e:
        conn.rollback()
        raise CreditsError(f"Ошибка при списании кредитов: {e}")
    finally:
        conn.close()


def increment_exports(user_id: str) -> None:
    """Увеличивает счётчик экспортов (вызывается при успешном скачивании)."""
    conn = get_connection()
    conn.execute(
        "UPDATE users SET exports_count = exports_count + 1 WHERE user_id = ?",
        (user_id,),
    )
    conn.commit()
    conn.close()