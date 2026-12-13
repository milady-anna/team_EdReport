"""SQLite: подключение, схема, миграции, сидирование тем."""
import json
import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from config import BASE_DIR, get_settings

log = logging.getLogger(__name__)

SEED_PATH = BASE_DIR / "seed" / "topics.json"


def _connect() -> sqlite3.Connection:
    path = get_settings().db_path
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    # В SQLite внешние ключи по умолчанию выключены.
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def get_connection() -> sqlite3.Connection:
    """Для обратной совместимости. Предпочтительно использовать db()."""
    return _connect()


@contextmanager
def db():
    """Соединение с коммитом при успехе, откатом при ошибке и гарантированным закрытием."""
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS topics (
        topic_id TEXT PRIMARY KEY,
        subject_code TEXT NOT NULL,
        subject_title TEXT NOT NULL,
        grade INTEGER NOT NULL CHECK (grade BETWEEN 1 AND 11),
        title TEXT NOT NULL,
        context_material TEXT NOT NULL CHECK (length(context_material) <= 2000),
        examples TEXT NOT NULL CHECK (json_valid(examples)),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_topics_subject_grade ON topics(subject_code, grade)",
    """
    CREATE TABLE IF NOT EXISTS users (
        user_id TEXT PRIMARY KEY,
        credits_used INTEGER NOT NULL DEFAULT 0,
        last_reset DATE NOT NULL,
        requests_count INTEGER NOT NULL DEFAULT 0,
        exports_count INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sessions (
        session_id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        topic_id TEXT NOT NULL,
        params TEXT NOT NULL,
        credits_charged INTEGER NOT NULL,
        reserved_on TEXT,
        status TEXT NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending', 'done', 'failed')),
        error TEXT,
        version INTEGER NOT NULL DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP,
        result_data TEXT NOT NULL DEFAULT '[]',
        FOREIGN KEY (user_id) REFERENCES users(user_id),
        FOREIGN KEY (topic_id) REFERENCES topics(topic_id)
    )
    """,
]

# Индексы по новым колонкам создаются после миграции, иначе старая БД не стартует.
INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_sessions_user_status ON sessions(user_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_sessions_created ON sessions(created_at)",
]

# Колонки, которых нет в таблице sessions из ранней версии схемы.
SESSION_MIGRATIONS = [
    ("status", "TEXT NOT NULL DEFAULT 'done'"),
    ("error", "TEXT"),
    ("version", "INTEGER NOT NULL DEFAULT 1"),
    ("reserved_on", "TEXT"),
]


def init_db() -> None:
    """Создаёт таблицы (если их нет), донастраивает старую схему и обновляет темы."""
    with db() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        for statement in SCHEMA:
            conn.execute(statement)
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)")}
        for name, ddl in SESSION_MIGRATIONS:
            if name not in existing:
                conn.execute(f"ALTER TABLE sessions ADD COLUMN {name} {ddl}")
        for statement in INDEXES:
            conn.execute(statement)
    seed_topics()


def seed_topics() -> int:
    """Загружает темы из seed/topics.json. Повторный вызов безопасен (upsert)."""
    if not SEED_PATH.exists():
        log.warning("Файл сидирования не найден: %s", SEED_PATH)
        return 0
    topics = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    with db() as conn:
        for t in topics:
            conn.execute(
                """
                INSERT INTO topics (topic_id, subject_code, subject_title, grade,
                                    title, context_material, examples)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(topic_id) DO UPDATE SET
                    subject_code = excluded.subject_code,
                    subject_title = excluded.subject_title,
                    grade = excluded.grade,
                    title = excluded.title,
                    context_material = excluded.context_material,
                    examples = excluded.examples
                """,
                (
                    t["topic_id"], t["subject_code"], t["subject_title"], t["grade"],
                    t["title"], t["context_material"],
                    json.dumps(t["examples"], ensure_ascii=False),
                ),
            )
    log.info("Темы загружены: %d", len(topics))
    return len(topics)


def cleanup_expired_sessions() -> int:
    """Удаляет сессии старше SESSION_TTL_DAYS."""
    days = get_settings().session_ttl_days
    with db() as conn:
        cur = conn.execute(
            "DELETE FROM sessions WHERE created_at < datetime('now', ?)",
            (f"-{days} days",),
        )
        return cur.rowcount
