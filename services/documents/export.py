import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from functools import lru_cache
from io import BytesIO
from os import getenv
from pathlib import Path
from typing import Annotated, Literal
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from pydantic import BaseModel, Field, StringConstraints, model_validator
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import CondPageBreak, KeepTogether, LongTable, PageBreak, Paragraph, SimpleDocTemplate, TableStyle

from typography import keep_words_together

Kind = Literal["theory", "practice", "test", "independent"]
Audience = Literal["students", "answers"]
Format = Literal["docx", "pdf", "pptx"]
TaskType = Literal["choice", "fill", "boolean", "short", "extended"]
Prompt = Annotated[str, StringConstraints(max_length=10_000)]
Title = Annotated[str, StringConstraints(max_length=400)]
KIND_LABELS = {
    "theory": "Теория", "practice": "Практика", "test": "Контрольная работа",
    "independent": "Самостоятельная работа",
}
MEDIA_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
CHOICE_LABELS = "АБВГДЕЖЗИКЛМНОПРСТУФХЦЧШЩ"
FONT_NAME = "Times New Roman"
RULE_BORDER_COLOR = "BC4850"
RULE_STYLE = "Правило"
RULE_EXAMPLE_STYLE = "Пример к правилу"
THEORY_SECTION_LIMIT = 60 * 12
XML_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


class Settings(BaseModel):
    grade: int = Field(ge=5, le=9)
    topic_ids: list[str] = Field(max_length=100)
    kind: Kind


class Topic(BaseModel):
    id: str
    title: Title


class TheoryExample(BaseModel):
    text: Prompt
    explanation: Prompt = ""


class TheoryRule(BaseModel):
    text: Prompt
    example: Prompt = ""
    explanation: Prompt = ""

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_text(cls, value):
        return {"text": value} if isinstance(value, str) else value


class TheoryTable(BaseModel):
    title: Title
    headers: list[Annotated[str, StringConstraints(max_length=120)]] = Field(min_length=2, max_length=4)
    rows: list[list[Annotated[str, StringConstraints(max_length=400)]]] = Field(max_length=50)

    def values(self) -> list[list[str]]:
        width = len(self.headers)
        return [self.headers, *[(row + [""] * width)[:width] for row in self.rows]]


class TheoryChapter(BaseModel):
    title: str = Field(max_length=160)
    body: str = Field(max_length=6_000)


class TheorySection(BaseModel):
    title: Title
    body: str = Field(default="", max_length=35_000)
    chapters: list[TheoryChapter] = Field(default_factory=list, max_length=8)
    rules: list[TheoryRule] = Field(default_factory=list, max_length=20)
    examples: list[TheoryExample] = Field(default_factory=list, max_length=20)
    exceptions: list[Prompt] = Field(default_factory=list, max_length=20)
    tables: list[TheoryTable] = Field(default_factory=list, max_length=5)


class Task(BaseModel):
    type: TaskType
    prompt: Prompt
    example: Prompt = ""
    hint: Prompt = ""
    options: list[Annotated[str, StringConstraints(max_length=2_000)]] = Field(default_factory=list, max_length=24)
    answer: Prompt
    explanation: Prompt = ""


class Variant(BaseModel):
    title: Title
    tasks: list[Task] = Field(max_length=50)


class Work(BaseModel):
    title: Title
    variants: list[Variant] = Field(max_length=10)


class Material(BaseModel):
    title: Title
    theory: list[TheorySection] = Field(max_length=THEORY_SECTION_LIMIT)
    practice: list[Task] = Field(max_length=30)
    works: list[Work] = Field(max_length=10)


class ExportRequest(BaseModel):
    settings: Settings
    topics: list[Topic] = Field(max_length=100)
    material: Material


@dataclass(frozen=True)
class Block:
    style: str
    text: str = ""
    keep_next: bool | None = None


@dataclass(frozen=True)
class PracticeSupport:
    title: str
    rule: str
    example: str
    explanation: str


@dataclass(frozen=True)
class Style:
    size: int
    before: int = 0
    after: int = 6
    bold: bool = False
    keep_next: bool = False
    indent: int = 0
    gray: bool = False


STYLES = {
    "Title": Style(19, after=6, bold=True, keep_next=True),
    "Subtitle": Style(11, after=12, keep_next=True, gray=True),
    "Heading 1": Style(15, before=12, bold=True, keep_next=True),
    "Heading 2": Style(13, before=4, after=8, bold=True, keep_next=True),
    "Normal": Style(12),
    RULE_STYLE: Style(12, before=12, after=10, bold=True, indent=8),
    RULE_EXAMPLE_STYLE: Style(12, after=5, indent=16),
    "Номер задания": Style(13, before=12, after=4, bold=True, keep_next=True),
    "Условие задания": Style(12, after=5),
    "Метка задания": Style(12, before=3, after=3, bold=True, keep_next=True),
    "Пример задания": Style(12, after=5, indent=16),
    "List Bullet": Style(12, indent=16),
    "Ячейка таблицы": Style(11, after=0),
    "Шапка таблицы": Style(11, after=0, bold=True),
    "Вариант ответа": Style(12, after=2, indent=16),
    "Поле ответа": Style(12, after=5, indent=16, gray=True),
    "Пояснение": Style(11, after=8, indent=16, gray=True),
}


def clean_text(value: str) -> str:
    return XML_CONTROL_CHARACTERS.sub("", value).replace("\r\n", "\n").replace("\r", "\n")


def theory_paragraphs(text: str) -> Iterator[Block]:
    for paragraph in re.split(r"\n(?:[ \t]*\n)+", clean_text(text)):
        if paragraph.strip():
            yield Block("Normal", paragraph)


def theory_rule_content(rule: TheoryRule) -> Iterator[Block]:
    example = rule.example.strip()
    yield Block(RULE_STYLE, rule.text, keep_next=bool(example))
    if example:
        explanation = rule.explanation.strip()
        yield Block(RULE_EXAMPLE_STYLE, f"Пример. {example}", keep_next=bool(explanation))
        if explanation:
            yield Block("Пояснение", explanation)


def theory_content(section: TheorySection) -> Iterator[Block | TheoryTable]:
    yield from theory_paragraphs(section.body)
    for chapter in section.chapters:
        if chapter.title.strip():
            yield Block("Heading 2", chapter.title)
        yield from theory_paragraphs(chapter.body)
    rules = [rule for rule in section.rules if rule.text.strip()]
    if rules:
        yield Block("Heading 2", "Правила")
        for rule in rules:
            yield from theory_rule_content(rule)
    if section.examples:
        yield Block("Heading 2", "Разбор примеров")
        for example in section.examples:
            yield Block("Условие задания", example.text, keep_next=bool(example.explanation.strip()))
            if example.explanation.strip():
                yield Block("Пояснение", example.explanation)
    if section.exceptions:
        yield Block("Heading 2", "Исключения и частые ошибки")
        yield from (Block("List Bullet", exception) for exception in section.exceptions)
    for table in section.tables:
        if table.title.strip():
            yield Block("Heading 2", table.title)
        yield table


def short_text(value: str, limit: int = 320) -> str:
    plain = " ".join(value.split())
    if len(plain) <= limit:
        return plain
    return plain[:limit].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def practice_support_items(sections: list[TheorySection]) -> Iterator[PracticeSupport]:
    for section in sections:
        rule = next((item for item in section.rules if item.text.strip()), None)
        example = next((item for item in section.examples if item.text.strip()), None)
        if rule is not None and rule.example.strip():
            yield PracticeSupport(section.title, rule.text, rule.example, rule.explanation)
        elif rule is not None or example is not None:
            yield PracticeSupport(
                section.title, rule.text if rule else "", example.text if example else "",
                example.explanation if example else "",
            )


def practice_support(sections: list[TheorySection]) -> Iterator[Block]:
    for index, support in enumerate(practice_support_items(sections)):
        if index == 0:
            yield Block("Heading 1", "Опора перед упражнениями")
        yield Block("Heading 2", support.title)
        if support.rule:
            yield from theory_rule_content(TheoryRule(
                text=support.rule, example=support.example, explanation=support.explanation,
            ))
        else:
            yield Block("Метка задания", "Пример")
            yield Block("Пример задания", support.example)
            if support.explanation.strip():
                yield Block("Пояснение", support.explanation)


def format_task(blocks: list[Block]) -> Iterator[Block]:
    # Short tasks stay intact. Long passages and answer lists may flow across pages.
    estimated_lines = sum(
        max(1, (len(line) + 71) // 72)
        for block in blocks
        for line in block.text.split("\n")
    )
    if estimated_lines <= 11:
        yield from (replace(block, keep_next=True) for block in blocks[:-1])
        yield blocks[-1]
    else:
        yield from blocks


def tasks_content(tasks: list[Task], audience: Audience) -> Iterator[Block]:
    for number, task in enumerate(tasks, start=1):
        blocks = [Block("Номер задания", f"Задание {number}")]
        if audience == "answers":
            blocks.append(Block("Условие задания", task.answer))
            if explanation := task.explanation.strip():
                blocks.extend((Block("Метка задания", "Пояснение"), Block("Пояснение", explanation)))
            yield from format_task(blocks)
            continue

        blocks.append(Block("Условие задания", task.prompt))
        if example := task.example.strip():
            blocks.extend((Block("Метка задания", "Пример"), Block("Пример задания", example)))
        options = task.options if task.type == "choice" else []
        if task.type == "boolean":
            options = ["Верно", "Неверно"]
        if options:
            blocks.append(Block("Метка задания", "Варианты ответа"))
            blocks.extend(Block("Вариант ответа", f"{label}) {option}") for label, option in zip(CHOICE_LABELS, options))
        if task.type in {"short", "fill", "extended"}:
            blocks.append(Block("Поле ответа", "Ответ _____________________"))
            if task.type == "extended":
                blocks.extend([Block("Поле ответа", "______________________________________")] * 2)
        yield from format_task(blocks)


def normalized_heading(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold().replace("ё", "е")))


def includes_heading(headings: list[str], text: str) -> bool:
    phrase = normalized_heading(text)
    return bool(phrase) and any(f" {phrase} " in f" {heading} " for heading in headings)


def metadata(request: ExportRequest, *headings: str) -> str:
    settings = request.settings
    normalized = [normalized_heading(heading) for heading in headings]
    kind_label = KIND_LABELS[settings.kind]
    subtitle = f"Русский язык, {settings.grade} класс"
    if not includes_heading(normalized, kind_label):
        subtitle = f"{kind_label}. {subtitle}"

    topics = []
    for topic in request.topics:
        if topic.id in settings.topic_ids and not includes_heading(normalized, topic.title):
            topics.append(topic.title)
            normalized.append(normalized_heading(topic.title))
    if topics:
        subtitle += "\n" + ", ".join(topics)
    return subtitle


def material_content(request: ExportRequest, audience: Audience) -> Iterator[Block | TheoryTable]:
    settings, material = request.settings, request.material
    kind_label = KIND_LABELS[settings.kind]
    title = material.title.strip() or kind_label
    heading = title
    if audience == "answers":
        heading = f"Ответы. {heading}"

    if settings.kind == "theory":
        yield Block("Title", heading)
        yield Block("Subtitle", metadata(request, title, *(section.title for section in material.theory)))
        for section in material.theory:
            if len(material.theory) > 1 or not includes_heading([normalized_heading(title)], section.title):
                yield Block("Heading 1", section.title)
            yield from theory_content(section)
    elif settings.kind == "practice":
        yield Block("Title", heading)
        yield Block("Subtitle", metadata(request, title))
        if audience == "students":
            yield from practice_support(material.theory)
        yield from tasks_content(material.practice, audience)
    else:
        for work_number, work in enumerate(material.works, start=1):
            work_title = work.title.strip()
            default_titles = {normalized_heading(kind_label), normalized_heading(f"{kind_label} №{work_number}")}
            if normalized_heading(work_title) in default_titles or includes_heading([normalized_heading(title)], work_title):
                work_title = ""
            if not work_title and len(material.works) > 1:
                work_title = f"Работа №{work_number}"
            for variant_number, variant in enumerate(work.variants, start=1):
                if work_number != 1 or variant_number != 1:
                    yield Block("page_break")
                yield Block("Title", heading)
                variant_title = variant.title.strip() or f"Вариант {variant_number}"
                yield Block("Subtitle", metadata(request, title, work_title, variant_title))
                if work_title:
                    yield Block("Heading 1", work_title)
                yield Block("Heading 2", variant_title)
                if audience == "students":
                    yield Block("Поле ответа", "Имя и фамилия ________________________    Дата ___________", keep_next=True)
                yield from tasks_content(variant.tasks, audience)


def docx_bytes(request: ExportRequest, audience: Audience) -> bytes:
    document = Document()
    document.core_properties.title = clean_text(request.material.title)[:255]
    document.core_properties.author = "Генератор раздаточного материала"
    section = document.sections[0]
    section.page_width = Mm(210)
    section.page_height = Mm(297)
    section.top_margin = section.bottom_margin = section.left_margin = section.right_margin = Mm(22)
    section.footer_distance = Mm(12)
    for name, spec in STYLES.items():
        if name not in document.styles:
            document.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        style = document.styles[name]
        style.font.name = FONT_NAME
        style.font.size = Pt(spec.size)
        style.font.bold = spec.bold
        style.font.italic = False
        style.font.color.rgb = RGBColor.from_string("4F4F4F" if spec.gray else "222222")
        fonts = style.element.get_or_add_rPr().rFonts
        for attribute in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            fonts.attrib.pop(qn(f"w:{attribute}"), None)
        for attribute in ("ascii", "hAnsi", "eastAsia", "cs"):
            fonts.set(qn(f"w:{attribute}"), FONT_NAME)
        paragraph = style.paragraph_format
        paragraph.line_spacing = 1.15
        paragraph.space_after = Pt(spec.after)
        paragraph.space_before = Pt(spec.before)
        paragraph.left_indent = Pt(spec.indent)
        paragraph.keep_with_next = spec.keep_next
        paragraph.widow_control = True
    for border in document.styles["Title"].element.xpath("./w:pPr/w:pBdr/w:bottom"):
        border.set(qn("w:val"), "nil")
    document.styles[RULE_STYLE].paragraph_format.right_indent = Pt(STYLES[RULE_STYLE].indent)

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)

    start_on_new_page = False
    for block in material_content(request, audience):
        if isinstance(block, TheoryTable):
            values = block.values()
            table = document.add_table(rows=len(values), cols=len(block.headers))
            table.style = "Table Grid"
            table.autofit = False
            width = (section.page_width - section.left_margin - section.right_margin) // len(block.headers)
            for column in table.columns:
                column.width = width
            table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
            for number, (row, entries) in enumerate(zip(table.rows, values)):
                for cell, value in zip(row.cells, entries):
                    cell.width = width
                    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
                    paragraph = cell.paragraphs[0]
                    paragraph.style = "Шапка таблицы" if number == 0 else "Ячейка таблицы"
                    paragraph.add_run(keep_words_together(clean_text(value)))
                    if number == 0:
                        shading = OxmlElement("w:shd")
                        shading.set(qn("w:fill"), "ECF1F4")
                        cell._tc.get_or_add_tcPr().append(shading)
            continue
        if block.style == "page_break":
            start_on_new_page = True
            continue
        paragraph = document.add_paragraph(keep_words_together(clean_text(block.text)), style=block.style)
        if block.style == RULE_STYLE:
            borders = OxmlElement("w:pBdr")
            for edge in ("top", "left", "bottom", "right", "between"):
                border = OxmlElement(f"w:{edge}")
                for attribute, value in (("val", "single"), ("sz", "10"), ("space", "5"), ("color", RULE_BORDER_COLOR)):
                    border.set(qn(f"w:{attribute}"), value)
                borders.append(border)
            properties = paragraph._p.get_or_add_pPr()
            properties.insert_element_before(borders, "w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc", "w:rPr")
        if block.keep_next is not None:
            paragraph.paragraph_format.keep_with_next = block.keep_next
        if start_on_new_page:
            paragraph.paragraph_format.page_break_before = True
            start_on_new_page = False
    output = BytesIO()
    document.save(output)
    return output.getvalue()


@lru_cache(maxsize=1)
def pdf_fonts() -> tuple[str, str]:
    candidates = (
        (getenv("PDF_REGULAR_FONT", ""), getenv("PDF_BOLD_FONT", "")),
        ("/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf", "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"),
        ("/usr/share/fonts/truetype/liberation2/LiberationSerif-Regular.ttf", "/usr/share/fonts/truetype/liberation2/LiberationSerif-Bold.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"),
        ("/System/Library/Fonts/Supplemental/Times New Roman.ttf", "/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf"),
        ("C:/Windows/Fonts/times.ttf", "C:/Windows/Fonts/timesbd.ttf"),
    )
    for regular, bold in candidates:
        if regular and bold and Path(regular).is_file() and Path(bold).is_file():
            pdfmetrics.registerFont(TTFont("WorksheetRegular", regular))
            pdfmetrics.registerFont(TTFont("WorksheetBold", bold))
            return "WorksheetRegular", "WorksheetBold"
    raise RuntimeError("No Cyrillic TrueType font found. Install Liberation Serif or set PDF_REGULAR_FONT and PDF_BOLD_FONT.")


def pdf_text(value: str, style: ParagraphStyle, width: float) -> str:
    original = clean_text(value)
    text = keep_words_together(original)
    available = width - style.leftIndent - style.rightIndent

    def fit_group(match: re.Match[str]) -> str:
        group = match[0]
        if "\u00a0" in group and pdfmetrics.stringWidth(group, style.fontName, style.fontSize) > available:
            return original[match.start():match.end()]
        return group

    # Restore natural wrapping where a linked group cannot fit even on an empty line.
    if "\u00a0" in text:
        text = re.sub(r"(?:\S|[\u00a0\u202f])+", fit_group, text)
    return escape(text).replace("\n", "<br/>")


class KeepShortGroups(KeepTogether):
    def split(self, width, height):
        self.wrap(width, height)
        # A long passage or table can start below its heading and flow onto the next page.
        if self._H > 270:
            return [CondPageBreak(min(235, self._H0 + 42)), *self._content]
        return super().split(width, height)


def pdf_bytes(request: ExportRequest, audience: Audience) -> bytes:
    regular, bold = pdf_fonts()
    output = BytesIO()
    sheet = SimpleDocTemplate(
        output, pagesize=A4, rightMargin=22 * mm, leftMargin=22 * mm,
        topMargin=22 * mm, bottomMargin=22 * mm, title=clean_text(request.material.title),
        author="Генератор раздаточного материала",
    )
    sheet.keepTogetherClass = KeepShortGroups
    styles = {
        name: ParagraphStyle(
            name, fontName=bold if spec.bold else regular, fontSize=spec.size, leading=spec.size * 1.15,
            spaceAfter=spec.after, spaceBefore=spec.before, textColor="#4f4f4f" if spec.gray else "#222222",
            keepWithNext=spec.keep_next, leftIndent=spec.indent, allowWidows=0, allowOrphans=0,
        )
        for name, spec in STYLES.items()
    }
    styles[RULE_STYLE].rightIndent = STYLES[RULE_STYLE].indent
    styles[RULE_STYLE].borderPadding = 5
    styles[RULE_STYLE].borderWidth = 1.25
    styles[RULE_STYLE].borderColor = colors.HexColor(f"#{RULE_BORDER_COLOR}")
    text_width = sheet.width - 12  # Default frame padding on both sides.
    story = []
    for block in material_content(request, audience):
        if isinstance(block, TheoryTable):
            width = text_width / len(block.headers)
            values = []
            for number, row in enumerate(block.values()):
                style = styles["Шапка таблицы" if number == 0 else "Ячейка таблицы"]
                values.append([Paragraph(pdf_text(value, style, width - 12), style) for value in row])
            table = LongTable(values, colWidths=[width] * len(block.headers), repeatRows=1, splitInRow=1)
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#ecf1f4")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b9c3c9")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]))
            story.append(table)
        elif block.style == "page_break":
            story.append(PageBreak())
        else:
            style = styles[block.style]
            paragraph = Paragraph(pdf_text(block.text, style, text_width), style,
                                  bulletText="•" if block.style == "List Bullet" else None)
            if block.keep_next is not None:
                paragraph.keepWithNext = block.keep_next
            story.append(paragraph)

    def page_number(canvas, document) -> None:
        canvas.saveState()
        canvas.setFont(regular, 10)
        canvas.setFillColor("#4f4f4f")
        canvas.drawCentredString(A4[0] / 2, 13 * mm, str(document.page))
        canvas.restoreState()

    sheet.build(story, onFirstPage=page_number, onLaterPages=page_number)
    return output.getvalue()
