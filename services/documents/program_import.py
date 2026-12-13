import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from itertools import islice
from pathlib import Path
from zipfile import ZipFile

import pdfplumber
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from pptx import Presentation

MAX_UPLOAD_SIZE = 15 * 1024 * 1024
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".pptx", ".txt"}
MAX_TOPICS = 250
MAX_CONTEXT_LENGTH = 5_000

GRADE = re.compile(r"^(?:для\s+)?([1-9]|1[01])\s*(?:[-‑–]?\s*(?:й|го)\s*)?класс(?:а)?(?:\s+[А-ЯЁ])?\s*(?:[.:(\-–—].*)?$", re.I)
GRADE_HINT = re.compile(r"(?<![\d–—-])\b([5-9])\s*(?:[-‑–]\s*(?:й|го)\s*)?класс(?:а|е)?\b", re.I)
GRADE_RANGE = re.compile(r"\d\s*[-–—]\s*\d\s*класс", re.I)
NUMBERED_TOPIC = re.compile(r"^(?:тема|раздел|модуль|урок)\s+\d+(?:\.\d+)*\s*[.\s:–—-]*|^(?:\d+(?:\.\d+)*[.)]|[•●▪])\s+", re.I)
SENTENCE_END = re.compile(r"[!?;,:.]$")
TABLE_OF_CONTENTS_ENTRY = re.compile(r"\.{4,}\s*\d*$")
CONTENTS_SECTION = "содержание обучения"
OTHER_SECTIONS = (
    "планируемые результаты", "тематическое планирование", "поурочное планирование",
    "перечень (кодификатор)",
)
METADATA = {
    "содержание", "оглавление", "пояснительная записка", "учебный план",
    "рабочая программа", "календарно-тематическое планирование", "фгос",
    "рабочая программа по русскому языку", "русский язык", "учебная программа",
}


class ProgramError(ValueError):
    pass


@dataclass(frozen=True)
class Line:
    text: str
    page: int | None = None
    heading: bool = False


def clean_text(value: str) -> str:
    return " ".join(value.replace("\u00ad", "").split())


def is_section_end(value: str) -> bool:
    return value.casefold().startswith(OTHER_SECTIONS)


def pdf_lines(payload: bytes) -> Iterator[Line]:
    in_content = False
    try:
        with pdfplumber.open(BytesIO(payload)) as document:
            if len(document.pages) > 400:
                raise ProgramError("PDF содержит больше 400 страниц. Загрузите нужный раздел отдельно.")
            for page in document.pages:
                for item in page.extract_text_lines():
                    value = clean_text(item["text"])
                    if not value or value.isdecimal() or value.startswith("Федеральная рабочая программа |"):
                        continue
                    if value.casefold() == CONTENTS_SECTION:
                        in_content = True
                    elif in_content and is_section_end(value):
                        return
                    letters = [char for char in item["chars"] if char["text"].isalnum()]
                    styled = sum(
                        any(style in char["fontname"].lower() for style in ("bold", "italic", "semibold"))
                        for char in letters
                    )
                    yield Line(value, page.page_number, bool(letters) and styled >= len(letters) * 0.9)
                page.close()
    except ProgramError:
        raise
    except Exception as error:
        raise ProgramError("Не удалось прочитать PDF. Проверьте, что файл открывается без пароля.") from error


def validate_office_archive(payload: bytes, entry: str) -> None:
    try:
        with ZipFile(BytesIO(payload)) as archive:
            if entry not in archive.namelist():
                raise ProgramError("Содержимое файла не соответствует его формату.")
            if sum(item.file_size for item in archive.infolist()) > 60 * 1024 * 1024:
                raise ProgramError("Содержимое документа слишком велико. Загрузите нужный фрагмент.")
    except ProgramError:
        raise
    except Exception as error:
        raise ProgramError("Не удалось открыть документ Office.") from error


def paragraphs(container) -> Iterator[Line]:
    for item in container.iter_inner_content():
        if isinstance(item, Paragraph):
            style = item.style.name.casefold() if item.style else ""
            visible_runs = [run for run in item.runs if run.text.strip()]
            heading = (
                style.startswith(("heading", "заголовок", "title", "название"))
                or (bool(visible_runs) and all(run.bold for run in visible_runs))
            )
            for line in item.text.splitlines():
                if value := clean_text(line):
                    yield Line(value, heading=heading)
        elif isinstance(item, Table):
            for row in item.rows:
                cells = [clean_text(cell.text) for cell in row.cells if cell.text.strip()]
                if cells and cells[0].isdecimal() and len(cells) > 1:
                    yield Line(f"{cells[0]}. {cells[1]}", heading=True)
                    yield from (Line(cell) for cell in cells[2:] if not cell.isdecimal())
                elif cells:
                    yield Line(" ".join(cells))


def word_lines(payload: bytes) -> Iterator[Line]:
    validate_office_archive(payload, "word/document.xml")
    try:
        yield from paragraphs(Document(BytesIO(payload)))
    except Exception as error:
        raise ProgramError("Не удалось прочитать содержимое DOCX.") from error


def slide_lines(payload: bytes) -> Iterator[Line]:
    validate_office_archive(payload, "ppt/presentation.xml")
    try:
        slides = Presentation(BytesIO(payload)).slides
        for number, slide in enumerate(slides, start=1):
            title = slide.shapes.title
            for shape in slide.shapes:
                if shape.has_text_frame:
                    is_title = title is not None and shape.shape_id == title.shape_id
                    for line in shape.text.splitlines():
                        if value := clean_text(line):
                            yield Line(value, number, is_title)
                elif shape.has_table:
                    for row in shape.table.rows:
                        value = clean_text(" ".join(cell.text for cell in row.cells))
                        if value:
                            yield Line(value, number)
    except Exception as error:
        raise ProgramError("Не удалось прочитать содержимое PPTX.") from error


def text_lines(payload: bytes) -> Iterator[Line]:
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            decoded = payload.decode(encoding)
        except UnicodeDecodeError:
            continue
        if "\0" not in decoded:
            for line in decoded.splitlines():
                if value := clean_text(line):
                    yield Line(value, heading=line.lstrip().startswith("#"))
            return
    raise ProgramError("Сохраните текстовый файл в кодировке UTF-8 и повторите загрузку.")


def content_lines(lines: list[Line]) -> tuple[list[Line], bool]:
    start = next((index for index, line in enumerate(lines) if line.text.casefold() == CONTENTS_SECTION), None)
    if start is None:
        return lines, False
    end = next((i for i in range(start + 1, len(lines)) if is_section_end(lines[i].text)), len(lines))
    return lines[start + 1 : end], True


def heading_title(line: Line, canonical: bool) -> str | None:
    text = line.text
    numbered = NUMBERED_TOPIC.match(text)
    if numbered:
        text = text[numbered.end() :]
    text = text.strip("# .:\u200b")
    if len(text) > 130 or not any(char.isalpha() for char in text):
        return None
    if text.casefold() in METADATA or is_section_end(text):
        return None
    if line.heading or numbered:
        return text
    if not canonical and len(text) <= 68 and not SENTENCE_END.search(line.text):
        return text
    return None


def grade_sections(lines: list[Line], default_grade: int | None) -> Iterable[tuple[int, list[Line]]]:
    current_grade = None
    by_grade: dict[int, list[Line]] = {}
    found_grade = False
    for line in lines:
        if TABLE_OF_CONTENTS_ENTRY.search(line.text):
            continue
        if match := GRADE.fullmatch(line.text):
            current_grade = int(match[1])
            found_grade = True
        elif current_grade is not None and 5 <= current_grade <= 9:
            by_grade.setdefault(current_grade, []).append(line)
    if found_grade:
        yield from by_grade.items()
        return

    inferred = {
        int(match[1])
        for line in lines[:30]
        if not GRADE_RANGE.search(line.text)
        for match in GRADE_HINT.finditer(line.text)
    }
    if default_grade is None and len(inferred) == 1:
        default_grade = inferred.pop()
    if default_grade is None:
        raise ProgramError("Укажите класс для файла без явных разделов по классам.")
    yield default_grade, lines


def split_topics(lines: list[Line], canonical: bool) -> Iterator[tuple[str, str, int | None]]:
    label = None
    page = None
    body: list[str] = []
    for line in lines:
        if TABLE_OF_CONTENTS_ENTRY.search(line.text) or is_section_end(line.text):
            continue
        text = heading_title(line, canonical)
        if text:
            if label and (body or not canonical):
                yield label, " ".join(body)[:MAX_CONTEXT_LENGTH] or label, page
            label, page, body = text, line.page, []
        elif label and line.text.casefold() not in METADATA:
            body.append(line.text)
    if label and (body or not canonical):
        yield label, " ".join(body)[:MAX_CONTEXT_LENGTH] or label, page


def import_program(filename: str, payload: bytes, grade: int | None) -> dict:
    extension = Path(filename).suffix.lower()
    extractors = {".pdf": pdf_lines, ".docx": word_lines, ".pptx": slide_lines, ".txt": text_lines}
    if extension not in extractors:
        raise ProgramError("Загрузите программу в формате PDF, DOCX, PPTX или TXT.")
    if len(payload) > MAX_UPLOAD_SIZE:
        raise ProgramError("Размер файла превышает 15 МБ.")
    if not payload:
        raise ProgramError("Файл пуст. Выберите программу или её фрагмент.")

    lines = list(islice(extractors[extension](payload), 25_001))
    if len(lines) > 25_000:
        raise ProgramError("Документ слишком объёмный. Загрузите нужный раздел отдельно.")
    if not any(char.isalpha() for line in lines for char in line.text):
        raise ProgramError("В файле нет доступного текста. Для скана загрузите версию с распознанным текстом.")
    selected, canonical = content_lines(lines)
    title = clean_text(Path(filename).stem.replace("_", " "))[:180]
    opening = " ".join(line.text.casefold() for line in lines[:12])
    if "федеральная рабочая программа" in opening and "русский язык" in opening:
        title = "Федеральная рабочая программа по русскому языку"
    topics = {}
    for selected_grade, group in grade_sections(selected, grade):
        use_styled_headings = canonical and any(line.heading for line in group)
        extracted = list(split_topics(group, use_styled_headings))
        if not extracted and group:
            excerpt = " ".join(line.text for line in group)[:MAX_CONTEXT_LENGTH]
            extracted = [(title or "Загруженный раздел программы", excerpt, group[0].page)]
        for label, context, page in extracted:
            key = selected_grade, label.casefold()
            if existing := topics.get(key):
                previous = existing["context"]
                if context not in previous:
                    existing["context"] = f"{previous}\n\n{context}"[:MAX_CONTEXT_LENGTH]
                continue
            digest = sha256(f"{selected_grade}:{label.casefold()}".encode()).hexdigest()[:14]
            topics[key] = {"id": f"topic-{digest}", "title": label, "grade": selected_grade, "context": context, "page": page}
    if not topics:
        raise ProgramError("В документе не найдены темы для 5–9 классов.")
    if len(topics) > MAX_TOPICS:
        raise ProgramError("Найдено больше 250 тем. Загрузите нужный раздел отдельно.")
    return {"title": title or "Учебная программа", "filename": filename, "topics": list(topics.values())}
