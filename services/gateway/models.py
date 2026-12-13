from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


TaskType = Literal["choice", "fill", "boolean", "short", "extended"]
Kind = Literal["theory", "practice", "test", "independent"]
Mode = Literal["demo", "gigachat", "unconfigured"]
Grade = Annotated[int, Field(ge=5, le=9)]
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
Prompt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)]
Answer = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
TheoryPoint = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
TheoryExampleText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
TableHeader = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
TableCell = Annotated[str, StringConstraints(max_length=400)]
PRACTICE_TASK_LIMIT = 15
ASSESSMENT_TASK_LIMIT = 50


class APIModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Topic(APIModel):
    id: Identifier
    title: Title
    grade: Grade
    context: str = Field(max_length=20_000)
    page: int | None = Field(default=None, ge=1)


class ProgramImport(APIModel):
    title: Title
    filename: str = Field(min_length=1, max_length=512)
    topics: list[Topic] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def unique_topic_ids(self):
        if len({topic.id for topic in self.topics}) != len(self.topics):
            raise ValueError("Идентификаторы тем должны быть уникальными")
        return self


class Program(ProgramImport):
    id: Identifier


class Settings(APIModel):
    subject: Literal["russian"]
    grade: Grade
    topic_ids: list[Identifier] = Field(min_length=1, max_length=60)
    kind: Kind
    difficulty: Literal["easy", "medium", "hard", "mixed"]
    assignment_count: int = Field(ge=1, le=5)
    variant_count: int = Field(ge=1, le=4)
    task_count: int = Field(ge=1, le=ASSESSMENT_TASK_LIMIT)
    task_types: list[TaskType] = Field(max_length=5)
    notes: str = Field(max_length=5000)

    @model_validator(mode="after")
    def check_selections(self):
        if self.kind != "theory":
            self.check_tasks()
        if len(set(self.topic_ids)) != len(self.topic_ids):
            raise ValueError("Темы не должны повторяться")
        if len(set(self.task_types)) != len(self.task_types):
            raise ValueError("Типы заданий не должны повторяться")
        return self

    def check_tasks(self):
        if self.kind == "practice" and self.task_count > PRACTICE_TASK_LIMIT:
            raise ValueError(f"Для практики можно выбрать до {PRACTICE_TASK_LIMIT} заданий")
        if not self.task_types:
            raise ValueError("Выберите хотя бы один тип заданий")
        if len(self.task_types) > self.task_count:
            raise ValueError("Количество заданий должно быть не меньше числа выбранных типов")

    def for_kind(self, kind: Kind) -> "Settings":
        return self.model_copy(
            update={
                "kind": kind,
                "assignment_count": self.assignment_count if kind == "independent" else 1,
                "variant_count": self.variant_count if kind in {"test", "independent"} else 1,
                "task_count": min(self.task_count, PRACTICE_TASK_LIMIT) if kind == "practice" else self.task_count,
            }
        )


class TheoryExample(APIModel):
    text: TheoryExampleText
    explanation: str = Field(max_length=2500)


class TheoryTable(APIModel):
    title: Title
    headers: list[TableHeader] = Field(min_length=2, max_length=4)
    rows: list[list[TableCell]] = Field(max_length=10)

    @model_validator(mode="after")
    def check_column_count(self):
        if any(len(row) != len(self.headers) for row in self.rows):
            raise ValueError("Число ячеек в каждой строке должно совпадать с числом столбцов")
        return self


class TheoryChapter(APIModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=6000)]


class TheoryBlock(APIModel):
    title: Title
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]
    chapters: list[TheoryChapter] = Field(default_factory=list, max_length=8)
    rules: list[TheoryPoint] = Field(default_factory=list, max_length=12)
    examples: list[TheoryExample] = Field(default_factory=list, max_length=12)
    exceptions: list[TheoryPoint] = Field(default_factory=list, max_length=12)
    tables: list[TheoryTable] = Field(default_factory=list, max_length=3)


class Task(APIModel):
    type: TaskType
    prompt: Prompt
    options: list[Title] = Field(max_length=8)
    answer: Answer
    explanation: str = Field(max_length=6000)
    example: str = Field(default="", max_length=10_000)
    hint: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def check_options(self):
        if self.type == "choice":
            distinct = {option.casefold() for option in self.options}
            if len(distinct) < 2 or len(distinct) != len(self.options):
                raise ValueError("Для теста нужны как минимум два разных варианта ответа")
            if self.answer.casefold() not in distinct:
                raise ValueError("Выберите правильный ответ из вариантов задания")
        elif self.type == "boolean":
            if self.options not in ([], ["Верно", "Неверно"]):
                raise ValueError("Для задания «Верно / неверно» допустимы только эти два варианта")
            if self.answer.casefold() not in {"верно", "неверно"}:
                raise ValueError("Выберите «Верно» или «Неверно» как правильный ответ")
        elif self.options:
            raise ValueError("Варианты ответа допустимы только для закрытых заданий")
        return self


class Variant(APIModel):
    title: Title
    tasks: list[Task] = Field(min_length=1, max_length=ASSESSMENT_TASK_LIMIT)


class Work(APIModel):
    title: Title
    variants: list[Variant] = Field(min_length=1, max_length=4)


class Material(APIModel):
    title: Title
    theory: list[TheoryBlock] = Field(max_length=60)
    practice: list[Task] = Field(max_length=PRACTICE_TASK_LIMIT)
    works: list[Work] = Field(max_length=5)


class Project(APIModel):
    id: Identifier
    program_id: Identifier
    settings: Settings
    topics: list[Topic]
    material: Material
    mode: Mode
    revision: int = Field(ge=1)
    created_at: str
    updated_at: str
    batch_id: Identifier | None = None


class RelatedProject(APIModel):
    id: Identifier
    kind: Kind
    title: Title


class Version(APIModel):
    revision: int = Field(ge=1)
    updated_at: str
    material: Material


class GenerateRequest(APIModel):
    program_id: Identifier
    settings: Settings


class BatchGenerateRequest(APIModel):
    program_id: Identifier
    materials: list[Settings] = Field(min_length=2, max_length=4)

    @model_validator(mode="after")
    def check_kinds(self):
        if len({settings.kind for settings in self.materials}) != len(self.materials):
            raise ValueError("Виды материалов не должны повторяться")
        return self

    def selections(self) -> list[Settings]:
        return [settings.for_kind(settings.kind) for settings in self.materials]


class LegacyBatchGenerateRequest(GenerateRequest):
    kinds: list[Kind] = Field(min_length=2, max_length=4)

    @model_validator(mode="after")
    def check_kinds(self):
        if len(set(self.kinds)) != len(self.kinds):
            raise ValueError("Виды материалов не должны повторяться")
        if self.kinds[0] != self.settings.kind:
            raise ValueError("Первый выбранный вид материала должен совпадать с настройками")
        self.settings.check_tasks()
        return self

    def selections(self) -> list[Settings]:
        return [self.settings.for_kind(kind) for kind in self.kinds]


class GeneratedMaterial(APIModel):
    material: Material
    mode: Literal["demo", "gigachat"]


class GeneratedBatchItem(APIModel):
    kind: Kind
    material: Material


class GeneratedBatch(APIModel):
    mode: Literal["demo", "gigachat"]
    materials: list[GeneratedBatchItem] = Field(min_length=2, max_length=4)


class UpdateRequest(APIModel):
    material: Material
    revision: int = Field(ge=1)


class RevisionRequest(APIModel):
    instruction: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
    revision: int = Field(ge=1)


class RestoreRequest(APIModel):
    source_revision: int = Field(ge=1)
    revision: int = Field(ge=1)


class DailyUsage(APIModel):
    used: int
    limit: int
    remaining: int


class Statistics(APIModel):
    programs: int
    materials: int
    versions: int
    exports: int
