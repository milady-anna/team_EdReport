import json
from typing import Optional

from database import db


def list_topics(grade: Optional[int] = None, subject: Optional[str] = None) -> list[dict]:
    query = "SELECT topic_id, title, subject_code, subject_title, grade FROM topics WHERE 1=1"
    params: list = []
    if grade is not None:
        query += " AND grade = ?"
        params.append(grade)
    if subject is not None:
        query += " AND subject_code = ?"
        params.append(subject)
    query += " ORDER BY subject_title, grade, title"
    with db() as conn:
        return [dict(r) for r in conn.execute(query, params)]


def list_grades(subject: Optional[str] = None) -> list[int]:
    query = "SELECT DISTINCT grade FROM topics"
    params: list = []
    if subject is not None:
        query += " WHERE subject_code = ?"
        params.append(subject)
    query += " ORDER BY grade"
    with db() as conn:
        return [r["grade"] for r in conn.execute(query, params)]


def get_topic_public(topic_id: str) -> Optional[dict]:
    with db() as conn:
        row = conn.execute(
            "SELECT topic_id, title, subject_code, subject_title, grade FROM topics WHERE topic_id = ?",
            (topic_id,),
        ).fetchone()
    return dict(row) if row else None


def get_topic_full(topic_id: str) -> Optional[dict]:
    """С контекстом и примерами. Только для сервера, в API не отдаётся."""
    with db() as conn:
        row = conn.execute("SELECT * FROM topics WHERE topic_id = ?", (topic_id,)).fetchone()
    if row is None:
        return None
    topic = dict(row)
    topic["examples"] = json.loads(topic["examples"])
    return topic
