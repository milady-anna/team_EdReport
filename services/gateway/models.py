import ast
import json
import re
from itertools import groupby
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ModelWrapValidatorHandler, StringConstraints, ValidationInfo, field_validator, model_validator


SINGLE_QUOTES = re.compile(
    r"(?<![\w'’])'(?=\S)((?:[^'\r\n]|(?<=\w)'(?=\w))+)(?<=\S)'(?![\w'’])"
    r"|(?<!\w)‘(?=\S)((?:[^’\r\n]|(?<=\w)’(?=\w))+)(?<=\S)’(?!\w)"
)


def double_quotes(text: str) -> str:
    def replace(match: re.Match[str]) -> str:
        quoted = match[1] or match[2]
        if text.rfind("«", 0, match.start()) > text.rfind("»", 0, match.start()):
            return f"„{quoted}“"
        return f"«{quoted}»"

    return SINGLE_QUOTES.sub(replace, text)


TaskType = Literal["choice", "fill", "boolean", "short", "extended"]
Kind = Literal["theory", "practice", "test", "independent"]
Mode = Literal["demo", "gigachat", "yandex", "unconfigured"]
GenerationMode = Literal["demo", "gigachat", "yandex"]
ModelProvider = Literal["gigachat", "yandex"]
ModelId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255, pattern=r"^[A-Za-z0-9._:/@+\-]+$")]
Grade = Annotated[int, Field(ge=5, le=9)]
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
MaterialText = Annotated[str, AfterValidator(double_quotes)]
MaterialTitle = Annotated[Title, AfterValidator(double_quotes)]
Prompt = Annotated[MaterialText, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)]
Answer = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
THEORY_POINT_MAX_LENGTH = 2000
THEORY_POINT_LIMIT = 12
TheoryPoint = Annotated[MaterialText, StringConstraints(strip_whitespace=True, min_length=1, max_length=THEORY_POINT_MAX_LENGTH)]
THEORY_POINT_LABEL = re.compile(r"^\{\s*(title|paragraphs?|text|rules?|examples?|explanation)\s*\}(?:\s*:\s*|$)", re.IGNORECASE)
THEORY_POINT_PAIRS = {("title", "paragraph"), ("title", "paragraphs"), ("text", "explanation")}
LESSON_TEMPLATE_HEADING = re.compile(r"\{#[ \t]*(.*?)[ \t]*#\}")
LESSON_MARKDOWN_HEADING = re.compile(r"#{1,6}[ \t]+(.+)")
LESSON_HEADING_END = re.compile(r"[ \t]+#+$")
LESSON_HEADING_EMPHASIS = re.compile(r"(\*\*|__)(.+)\1")
LESSON_FENCE_START = re.compile(r"```(?:text|plaintext|markdown|md)?", re.IGNORECASE)
LESSON_WRAPPER_FIELD = re.compile(r"""(?:\A|,\s*)(?P<key>"[a-z]+"|'[a-z]+'|[a-z]+)\s*:\s*""")
LESSON_WRAPPER_START = re.compile(r"""\{\s*["']?(?:grade|title|body|paragraphs?|text|example|explanation)["']?\s*:""")
LESSON_WRAPPER_BLOCK = re.compile(
    rf"^[ \t]*(?P<wrapped>{LESSON_WRAPPER_START.pattern}.*?\}})(?=[ \t]*(?:\r?\n|\Z))",
    re.MULTILINE | re.DOTALL,
)
LESSON_QUOTES = {"'": "'’", '"': '"”', "«": "»", "„": "“", "“": "”", "‘": "’"}
LESSON_BODY_FIELDS = {"body", "paragraph", "paragraphs"}
LESSON_BODY_METADATA = {"grade", "title"}
LESSON_RULE_FIELDS = {"text", "example", "explanation"}
THEORY_EXAMPLE_MAX_LENGTH = 1500
EXPLANATION_MAX_LENGTH = 2500
INLINE_RULE_EXAMPLE = re.compile(r"\s+например\s*[:,]\s*«([^«»\r\n]+)»", re.IGNORECASE)
TheoryExampleText = Annotated[MaterialText, StringConstraints(strip_whitespace=True, min_length=1, max_length=THEORY_EXAMPLE_MAX_LENGTH)]
TableHeader = Annotated[MaterialText, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
TableCell = Annotated[MaterialText, StringConstraints(max_length=400)]
PRACTICE_TASK_LIMIT = 15
ASSESSMENT_TASK_LIMIT = 50
TOPIC_LIMIT = 60
SUBTOPIC_LIMIT = 12
THEORY_SECTION_LIMIT = TOPIC_LIMIT * SUBTOPIC_LIMIT
SOURCE_LIMIT = 12
SubtopicIds = Annotated[list[Identifier], Field(max_length=SUBTOPIC_LIMIT)]


def strip_theory_label(point: str) -> tuple[str, str]:
    point = point.strip()
    label = ""
    while match := THEORY_POINT_LABEL.match(point):
        label = label or match[1].casefold()
        point = point[match.end():].lstrip()
    return label, point


def lesson_heading(line: str) -> str | None:
    stripped = line.strip()
    if marker := LESSON_TEMPLATE_HEADING.fullmatch(stripped):
        return marker[1]
    if marker := LESSON_MARKDOWN_HEADING.fullmatch(stripped):
        return LESSON_HEADING_END.sub("", marker[1]).strip()
    return None


def lesson_heading_text(text: str) -> str:
    text = text.strip()
    while text:
        heading = lesson_heading(text)
        if heading is not None:
            text = heading.strip()
        elif emphasis := LESSON_HEADING_EMPHASIS.fullmatch(text):
            text = emphasis[2].strip()
        else:
            break
    return text


def lesson_heading_key(text: str) -> str:
    return " ".join(text.casefold().replace("ё", "е").split()).rstrip(".: ")


def lesson_wrapper_text(value: str) -> str | None:
    value = value.strip()
    if not value:
        return None
    if value[0] == "[":
        # Older responses also contain a single item in a list missing its closing bracket.
        for parse in (json.loads, ast.literal_eval):
            try:
                paragraphs = parse(value)
            except (SyntaxError, ValueError):
                continue
            if isinstance(paragraphs, list) and all(isinstance(item, str) for item in paragraphs):
                return "\n\n".join(item.strip() for item in paragraphs if item.strip())
        value = value[1:].removesuffix("]").strip()
    if len(value) < 2 or value[-1] not in LESSON_QUOTES.get(value[0], ""):
        return None
    if value[0] in ('"', "'") and value[0] == value[-1]:
        for parse in (json.loads, ast.literal_eval):
            try:
                parsed = parse(value)
            except (SyntaxError, ValueError):
                continue
            if isinstance(parsed, str):
                return parsed.strip()
    return value[1:-1].strip()


def lesson_wrapper_fields(value: str) -> dict[str, str]:
    value = value.strip()
    if len(value) > 20_000 or not LESSON_WRAPPER_START.match(value) or not value.endswith("}"):
        return {}
    interior = value[1:-1].strip()
    fields = list(LESSON_WRAPPER_FIELD.finditer(interior))
    result: dict[str, str] = {}
    for index, field in enumerate(fields):
        key = field["key"].strip("\"'")
        if key in result:
            return {}
        end = fields[index + 1].start() if index + 1 < len(fields) else len(interior)
        raw = interior[field.end():end].strip()
        if key == "grade" and re.fullmatch(r"[5-9]", raw):
            result[key] = raw
            continue
        if (text := lesson_wrapper_text(raw)) is None:
            return {}
        result[key] = text
    return result


def unwrap_lesson_body(body: str, title: str, *, introduction: bool) -> str:
    if len(body) > 20_000:
        return body
    title_key = lesson_heading_key(title)

    def replace(match: re.Match[str]) -> str:
        fields = lesson_wrapper_fields(match["wrapped"])
        metadata = fields.keys() & LESSON_BODY_METADATA
        contents = fields.keys() & LESSON_BODY_FIELDS
        if not metadata or len(contents) != 1 or len(fields) != len(metadata) + 1:
            return match[0]
        contents_text = fields[contents.pop()]
        if not contents_text:
            return match[0]
        heading = fields.get("title", "")
        heading_key = lesson_heading_key(heading)
        if not heading or heading_key == title_key or (introduction and heading_key in {"введение", "вступление"}):
            return contents_text
        return f"{heading}\n\n{contents_text}"

    return LESSON_WRAPPER_BLOCK.sub(replace, body)


def clean_lesson_body(body: str, title: str, *, introduction: bool = False) -> str:
    lines = body.splitlines()
    while len(lines) > 2 and LESSON_FENCE_START.fullmatch(lines[0].strip()) and lines[-1].strip() == "```":
        lines = lines[1:-1]
    cleaned = []
    opening = True
    title_key = lesson_heading_key(title)
    leading_heading = ""
    for line in lines:
        if not line.strip():
            if not opening:
                cleaned.append(line)
            continue
        heading = lesson_heading(line)
        if heading is not None:
            heading = lesson_heading_text(heading)
            if not heading:
                continue
        key = lesson_heading_key(heading if heading is not None else lesson_heading_text(line))
        if opening and (
            key == title_key or (introduction and heading is not None and key in {"введение", "вступление"})
        ):
            leading_heading = heading or lesson_heading_text(line)
            continue
        opening = False
        cleaned.append(line if heading is None else heading)
    return "\n".join(cleaned).strip() or leading_heading or body


class APIModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModelInfo(APIModel):
    id: ModelId
    label: Title
    provider: ModelProvider


class ModelCatalog(APIModel):
    models: list[ModelInfo]
    default_model_id: ModelId | None = None
    provider_issues: dict[ModelProvider, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_model_ids(self):
        ids = {model.id for model in self.models}
        if len(ids) != len(self.models):
            raise ValueError("Модели в каталоге не должны повторяться")
        if self.default_model_id is not None and self.default_model_id not in ids:
            raise ValueError("Модель по умолчанию должна быть в каталоге")
        return self


class SourceRef(APIModel):
    title: Title
    url: Annotated[
        str, StringConstraints(
            strip_whitespace=True,
            pattern=r"^https://(?:old-rozental\.ru|rusneb\.ru|search\.rsl\.ru|www\.berlinschool\.edusite\.ru|edu\.tatar\.ru|gramota\.ru|(?:(?:media|events|s3)\.)?prosv\.ru)/[^\s]+$",
            max_length=2048,
        )
    ]
    kind: Literal["reference", "textbook"] = "reference"
    basis: Literal["contents", "excerpt", "checked"] = "excerpt"


class TextbookSubtopic(APIModel):
    key: Identifier
    locator: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    source: SourceRef

    @model_validator(mode="after")
    def textbook_source(self):
        if self.source.kind != "textbook":
            raise ValueError("У параграфа должен быть источник из учебника")
        return self


class Subtopic(APIModel):
    id: Identifier
    title: Title
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    textbook: TextbookSubtopic | None = None


class SubtopicDiscovery(APIModel):
    subtopics: list[Subtopic] = Field(min_length=1, max_length=9)
    sources: list[SourceRef] = Field(default_factory=list, max_length=SOURCE_LIMIT)
    origin: Literal["textbook", "gigachat", "yandex"] = "gigachat"

    @model_validator(mode="after")
    def validate_subtopics(self):
        if len({subtopic.id for subtopic in self.subtopics}) != len(self.subtopics):
            raise ValueError("Идентификаторы подтем должны быть уникальными")
        if self.origin == "textbook" and any(subtopic.textbook is None for subtopic in self.subtopics):
            raise ValueError("Для каждой подтемы из учебника нужен параграф")
        if self.origin != "textbook" and (len(self.subtopics) < 2 or any(subtopic.textbook for subtopic in self.subtopics)):
            raise ValueError("Генератор должен вернуть не менее двух предложенных подтем")
        return self


class Topic(APIModel):
    id: Identifier
    title: Title
    grade: Grade
    context: str = Field(max_length=20_000)
    page: int | None = Field(default=None, ge=1)
    subtopics: list[Subtopic] = Field(default_factory=list, max_length=SUBTOPIC_LIMIT)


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
    topic_ids: list[Identifier] = Field(min_length=1, max_length=TOPIC_LIMIT)
    subtopic_ids: dict[Identifier, SubtopicIds] = Field(default_factory=dict, max_length=TOPIC_LIMIT)
    kind: Kind
    difficulty: Literal["easy", "medium", "hard", "mixed"]
    assignment_count: int = Field(ge=1, le=5)
    variant_count: int = Field(ge=1, le=4)
    task_count: int = Field(ge=1, le=ASSESSMENT_TASK_LIMIT)
    task_types: list[TaskType] = Field(max_length=5)
    notes: str = Field(max_length=5000)
    model_id: ModelId | None = None

    @model_validator(mode="after")
    def check_selections(self):
        if self.kind != "theory":
            self.check_tasks()
        if len(set(self.topic_ids)) != len(self.topic_ids):
            raise ValueError("Темы не должны повторяться")
        if not self.subtopic_ids.keys() <= set(self.topic_ids):
            raise ValueError("Подтемы должны относиться к выбранным темам")
        if any(len(set(ids)) != len(ids) for ids in self.subtopic_ids.values()):
            raise ValueError("Подтемы не должны повторяться")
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
    explanation: MaterialText = Field(max_length=EXPLANATION_MAX_LENGTH)


class TheoryRule(APIModel):
    text: TheoryPoint
    example: Annotated[MaterialText, StringConstraints(strip_whitespace=True, max_length=THEORY_EXAMPLE_MAX_LENGTH)] = ""
    explanation: Annotated[MaterialText, StringConstraints(strip_whitespace=True, max_length=EXPLANATION_MAX_LENGTH)] = ""

    @model_validator(mode="before")
    @classmethod
    def unpack_wrapped_fields(cls, value: Any) -> Any:
        if not isinstance(value, dict) or not isinstance(value.get("text"), str):
            return value
        fields = lesson_wrapper_fields(value["text"])
        if len(fields) < 2 or not fields.get("text") or not fields.keys() <= LESSON_RULE_FIELDS:
            return value
        return {**value, **{key: text for key, text in fields.items() if key == "text" or not value.get(key)}}

    @field_validator("text", "example", "explanation", mode="before")
    @classmethod
    def clean_labels(cls, value: Any) -> Any:
        return strip_theory_label(value)[1] if isinstance(value, str) else value


class TheoryTable(APIModel):
    title: MaterialTitle
    headers: list[TableHeader] = Field(min_length=2, max_length=4)
    rows: list[list[TableCell]] = Field(max_length=10)

    @model_validator(mode="after")
    def check_column_count(self):
        if any(len(row) != len(self.headers) for row in self.rows):
            raise ValueError("Число ячеек в каждой строке должно совпадать с числом столбцов")
        return self


class TheoryChapter(APIModel):
    title: Annotated[MaterialText, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    body: Annotated[MaterialText, StringConstraints(strip_whitespace=True, min_length=1, max_length=6000)]

    @field_validator("body", mode="before")
    @classmethod
    def unpack_wrapped_body(cls, value: Any, info: ValidationInfo) -> Any:
        return unwrap_lesson_body(value, info.data.get("title", ""), introduction=False) if isinstance(value, str) else value

    @model_validator(mode="after")
    def clean_structure(self):
        self.title = lesson_heading_text(self.title) or self.title
        self.body = clean_lesson_body(self.body, self.title)
        return self


def clean_theory_points(points: list[str]) -> list[str]:
    # Some generated lists split one item into a labeled heading and explanation.
    cleaned: list[str] = []
    previous_label = ""
    for point in points:
        label, point = strip_theory_label(point)
        if not point:
            previous_label = ""
            continue
        if (previous_label, label) in THEORY_POINT_PAIRS:
            heading = cleaned[-1]
            separator = " " if heading.endswith((".", "!", "?", "…", ":")) else " — "
            joined = f"{heading}{separator}{point}"
            if len(joined) <= THEORY_POINT_MAX_LENGTH:
                cleaned[-1] = joined
                previous_label = ""
                continue
        cleaned.append(point)
        previous_label = label
    return cleaned


def example_words(value: str) -> tuple[str, ...]:
    return tuple(re.findall(r"\w+", value.casefold()))


def recover_rule_example(rule: TheoryRule, examples: list[TheoryExample]) -> TheoryRule:
    inline = INLINE_RULE_EXAMPLE.search(rule.text)
    text, example, explanation = rule.text, "", ""
    if inline:
        example = inline[1].strip()
        explanation = rule.text[inline.end():].lstrip(" \t\r\n–—-:;,.")
        if not example or len(example) > THEORY_EXAMPLE_MAX_LENGTH:
            return rule
        text = rule.text[:inline.start()].rstrip(" \t\r\n,;:–—")
        if not text:
            return rule
        if not text.endswith((".", "!", "?", "…")):
            text += "."

    exact_example = example_words(example)
    rule_phrase = f" {' '.join(example_words(rule.text))} "
    matches = []
    for index, candidate in enumerate(examples):
        phrase = example_words(candidate.text)
        # Older records provide no example IDs. Moving an example requires the same wording.
        if (exact_example and phrase == exact_example) or (
            not exact_example and len(phrase) > 1 and f" {' '.join(phrase)} " in rule_phrase
        ):
            matches.append(index)

    if len(matches) == 1:
        index = matches[0]
        candidate = examples[index]
        comments = dict.fromkeys(part for part in (explanation, candidate.explanation.strip()) if part)
        combined = "\n\n".join(comments)
        if len(combined) <= EXPLANATION_MAX_LENGTH:
            examples.pop(index)
            example, explanation = candidate.text, combined
    return TheoryRule(text=text, example=example, explanation=explanation)


class TheoryBlock(APIModel):
    title: MaterialTitle
    body: Annotated[MaterialText, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]
    chapters: list[TheoryChapter] = Field(default_factory=list, max_length=8)
    rules: list[TheoryRule] = Field(default_factory=list, max_length=THEORY_POINT_LIMIT)
    examples: list[TheoryExample] = Field(default_factory=list, max_length=12)
    exceptions: list[TheoryPoint] = Field(default_factory=list, max_length=THEORY_POINT_LIMIT)
    tables: list[TheoryTable] = Field(default_factory=list, max_length=3)

    @field_validator("body", mode="before")
    @classmethod
    def unpack_wrapped_body(cls, value: Any, info: ValidationInfo) -> Any:
        return unwrap_lesson_body(value, info.data.get("title", ""), introduction=True) if isinstance(value, str) else value

    @field_validator("exceptions")
    @classmethod
    def clean_exception_labels(cls, points: list[str]) -> list[str]:
        return clean_theory_points(points)

    @model_validator(mode="after")
    def clean_structure(self):
        self.title = lesson_heading_text(self.title) or self.title
        self.body = clean_lesson_body(self.body, self.title, introduction=True)
        return self

    @model_validator(mode="wrap")
    @classmethod
    def normalize_legacy_rules(cls, value: Any, handler: ModelWrapValidatorHandler["TheoryBlock"]) -> "TheoryBlock":
        rules = value.get("rules") if isinstance(value, dict) else None
        if not isinstance(rules, (list, tuple)) or not any(isinstance(rule, str) for rule in rules):
            return handler(value)
        if len(rules) > THEORY_POINT_LIMIT or any(
            not 1 <= len(rule.strip()) <= THEORY_POINT_MAX_LENGTH for rule in rules if isinstance(rule, str)
        ):
            return handler(value)

        normalized = []
        legacy_positions = []
        for legacy, group in groupby(rules, key=lambda rule: isinstance(rule, str)):
            if legacy:
                for text in clean_theory_points(list(group)):
                    legacy_positions.append(len(normalized))
                    normalized.append({"text": text})
            else:
                normalized.extend(group)
        block = handler({**value, "rules": normalized})
        for position in legacy_positions:
            rule = block.rules[position]
            if not rule.example and not rule.explanation:
                block.rules[position] = recover_rule_example(rule, block.examples)
        return block


class Task(APIModel):
    type: TaskType
    prompt: Prompt
    options: list[Title] = Field(max_length=8)
    answer: Answer
    explanation: MaterialText = Field(max_length=6000)
    example: MaterialText = Field(default="", max_length=10_000)
    hint: MaterialText = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def check_options(self):
        if self.type == "choice":
            formatted = [double_quotes(option) for option in self.options]
            # A choice about punctuation can depend on the exact quote marks.
            if len({option.casefold() for option in formatted}) == len(self.options):
                self.options = formatted
                self.answer = double_quotes(self.answer)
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
        else:
            self.answer = double_quotes(self.answer)
        return self


class Variant(APIModel):
    title: MaterialTitle
    tasks: list[Task] = Field(min_length=1, max_length=ASSESSMENT_TASK_LIMIT)


class Work(APIModel):
    title: MaterialTitle
    variants: list[Variant] = Field(min_length=1, max_length=4)


class QualityReview(APIModel):
    checked_sections: int = Field(default=0, ge=0)
    checked_tasks: int = Field(default=0, ge=0)
    corrected: int = Field(default=0, ge=0)
    issues: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]] = Field(
        default_factory=list, max_length=60
    )
    partial: bool = False


class Material(APIModel):
    title: MaterialTitle
    theory: list[TheoryBlock] = Field(max_length=THEORY_SECTION_LIMIT)
    practice: list[Task] = Field(max_length=PRACTICE_TASK_LIMIT)
    works: list[Work] = Field(max_length=5)
    sources: list[SourceRef] = Field(default_factory=list, max_length=SOURCE_LIMIT)
    quality_review: QualityReview | None = None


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
    model: ModelInfo | None = None


class RelatedProject(APIModel):
    id: Identifier
    kind: Kind
    title: Title


class Version(APIModel):
    revision: int = Field(ge=1)
    updated_at: str
    material: Material
    mode: Mode | None = None
    model: ModelInfo | None = None


class MaterialFeedbackRequest(APIModel):
    revision: int = Field(ge=1, strict=True)
    rating: int = Field(ge=1, le=5, strict=True)
    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""


class MaterialFeedback(MaterialFeedbackRequest):
    updated_at: str


class TheoryApproval(APIModel):
    revision: int = Field(ge=1)
    sections: int = Field(ge=1)


class ApproveTheoryRequest(APIModel):
    revision: int = Field(ge=1)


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
    mode: GenerationMode
    model: ModelInfo | None = None


class GeneratedBatchItem(APIModel):
    kind: Kind
    material: Material
    mode: GenerationMode | None = None
    model: ModelInfo | None = None


class GeneratedBatch(APIModel):
    mode: GenerationMode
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
