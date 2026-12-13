from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


Kind = Literal["theory", "practice", "test", "independent"]
Difficulty = Literal["easy", "medium", "hard", "mixed"]
TaskType = Literal["choice", "fill", "boolean", "short", "extended"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]

KIND_TITLES = {"theory": "Теория", "practice": "Практика", "test": "Контрольная работа", "independent": "Самостоятельная работа"}
ASSESSMENT_KINDS = {"test", "independent"}
PRACTICE_LIMIT = 15
ASSESSMENT_LIMIT = 50


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Settings(Model):
    subject: Literal["russian"]
    grade: Annotated[int, Field(ge=5, le=9)]
    topic_ids: Annotated[list[Text], Field(min_length=1, max_length=60)]
    kind: Kind
    difficulty: Difficulty
    assignment_count: Annotated[int, Field(ge=1, le=5)] = 1
    variant_count: Annotated[int, Field(ge=1, le=4)] = 1
    task_count: Annotated[int, Field(ge=1, le=ASSESSMENT_LIMIT)] = 6
    task_types: Annotated[list[TaskType], Field(max_length=5)] = Field(default_factory=lambda: ["choice", "short"])
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)] = ""

    @model_validator(mode="after")
    def validate_selection(self):
        if self.kind == "practice" and self.task_count > PRACTICE_LIMIT:
            raise ValueError(f"В практике может быть до {PRACTICE_LIMIT} заданий.")
        if self.kind != "theory":
            self.validate_task_types()
        if len(set(self.topic_ids)) != len(self.topic_ids) or len(set(self.task_types)) != len(self.task_types):
            raise ValueError("Темы и типы заданий должны быть уникальными.")
        return self

    def validate_task_types(self) -> None:
        if not self.task_types:
            raise ValueError("Выберите хотя бы один тип задания.")
        if len(self.task_types) > self.task_count:
            raise ValueError("Количество заданий должно быть не меньше числа выбранных типов.")


class Topic(Model):
    id: Text
    title: Title
    grade: Annotated[int, Field(ge=5, le=9)]
    context: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80_000)] = ""
    page: Annotated[int, Field(ge=1)] | None = None


RuleText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
ExampleText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
Header = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Cell = Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)]


class TheoryExample(Model):
    text: ExampleText
    explanation: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2500)]


class TheoryTable(Model):
    title: Title
    headers: Annotated[list[Header], Field(min_length=2, max_length=4)]
    rows: Annotated[list[list[Cell]], Field(max_length=10)]

    @model_validator(mode="after")
    def validate_rows(self):
        if any(len(row) != len(self.headers) for row in self.rows):
            raise ValueError("Строки таблицы должны совпадать по числу столбцов с заголовком.")
        return self


class TheoryChapter(Model):
    title: Annotated[Text, Field(max_length=160)]
    body: Annotated[Text, Field(max_length=6000)]


class TheoryBlock(Model):
    title: Title
    body: Annotated[Text, Field(max_length=20_000)]
    chapters: Annotated[list[TheoryChapter], Field(max_length=8)] = Field(default_factory=list)
    rules: Annotated[list[RuleText], Field(max_length=12)] = Field(default_factory=list)
    examples: Annotated[list[TheoryExample], Field(max_length=12)] = Field(default_factory=list)
    exceptions: Annotated[list[RuleText], Field(max_length=12)] = Field(default_factory=list)
    tables: Annotated[list[TheoryTable], Field(max_length=3)] = Field(default_factory=list)


class Task(Model):
    type: TaskType
    prompt: Annotated[Text, Field(max_length=10_000)]
    example: Annotated[str, StringConstraints(strip_whitespace=True, max_length=10_000)] = ""
    hint: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
    options: Annotated[list[Title], Field(max_length=8)] = Field(default_factory=list)
    answer: Annotated[Text, Field(max_length=5000)]
    explanation: Annotated[str, StringConstraints(strip_whitespace=True, max_length=6000)] = ""

    @model_validator(mode="after")
    def validate_options(self):
        if self.type == "choice":
            if len(self.options) < 2 or len({option.casefold() for option in self.options}) != len(self.options):
                raise ValueError("Для теста нужны как минимум два разных варианта ответа.")
        elif self.type == "boolean":
            if self.options not in ([], ["Верно", "Неверно"]):
                raise ValueError("Для задания «Верно / неверно» допустимы только эти два варианта.")
        elif self.options:
            raise ValueError("Варианты ответа допустимы только для закрытых заданий.")
        return self


class Variant(Model):
    title: Title
    tasks: Annotated[list[Task], Field(min_length=1, max_length=ASSESSMENT_LIMIT)]


class Work(Model):
    title: Title
    variants: Annotated[list[Variant], Field(min_length=1, max_length=4)]


class Material(Model):
    title: Title
    theory: Annotated[list[TheoryBlock], Field(max_length=60)]
    practice: Annotated[list[Task], Field(max_length=PRACTICE_LIMIT)]
    works: Annotated[list[Work], Field(max_length=5)]


class GenerateRequest(Model):
    settings: Settings
    topics: Annotated[list[Topic], Field(min_length=1, max_length=60)]

    @model_validator(mode="after")
    def validate_topics(self):
        topic_by_id = {topic.id: topic for topic in self.topics}
        if len(topic_by_id) != len(self.topics) or set(topic_by_id) != set(self.settings.topic_ids):
            raise ValueError("Передайте только выбранные темы рабочей программы.")
        if any(topic.grade != self.settings.grade for topic in self.topics):
            raise ValueError("Темы должны относиться к выбранному классу.")
        self.topics = [topic_by_id[topic_id] for topic_id in self.settings.topic_ids]
        return self


class ReviseRequest(GenerateRequest):
    material: Material
    instruction: Annotated[Text, Field(max_length=5000)]


class GenerateResponse(Model):
    material: Material
    mode: Literal["demo", "gigachat"]


class LegacyGenerateBatchRequest(GenerateRequest):
    kinds: Annotated[list[Kind], Field(min_length=2, max_length=4)]

    @model_validator(mode="after")
    def validate_kinds(self):
        if len(set(self.kinds)) != len(self.kinds):
            raise ValueError("Виды материалов должны быть уникальными.")
        if self.settings.kind != self.kinds[0]:
            raise ValueError("Основной вид материала должен стоять первым в списке.")
        self.settings.validate_task_types()
        return self

    def requests(self) -> list[GenerateRequest]:
        return [
            GenerateRequest(
                settings=self.settings.model_copy(update={
                    "kind": kind,
                    "assignment_count": self.settings.assignment_count if kind == "independent" else 1,
                    "variant_count": self.settings.variant_count if kind in ASSESSMENT_KINDS else 1,
                    "task_count": min(self.settings.task_count, PRACTICE_LIMIT) if kind == "practice" else self.settings.task_count,
                }),
                topics=self.topics,
            )
            for kind in self.kinds
        ]


class GenerateBatchRequest(Model):
    materials: Annotated[list[GenerateRequest], Field(min_length=2, max_length=4)]

    @model_validator(mode="after")
    def validate_kinds(self):
        if len({material.settings.kind for material in self.materials}) != len(self.materials):
            raise ValueError("Виды материалов должны быть уникальными.")
        return self

    def requests(self) -> list[GenerateRequest]:
        return [
            request.model_copy(update={"settings": request.settings.model_copy(update={
                "assignment_count": request.settings.assignment_count if request.settings.kind == "independent" else 1,
                "variant_count": request.settings.variant_count if request.settings.kind in ASSESSMENT_KINDS else 1,
            })})
            for request in self.materials
        ]


class MaterialEntry(Model):
    kind: Kind
    material: Material


class GenerateBatchResponse(Model):
    mode: Literal["demo", "gigachat"]
    materials: Annotated[list[MaterialEntry], Field(min_length=2, max_length=4)]


def material_title(settings: Settings, topics: list[Topic]) -> str:
    topic_list = ", ".join(topic.title for topic in topics)
    if len(topic_list) > 140:
        topic_list = f"{topics[0].title[:105].rstrip()}… и другие темы"
    return f"{KIND_TITLES[settings.kind]}. {topic_list}"


def broad_language_topic(title: str) -> Literal["noun", "adjective", "verb"] | None:
    normalized = " ".join(title.casefold().strip(" .").split()).removesuffix(" как часть речи")
    if normalized in {"имя существительное", "существительное"}:
        return "noun"
    if normalized in {"имя прилагательное", "прилагательное"}:
        return "adjective"
    if normalized == "глагол":
        return "verb"
    return None


def work_title(settings: Settings, index: int) -> str:
    title = KIND_TITLES[settings.kind]
    return title if settings.assignment_count == 1 else f"{title} №{index + 1}"


def task_schedule(settings: Settings, offset: int = 0, limit: int = ASSESSMENT_LIMIT) -> list[tuple[TaskType, Difficulty]]:
    difficulties: tuple[Difficulty, ...] = ("easy", "medium", "hard") if settings.difficulty == "mixed" else (settings.difficulty,)
    return [
        (settings.task_types[index % len(settings.task_types)], difficulties[(index + offset) % len(difficulties)])
        for index in range(min(settings.task_count, limit))
    ]


def practice_schedule(settings: Settings) -> list[tuple[TaskType, Difficulty]]:
    schedule = task_schedule(settings, limit=PRACTICE_LIMIT)
    levels = sorted((difficulty for _, difficulty in schedule), key=("easy", "medium", "hard").index)
    return [(kind, difficulty) for (kind, _), difficulty in zip(schedule, levels, strict=True)]
