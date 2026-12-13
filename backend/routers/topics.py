from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query

from schemas import TopicOut
from services import topics as topics_service

router = APIRouter()


@router.get("/api/topics", response_model=List[TopicOut])
def get_topics(
    grade: Optional[int] = Query(None, ge=1, le=11, description="Класс (1-11)"),
    subject: Optional[str] = Query(None, max_length=20, description="Код предмета, например ru"),
):
    return topics_service.list_topics(grade, subject)


@router.get("/api/topics/grades", response_model=List[int])
def get_grades(subject: Optional[str] = Query(None, max_length=20)):
    """Классы, для которых есть темы (чтобы не показывать пустой список)."""
    return topics_service.list_grades(subject)


@router.get("/api/topics/{topic_id}", response_model=TopicOut)
def get_topic(topic_id: str):
    topic = topics_service.get_topic_public(topic_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="Тема не найдена")
    return topic
