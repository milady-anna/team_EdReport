"""Pydantic-схемы: запросы, задания и ответы API."""
import re
from typing import Annotated, Literal, Optional, Union

from pydantic import (
    BaseModel, BeforeValidator, Field, StringConstraints, field_validator,
    model_validator,
)

TaskType = Literal["choice", "fill_blank", "true_false", "short_answer"]
Difficulty = Literal["easy", "medium", "hard"]
ALL_TASK_TYPES = ["choice", "fill_blank", "true_false", "short_answer"]

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text(value):
    """Убирает управляющие символы: они ломают XML внутри DOCX."""
    if isinstance(value, str):
        return _CONTROL_CHARS.sub("", value)
    return value


def Text(min_length: int = 1, max_length: int = 500):
    return Annotated[
        str,
        BeforeValidator(clean_text),
        StringConstraints(strip_whitespace=True, min_length=min_length, max_length=max_length),
    ]


# ---------- Задания ----------

class ChoiceTask(BaseModel):
    type: Literal["choice"]
    difficulty: Difficulty = "medium"
    question: Text(3, 500)
    options: list[Text(1, 200)] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3)

    @model_validator(mode="after")
    def options_unique(self):
        normalized = [o.casefold() for o in self.options]
        if len(set(normalized)) != len(normalized):
            raise ValueError("Варианты ответа не должны повторяться")
        return self


class FillBlankTask(BaseModel):
    type: Literal["fill_blank"]
    difficulty: Difficulty = "medium"
    question: Text(3, 500)
    answer: Text(1, 100)
    accepted_answers: list[Text(1, 100)] = Field(default_factory=list, max_length=10)

    @field_validator("question")
    @classmethod
    def has_blank(cls, v):
        if "___" not in v:
            raise ValueError("В задании на пропуск должно быть место для ответа (____)")
        return v


class TrueFalseTask(BaseModel):
    type: Literal["true_false"]
    difficulty: Difficulty = "medium"
    question: Text(3, 500)
    answer: bool


class ShortAnswerTask(BaseModel):
    type: Literal["short_answer"]
    difficulty: Difficulty = "medium"
    question: Text(3, 500)
    answer: Text(1, 200)
    accepted_answers: list[Text(1, 200)] = Field(default_factory=list, max_length=10)


Task = Annotated[
    Union[ChoiceTask, FillBlankTask, TrueFalseTask, ShortAnswerTask],
    Field(discriminator="type"),
]


class TaskList(BaseModel):
    tasks: list[Task] = Field(min_length=1, max_length=30)


# ---------- Запрос генерации ----------

class Distribution(BaseModel):
    easy: int = Field(0, ge=0)
    medium: int = Field(0, ge=0)
    hard: int = Field(0, ge=0)


class GenerateRequest(BaseModel):
    topic_id: str = Field(min_length=1, max_length=100)
    tasks_count: int = Field(ge=1, le=30)
    difficulty: Literal["easy", "medium", "hard", "mixed"]
    distribution: Optional[Distribution] = None
    task_types: list[TaskType] = Field(min_length=1, max_length=4)
    wishes: str = Field(default="", max_length=1000)
    large_font: bool = False
    template: Literal["classic"] = "classic"

    @field_validator("task_types")
    @classmethod
    def unique_types(cls, v):
        return list(dict.fromkeys(v))  # убираем повторы, сохраняя порядок

    @field_validator("wishes")
    @classmethod
    def clean_wishes(cls, v):
        return clean_text(v).strip()

    @model_validator(mode="after")
    def check_consistency(self):
        if self.tasks_count < len(self.task_types):
            raise ValueError("Заданий должно быть не меньше, чем выбранных типов")
        if self.difficulty == "mixed":
            d = self.distribution
            if d is None:
                raise ValueError("Для смешанной сложности укажите распределение по уровням")
            if d.easy + d.medium + d.hard != self.tasks_count:
                raise ValueError("Сумма заданий по уровням должна равняться их общему количеству")
        elif self.distribution is not None:
            raise ValueError("Распределение по уровням допустимо только для смешанной сложности")
        return self


class PatchRequest(BaseModel):
    # Если version передана, сохранение отклоняется при конфликте (409).
    # Без неё действует правило «последняя запись побеждает».
    version: Optional[int] = Field(default=None, ge=1)
    tasks: list[Task] = Field(min_length=1, max_length=30)


# ---------- Ответы API ----------

class TopicOut(BaseModel):
    topic_id: str
    title: str
    subject_code: str
    subject_title: str
    grade: int


class CreditsOut(BaseModel):
    credits_left: int
    credits_used: int
    credits_total: int
    percent_left: int
    requests_count: int
    exports_count: int


class SessionOut(BaseModel):
    session_id: str
    status: Literal["pending", "done", "failed"]
    topic: TopicOut
    params: dict
    tasks: list[Task]
    error: Optional[str] = None
    version: int
    created_at: str
    updated_at: Optional[str] = None
