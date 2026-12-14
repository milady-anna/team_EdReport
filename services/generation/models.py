from hashlib import sha256
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from textbook_catalog import TextbookSubtopic, textbook_subtopics_for


Kind = Literal["theory", "practice", "test", "independent"]
Difficulty = Literal["easy", "medium", "hard", "mixed"]
TaskType = Literal["choice", "fill", "boolean", "short", "extended"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
SubtopicId = Annotated[Text, Field(max_length=128)]
TEXTBOOK_SUBTOPIC_PREFIX = "sub_book_"

KIND_TITLES = {"theory": "Теория", "practice": "Практика", "test": "Контрольная работа", "independent": "Самостоятельная работа"}
ASSESSMENT_KINDS = {"test", "independent"}
PRACTICE_LIMIT = 15
ASSESSMENT_LIMIT = 50
TOPIC_LIMIT = 60
SUBTOPIC_LIMIT = 12
THEORY_SECTION_LIMIT = TOPIC_LIMIT * SUBTOPIC_LIMIT
ModelId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
ModelProvider = Literal["gigachat", "yandex"]
GenerationMode = Literal["demo", "gigachat", "yandex"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Settings(Model):
    subject: Literal["russian"]
    grade: Annotated[int, Field(ge=5, le=9)]
    topic_ids: Annotated[list[Text], Field(min_length=1, max_length=TOPIC_LIMIT)]
    model_id: ModelId | None = None
    subtopic_ids: Annotated[
        dict[Text, Annotated[list[SubtopicId], Field(max_length=SUBTOPIC_LIMIT)]], Field(max_length=TOPIC_LIMIT)
    ] = Field(default_factory=dict)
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
        if not self.subtopic_ids.keys() <= set(self.topic_ids):
            raise ValueError("Подтемы должны относиться к выбранным темам.")
        if any(len(set(ids)) != len(ids) for ids in self.subtopic_ids.values()):
            raise ValueError("Выбранные подтемы не должны повторяться.")
        return self

    def validate_task_types(self) -> None:
        if not self.task_types:
            raise ValueError("Выберите хотя бы один тип задания.")
        if len(self.task_types) > self.task_count:
            raise ValueError("Количество заданий должно быть не меньше числа выбранных типов.")


class SubtopicIdea(Model):
    title: Title
    description: Annotated[Text, Field(max_length=2000)]


class SourceRef(Model):
    title: Title
    url: Annotated[str, StringConstraints(
        strip_whitespace=True, pattern=r"^https://(?:old-rozental\.ru|rusneb\.ru|search\.rsl\.ru|www\.berlinschool\.edusite\.ru|edu\.tatar\.ru|gramota\.ru|(?:(?:media|events|s3)\.)?prosv\.ru)/[^\s]+$", max_length=2048,
    )]
    kind: Literal["reference", "textbook"] = "reference"
    basis: Literal["contents", "excerpt", "checked"] = "excerpt"


class TextbookSelection(Model):
    key: Annotated[Text, Field(max_length=128)]
    locator: Annotated[Text, Field(max_length=100)]
    source: SourceRef

    @model_validator(mode="after")
    def validate_source(self):
        if self.source.kind != "textbook":
            raise ValueError("Для параграфа нужен источник учебника.")
        return self


class Subtopic(SubtopicIdea):
    id: SubtopicId
    textbook: TextbookSelection | None = None

    @classmethod
    def from_textbook(cls, topic_id: str, grade: int, item: TextbookSubtopic) -> "Subtopic":
        digest = sha256(f"{topic_id}:{grade}:{item.key}".encode()).hexdigest()[:24]
        return cls(
            id=f"{TEXTBOOK_SUBTOPIC_PREFIX}{digest}",
            title=item.title,
            description=item.description,
            textbook=TextbookSelection(
                key=item.key,
                locator=item.locator,
                source=SourceRef(title=item.reference.title, url=item.reference.url, kind="textbook", basis=item.reference.basis),
            ),
        )


class Topic(Model):
    id: Text
    title: Title
    grade: Annotated[int, Field(ge=5, le=9)]
    context: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80_000)] = ""
    page: Annotated[int, Field(ge=1)] | None = None
    subtopics: Annotated[list[Subtopic], Field(max_length=SUBTOPIC_LIMIT)] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_subtopics(self):
        if len({item.id for item in self.subtopics}) != len(self.subtopics):
            raise ValueError("Подтемы не должны повторяться.")
        return self


class SuggestSubtopicsRequest(Model):
    topic: Topic


class SuggestSubtopicsResponse(Model):
    subtopics: Annotated[list[Subtopic], Field(min_length=1, max_length=9)]
    sources: Annotated[list[SourceRef], Field(max_length=12)] = Field(default_factory=list)
    origin: Literal["textbook", "gigachat", "yandex"] = "gigachat"

    @model_validator(mode="after")
    def validate_origin(self):
        if self.origin == "textbook" and any(item.textbook is None for item in self.subtopics):
            raise ValueError("Для каждой подтемы учебника нужен подтверждённый параграф.")
        if self.origin != "textbook" and (len(self.subtopics) < 2 or any(item.textbook for item in self.subtopics)):
            raise ValueError("Для подбора по программе передайте как минимум две подтемы без параграфов.")
        return self


RuleText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
ExampleText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
Header = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Cell = Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)]


class TheoryExample(Model):
    text: ExampleText
    explanation: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2500)]


class TheoryRule(Model):
    text: RuleText
    example: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1500)] = ""
    explanation: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2500)] = ""

    @model_validator(mode="before")
    @classmethod
    def read_legacy_rule(cls, value):
        return {"text": value} if isinstance(value, str) else value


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
    rules: Annotated[list[TheoryRule], Field(max_length=12)] = Field(default_factory=list)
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


class QualityReview(Model):
    checked_sections: int = Field(default=0, ge=0)
    checked_tasks: int = Field(default=0, ge=0)
    corrected: int = Field(default=0, ge=0)
    issues: Annotated[list[Annotated[Text, Field(max_length=400)]], Field(max_length=24)] = Field(default_factory=list)
    partial: bool = False


class Material(Model):
    title: Title
    theory: Annotated[list[TheoryBlock], Field(max_length=THEORY_SECTION_LIMIT)]
    practice: Annotated[list[Task], Field(max_length=PRACTICE_LIMIT)]
    works: Annotated[list[Work], Field(max_length=5)]
    sources: Annotated[list[SourceRef], Field(max_length=12)] = Field(default_factory=list)
    quality_review: QualityReview | None = None


class GenerateRequest(Model):
    settings: Settings
    topics: Annotated[list[Topic], Field(min_length=1, max_length=TOPIC_LIMIT)]
    approved_rules: Annotated[
        dict[Text, Annotated[list[TheoryRule], Field(max_length=8)]], Field(max_length=TOPIC_LIMIT)
    ] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_topics(self):
        topic_by_id = {topic.id: topic for topic in self.topics}
        if len(topic_by_id) != len(self.topics) or set(topic_by_id) != set(self.settings.topic_ids):
            raise ValueError("Передайте только выбранные темы рабочей программы.")
        if not self.approved_rules.keys() <= topic_by_id.keys() or sum(map(len, self.approved_rules.values())) > 24:
            raise ValueError("Передайте до 24 утверждённых правил только по выбранным темам.")
        if any(not rule.example for rules in self.approved_rules.values() for rule in rules):
            raise ValueError("У каждого утверждённого правила должен быть пример.")
        if any(topic.grade != self.settings.grade for topic in self.topics):
            raise ValueError("Темы должны относиться к выбранному классу.")
        for topic in self.topics:
            selected = self.settings.subtopic_ids.get(topic.id, [])
            supplied = {item.id: item for item in topic.subtopics}
            if set(selected) != supplied.keys():
                raise ValueError("Передайте только выбранные подтемы и их названия.")
            if any(item.textbook or item.id.startswith(TEXTBOOK_SUBTOPIC_PREFIX) for item in supplied.values()):
                textbook_options = {item.key: item for item in textbook_subtopics_for(topic)}
                for item in topic.subtopics:
                    if not item.textbook and not item.id.startswith(TEXTBOOK_SUBTOPIC_PREFIX):
                        continue
                    option = textbook_options.get(item.textbook.key) if item.textbook else None
                    if option is None:
                        raise ValueError("Выбранный параграф не относится к этой теме и классу.")
                    canonical = Subtopic.from_textbook(topic.id, topic.grade, option)
                    if canonical.id != item.id or option.locator != item.textbook.locator:
                        raise ValueError("Идентификатор или номер параграфа не соответствует выбранной подтеме.")
                    supplied[item.id] = canonical
            topic_by_id[topic.id] = topic.model_copy(update={"subtopics": [supplied[identifier] for identifier in selected]})
        self.topics = [topic_by_id[topic_id] for topic_id in self.settings.topic_ids]
        return self


class ReviseRequest(GenerateRequest):
    material: Material
    instruction: Annotated[Text, Field(max_length=5000)]


class ModelInfo(Model):
    id: ModelId
    label: Title
    provider: ModelProvider


class ModelCatalog(Model):
    models: list[ModelInfo]
    default_model_id: ModelId | None = None
    provider_issues: dict[ModelProvider, str] = Field(default_factory=dict)


class GenerateResponse(Model):
    material: Material
    mode: GenerationMode
    model: ModelInfo | None = None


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
                approved_rules=self.approved_rules,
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
    mode: GenerationMode | None = None
    model: ModelInfo | None = None


class GenerateBatchResponse(Model):
    mode: GenerationMode
    materials: Annotated[list[MaterialEntry], Field(min_length=2, max_length=4)]


def material_title(settings: Settings, topics: list[Topic]) -> str:
    titles = [title for topic in topics for title in ([item.title for item in topic.subtopics] or [topic.title])]
    topic_list = ", ".join(titles)
    if len(topic_list) > 140:
        topic_list = (
            f"{titles[0][:139].rstrip()}…"
            if len(titles) == 1 and topics[0].subtopics
            else f"{titles[0][:105].rstrip()}… и другие темы"
        )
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
