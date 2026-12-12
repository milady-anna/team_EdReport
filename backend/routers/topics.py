import json
from fastapi import APIRouter, Query, HTTPException
from typing import Optional, List
from database import get_connection

router = APIRouter()

@router.get("/api/topics", response_model=List[dict])
async def get_topics(
    grade: Optional[int] = Query(None, description="Класс (1-11)"),
    subject: Optional[str] = Query(None, description="Код предмета (например, 'ru' или 'math')")
):
    """
    Возвращает список тем с возможностью фильтрации по классу и предмету.
    """
    conn = get_connection()
    cursor = conn.cursor()

    # Базовый запрос
    query = "SELECT topic_id, title, subject_title, subject_code, grade FROM topics WHERE 1=1"
    params = []

    # Добавляем фильтры, если они переданы
    if grade is not None:
        query += " AND grade = ?"
        params.append(grade)
        
    if subject is not None:
        query += " AND subject_code = ?"
        params.append(subject)

    # Сортируем по названию предмета и классу
    query += " ORDER BY subject_title, grade, title"

    cursor.execute(query, params)
    rows = cursor.fetchall()
    
    # Превращаем sqlite3.Row в словари
    topics = [dict(row) for row in rows]
    
    conn.close()
    return topics

@router.get("/api/topics/{topic_id}")
async def get_topic(topic_id: str):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM topics WHERE topic_id = ?", (topic_id,))
    row = cursor.fetchone()
    conn.close()

    if row is None:
        raise HTTPException(status_code=404, detail="Тема не найдена")

    topic = dict(row)
    try:
        topic["examples"] = json.loads(topic["examples"])
    except (json.JSONDecodeError, TypeError):
        topic["examples"] = []

    return topic