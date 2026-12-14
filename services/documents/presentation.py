import re
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.slide import Slide
from pptx.util import Pt
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from export import CHOICE_LABELS, RULE_BORDER_COLOR, ExportRequest, TheoryTable, clean_text, short_text
from presentation_content import LessonSlide, plan_lesson
from presentation_practice import plan_practice
from typography import keep_words_together

SLIDE_WIDTH, SLIDE_HEIGHT = 960, 540
LEFT, RIGHT = 62, 62
CONTENT_WIDTH = SLIDE_WIDTH - LEFT - RIGHT
BOTTOM = 470
FONT = "Arial"
INK = "202244"
SECONDARY = "545773"
INDIGO = "45458B"
VIOLET_FOG = "EFEFFA"
TEAL = "166862"
MINT = "E7F5F1"
GREEN = "17633F"
GREEN_PAPER = "E2F3E9"
AMBER = "854A16"
AMBER_PAPER = "FFF2DE"
ROSE_PAPER = "FFF2F3"
LIGHT = "F8F8FD"
WHITE = "FFFFFF"
RULE_PADDING = 11
FOOTER = 491
BREAKABLE_SPACE = re.compile(r"[^\S\u00A0\u202F]+")

STAGE = {
    "concept": ("Объяснение", INDIGO),
    "rule": ("Правило", RULE_BORDER_COLOR),
    "example": ("Разбор", TEAL),
    "table": ("Сравнение", TEAL),
    "check": ("Попробуйте сами", INDIGO),
    "hint": ("Подсказка открыта", AMBER),
    "answer": ("Ответ открыт", GREEN),
    "recap": ("Итог", TEAL),
}


@lru_cache(maxsize=1)
def measurement_fonts() -> tuple[str, str]:
    pairs = (
        ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
        ("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf", "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"),
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    )
    for regular, bold in pairs:
        if Path(regular).is_file() and Path(bold).is_file():
            pdfmetrics.registerFont(TTFont("SlidesRegular", regular))
            pdfmetrics.registerFont(TTFont("SlidesBold", bold))
            return "SlidesRegular", "SlidesBold"
    return "Helvetica", "Helvetica-Bold"


def wrap_text(text: str, size: int, width: float, *, bold: bool = False) -> list[str]:
    font = measurement_fonts()[int(bold)]
    limit = width * 0.94

    def measure(value: str) -> float:
        return pdfmetrics.stringWidth(value, font, size)

    lines = []
    for source in keep_words_together(clean_text(text)).split("\n"):
        line = ""
        for group in BREAKABLE_SPACE.split(source.strip()):
            # A group wider than the full box can break at its word boundaries first.
            words = (group,) if measure(group) <= limit else group.split()
            for word in words:
                combined = f"{line} {word}" if line else word
                if measure(combined) <= limit:
                    line = combined
                    continue
                if line:
                    lines.append(line)
                line = ""
                if measure(word) <= limit:
                    line = word
                    continue
                for char in word:
                    if line and measure(line + char) > limit:
                        lines.append(line)
                        line = ""
                    line += char
        lines.append(line)
    return lines


def style_frame(frame, lines, size, leading, *, color=INK, bold=False, bullet=False, alignment=PP_ALIGN.LEFT):
    frame.clear()
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.TOP
    frame.text = "\v".join(lines)
    paragraph = frame.paragraphs[0]
    paragraph.alignment = alignment
    paragraph.line_spacing = Pt(leading)
    paragraph.space_before = paragraph.space_after = Pt(0)
    paragraph.font.name = FONT
    paragraph.font.size = Pt(size)
    paragraph.font.bold = bold
    paragraph.font.color.rgb = RGBColor.from_string(color)
    if bullet:
        properties = paragraph._p.get_or_add_pPr()
        properties.set("marL", str(Pt(18)))
        properties.set("indent", str(Pt(-14)))
        bullet_char = OxmlElement("a:buChar")
        bullet_char.set("char", "•")
        properties.append(bullet_char)


def textbox(slide, lines, *, name, y, size, leading, x=LEFT, width=CONTENT_WIDTH,
            fill=None, outline=None, padding=0, **style):
    height = len(lines) * leading + 4 + 2 * padding
    shape = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(width), Pt(height))
    shape.name = name
    if fill:
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor.from_string(fill)
    if outline:
        shape.line.color.rgb = RGBColor.from_string(outline)
        shape.line.width = Pt(1.5)
    frame = shape.text_frame
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = Pt(padding)
    style_frame(frame, lines, size, leading, **style)
    return height


def add_slide(deck, background=LIGHT):
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = RGBColor.from_string(background)
    return slide


def color_band(slide, x, y, width, height, color):
    shape = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(width), Pt(height))
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string(color)
    shape.line.fill.background()


def limited_lines(text, size, width, maximum, *, bold=False):
    lines = wrap_text(text, size, width, bold=bold)
    if len(lines) <= maximum:
        return lines
    shortened = short_text(" ".join(lines[maximum - 1 :]), max(10, len(lines[maximum - 1]) - 5))
    return [*lines[: maximum - 1], wrap_text(shortened, size, width, bold=bold)[0]]


def title_slide(deck, request):
    slide = add_slide(deck, INK)
    color_band(slide, 690, 0, 270, FOOTER - 11, INDIGO)
    color_band(slide, 690, FOOTER - 11, 270, 11, "85C8BD")
    textbox(slide, ["Аа"], name="Типографика", y=155, size=108, leading=128,
            x=715, width=220, color="D6D6F4", bold=True, alignment=PP_ALIGN.CENTER)
    cover_kind = "Практика" if request.settings.kind == "practice" else "Урок"
    textbox(slide, [f"{cover_kind} · Русский язык · {request.settings.grade} класс"],
            name="Подзаголовок", y=108, size=18, leading=25, color="A5DCD3", bold=True, width=590)
    title = request.material.title.strip() or "Теория русского языка"
    for size in (48, 42, 36, 32, 27, 24, 20):
        lines = wrap_text(title, size, 580, bold=True)
        balanced = len(lines) != 2 or len(lines[-1].split()) > 1
        if len(lines) * (size + 9) <= 280 and balanced:
            break
    textbox(slide, lines, name="Title", y=164, size=size, leading=size + 9, bold=True, color=WHITE, width=580)
    return slide


def body_slide(deck, title, *, kind, section="", continued=False):
    slide = add_slide(deck)
    label, color = STAGE[kind]
    color_band(slide, 0, 0, SLIDE_WIDTH, 5, color)
    kicker = " · ".join(part for part in (
        label if label.casefold() != title.casefold() else "",
        section if section.casefold() != title.casefold() else "",
        "продолжение" if continued else "",
    ) if part)
    if kicker:
        textbox(slide, limited_lines(kicker, 14, CONTENT_WIDTH, 1, bold=True), name="Раздел", y=28,
                size=14, leading=18, color=color, bold=True)
    for size in (35, 32, 28, 24, 22, 18):
        lines = wrap_text(title, size, CONTENT_WIDTH, bold=True)
        if len(lines) * (size + 6) <= 105:
            break
    y = 59 + textbox(slide, lines, name="Title", y=59, size=size, leading=size + 6, bold=True)
    return slide, y + 21


def table_slides(deck, section_title, table: TheoryTable):
    title = table.title.strip() or "Таблица"
    slide, y = body_slide(deck, title, kind="table", section=section_title)
    font_size, line_height, padding = 17, 22, 14
    width = CONTENT_WIDTH / len(table.headers)
    values = table.values()
    for header_size in (17, 16, 15, 14, 13, 12, 11):
        header_leading = header_size + 5
        headers = [wrap_text(header, header_size, width - 18, bold=True) for header in table.headers]
        header_height = max(map(len, headers)) * header_leading + padding
        if y + header_height + line_height + padding <= BOTTOM:
            break
    row_capacity = max(1, int((BOTTOM - y - header_height - padding) // line_height))
    batches = []
    batch = [headers]
    heights = [header_height]
    for row in values[1:]:
        wrapped = [wrap_text(cell, font_size, width - 18) for cell in row]
        for start in range(0, max(map(len, wrapped)), row_capacity):
            cells = [lines[start : start + row_capacity] for lines in wrapped]
            row_height = max(map(len, cells)) * line_height + padding
            if y + sum(heights) + row_height > BOTTOM and len(batch) > 1:
                batches.append((batch, heights))
                batch, heights = [headers], [header_height]
            batch.append(cells)
            heights.append(row_height)
    batches.append((batch, heights))

    slides = []
    for number, (rows, heights) in enumerate(batches):
        if number:
            slide, y = body_slide(deck, title, kind="table", section=section_title, continued=True)
        slides.append(slide)
        shape = slide.shapes.add_table(len(rows), len(table.headers), Pt(LEFT), Pt(y), Pt(CONTENT_WIDTH), Pt(sum(heights)))
        shape.name = "Таблица"
        native = shape.table
        native.first_row = True
        native.horz_banding = False
        for row_number, (row, height) in enumerate(zip(rows, heights)):
            native.rows[row_number].height = Pt(height)
            for col_number, lines in enumerate(row):
                cell = native.cell(row_number, col_number)
                cell.margin_left = cell.margin_right = Pt(9)
                cell.margin_top = cell.margin_bottom = Pt(6)
                cell.fill.solid()
                cell.fill.fore_color.rgb = RGBColor.from_string(TEAL if row_number == 0 else MINT if row_number % 2 else WHITE)
                is_header = row_number == 0
                style_frame(cell.text_frame, lines, header_size if is_header else font_size,
                            header_leading if is_header else line_height, color=WHITE if is_header else INK, bold=is_header)
    return slides


def bullet_points(slide, bullets, y, *, width=CONTENT_WIDTH, max_lines=4, size=23):
    leading = size + 8
    for point in bullets:
        lines = limited_lines(point, size, width - 18, max_lines)
        y += textbox(slide, lines, name="Тезис", y=y, size=size, leading=leading, width=width, bullet=True) + 8
    return y


def example_box(slide, example, y, *, label="Пример", x=LEFT, width=CONTENT_WIDTH, maximum=3):
    text = f"{label}. {example}"
    lines = limited_lines(text, 21, width - 24, maximum)
    return textbox(slide, lines, name=label, y=y, x=x, width=width, size=21, leading=27, fill=MINT, padding=12)


def explanation_text(slide, explanation, y, *, x=LEFT, width=CONTENT_WIDTH):
    available = int((BOTTOM - y - 4) // 25)
    if explanation and available > 0:
        lines = limited_lines(explanation, 19, width, min(available, 4))
        textbox(slide, lines, name="Разбор примера", y=y, x=x, width=width, size=19, leading=25, color=SECONDARY)


def teaching_slide(deck, item: LessonSlide):
    slide, y = body_slide(deck, item.title, kind=item.kind, section=item.section)
    if item.bullets and item.example:
        split = 452
        example_x = LEFT + split + 28
        example_width = CONTENT_WIDTH - split - 28
        line_budget = max(1, min(3, int(((BOTTOM - y) / len(item.bullets) - 12) // 29)))
        bullet_points(slide, item.bullets, y, width=split, max_lines=line_budget, size=21)
        end = y + example_box(slide, item.example, y, x=example_x, width=example_width, maximum=4)
        explanation_text(slide, item.explanation, end + 10, x=example_x, width=example_width)
    else:
        y = bullet_points(slide, item.bullets, y, max_lines=3)
        if item.example:
            y += example_box(slide, item.example, y) + 12
        explanation_text(slide, item.explanation, y)
    return [slide]


def rule_slides(deck, item: LessonSlide):
    slide, y = body_slide(deck, item.title, kind="rule", section=item.section)
    visible_example = limited_lines(f"Пример. {item.example}", 21, CONTENT_WIDTH - 24, 3) if item.example else []
    example_height = len(visible_example) * 27 + 40 if visible_example else 0
    explanation_space = 36 if item.explanation else 0
    for size in (23, 21, 19):
        leading = size + 7
        lines = wrap_text(item.rule, size, CONTENT_WIDTH - 2 * RULE_PADDING, bold=True)
        if y + len(lines) * leading + 2 * RULE_PADDING + 4 + example_height + explanation_space <= BOTTOM:
            break

    slides = [slide]
    while lines:
        remaining = BOTTOM - y - 2 * RULE_PADDING - 4 - example_height - explanation_space
        count = max(1, int(remaining // leading))
        page, lines = lines[:count], lines[count:]
        y += textbox(slide, page, name="Правило", y=y, size=size, leading=leading, bold=True,
                     fill=ROSE_PAPER, outline=RULE_BORDER_COLOR, padding=RULE_PADDING) + 10
        if visible_example:
            y += textbox(slide, visible_example, name="Пример", y=y, size=21, leading=27, fill=MINT, padding=12) + 8
        if not lines:
            explanation_text(slide, item.explanation, y)
        if lines:
            slide, y = body_slide(deck, item.title, kind="rule", section=item.section, continued=True)
            slides.append(slide)
    return slides


def task_slides(deck, item: LessonSlide) -> tuple[list[Slide], int]:
    slides: list[Slide] = []
    slide, y = None, 0
    content_bottom = BOTTOM - 72

    def new_page():
        nonlocal slide, y
        slide, y = body_slide(deck, item.title, kind=item.kind, section=item.section, continued=bool(slides))
        slides.append(slide)

    def capacity(leading, padding, bottom):
        return int((bottom - y - 4 - 2 * padding) // leading)

    def flow(text, *, name, size, leading, padding=0, bottom=content_bottom, bullet=False, **style):
        nonlocal y
        width = CONTENT_WIDTH - 2 * padding - (18 if bullet else 0)
        lines = wrap_text(text, size, width, bold=style.get("bold", False))
        first_page = None
        while lines:
            count = capacity(leading, padding, bottom)
            if count < min(len(lines), 2):
                new_page()
                count = capacity(leading, padding, bottom)
            if first_page is None:
                first_page = len(slides) - 1
            block, lines = lines[:count], lines[count:]
            y += textbox(slide, block, name=name, y=y, size=size, leading=leading, padding=padding,
                         bullet=bullet, **style) + 10
            bullet = False
        return first_page

    new_page()
    for prompt in item.bullets:
        flow(prompt, name="Задание", size=21, leading=27, bullet=True)
    if item.example:
        flow(f"Пример. {item.example}", name="Пример", size=21, leading=27, padding=12, fill=MINT)

    correct_page = None
    if item.options:
        columns = 1 if len(item.options) <= 2 else 2 if len(item.options) <= 8 else 4
        gap, size, leading, padding = 9, 18, 22, 7
        width = (CONTENT_WIDTH - gap * (columns - 1)) / columns
        options = [wrap_text(f"{CHOICE_LABELS[index]}. {value}", size, width - 2 * padding, bold=True)
                   for index, value in enumerate(item.options)]
        for start in range(0, len(options), columns):
            row = options[start : start + columns]
            row_size = max(map(len, row))
            count = capacity(leading, padding, content_bottom)
            if row_size > count:
                new_page()
            offset = 0
            while offset < row_size:
                if offset:
                    labels = ", ".join(CHOICE_LABELS[start + column] for column, lines in enumerate(row)
                                       if len(lines) > offset)
                    y += textbox(slide, [f"Продолжение · {labels}"], name="Продолжение вариантов", y=y,
                                 size=13, leading=17, color=SECONDARY, bold=True) + 3
                count = capacity(leading, padding, content_bottom)
                for column, lines in enumerate(row):
                    chunk = lines[offset : offset + count]
                    if not chunk:
                        continue
                    index = start + column
                    correct = item.kind == "answer" and index == item.correct_option
                    textbox(slide, chunk, name=f"Вариант {CHOICE_LABELS[index]}", y=y,
                            x=LEFT + column * (width + gap), width=width, size=size, leading=leading,
                            fill=GREEN_PAPER if correct else VIOLET_FOG, outline=GREEN if correct else None,
                            padding=padding, bold=correct, color=GREEN if correct else INK)
                    if correct and correct_page is None:
                        correct_page = len(slides) - 1
                # Move by full wrapped lines so alternatives sharing a prefix stay distinguishable.
                y += min(count, row_size - offset) * leading + 4 + 2 * padding + gap
                offset += count
                if offset < row_size:
                    new_page()

    message = item.explanation
    if item.kind == "hint" and message:
        label, fill, color = "Подсказка", AMBER_PAPER, AMBER
    elif item.kind == "answer":
        label, fill, color = "Ответ", GREEN_PAPER, GREEN
        if item.answer and item.correct_option is None:
            message = " ".join(part for part in (item.answer, item.explanation) if part)
    else:
        return slides, 0
    feedback_page = 0
    if message:
        y = max(y, 391) if item.options else y + 8
        feedback_page = flow(f"{label}. {message}", name=label, size=18, leading=23, bottom=BOTTOM,
                             fill=fill, padding=10, color=color, bold=item.kind == "answer")
    return slides, correct_page if correct_page is not None else feedback_page


def write_notes(slide, item: LessonSlide):
    notes = []
    if item.notes:
        notes.append(item.notes)
    if item.kind in {"check", "hint", "answer"} and item.bullets:
        notes.append("\n".join(item.bullets))
    for label, value in (("Правило", item.rule), ("Пример", item.example), ("Пояснение", item.explanation)):
        if value and value not in item.notes:
            notes.append(f"{label}. {value}")
    if item.options:
        notes.append("\n".join(f"{CHOICE_LABELS[index]}. {option}" for index, option in enumerate(item.options)))
    if item.answer:
        notes.append(f"Ответ. {item.answer}")
    if notes:
        slide.notes_slide.notes_text_frame.text = clean_text("\n\n".join(notes))


def nav_button(slide, text, target, x, *, width=149, primary=False, cover=False):
    height = 32
    shape = slide.shapes.add_textbox(Pt(x), Pt(FOOTER), Pt(width), Pt(height))
    shape.name = text
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string(
        "85C8BD" if cover else INDIGO if primary else VIOLET_FOG,
    )
    frame = shape.text_frame
    frame.margin_left = frame.margin_right = Pt(4)
    frame.margin_top = frame.margin_bottom = Pt(0)
    color = INK if cover else WHITE if primary else INDIGO
    style_frame(frame, [text], 13, 17, color=color, bold=True, alignment=PP_ALIGN.CENTER)
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    shape.click_action.target_slide = target


def add_navigation(rendered: list[tuple[Slide, LessonSlide | None]], stages: dict[tuple[int, str], int]):
    visible = [index for index, (_, item) in enumerate(rendered) if item is None or item.kind not in {"hint", "answer"}]
    positions = {index: position for position, index in enumerate(visible)}
    last_task_page = {}
    for position, index in enumerate(visible):
        item = rendered[index][1]
        if item is not None and item.kind == "check":
            last_task_page[item.check_number] = position
    for index, (slide, item) in enumerate(rendered):
        if item is None:
            if len(visible) > 1:
                nav_button(slide, "Начать", rendered[visible[1]][0], LEFT, cover=True)
            continue

        number = item.check_number
        check = stages.get((number, "check"), index)
        hidden = item.kind in {"hint", "answer"}
        position = positions[check if hidden else index]
        prev = visible[max(position - 1, 0)]
        advance = last_task_page.get(number, position) if hidden else position
        next_index = visible[advance + 1] if advance + 1 < len(visible) else 0
        next_slide, next_item = rendered[next_index]
        if hidden:
            slide._element.set("show", "0")
        nav_button(slide, "К заданию" if hidden else "Назад", rendered[check if hidden else prev][0], LEFT, width=114)
        textbox(slide, [f"{position} / {len(visible) - 1}"], name="Номер слайда", y=FOOTER + 8,
                x=190, width=84, size=12, leading=16, color=SECONDARY)
        next_label = "К началу" if next_item is None else "Дальше"
        hint = stages.get((number, "hint"))
        answer = stages.get((number, "answer"))
        if item.kind == "check":
            if hint is not None:
                nav_button(slide, "Открыть подсказку", rendered[hint][0], 422, width=151)
            if answer is not None:
                nav_button(slide, "Показать ответ", rendered[answer][0], 585, width=151, primary=True)
        elif item.kind == "hint" and answer is not None:
            nav_button(slide, "Показать ответ", rendered[answer][0], 585, width=151, primary=True)
        elif next_item is not None and item.kind != "answer":
            what = STAGE[next_item.kind][0] if next_item.title == item.title else next_item.title
            title = limited_lines(f"Далее · {what}", 13, 430, 1)
            textbox(slide, title, name="Следующая тема", y=FOOTER + 7, x=292, width=430,
                    size=13, leading=17, color=SECONDARY)
        if hidden and index + 1 < len(rendered) and rendered[index + 1][1] is item:
            nav_button(slide, "Продолжить разбор", rendered[index + 1][0], 422, width=151)
        nav_button(slide, next_label, next_slide, 749, primary=item.kind not in {"check", "hint"})


def pptx_bytes(request: ExportRequest) -> bytes:
    deck = Presentation()
    deck.slide_width = Pt(SLIDE_WIDTH)
    deck.slide_height = Pt(SLIDE_HEIGHT)
    deck.core_properties.title = clean_text(request.material.title)[:255]
    deck.core_properties.author = "Генератор раздаточного материала"
    rendered: list[tuple[Slide, LessonSlide | None]] = [(title_slide(deck, request), None)]
    stages: dict[tuple[int, str], int] = {}
    plan = plan_practice(request) if request.settings.kind == "practice" else plan_lesson(request)
    for item in plan:
        if item.kind == "table" and item.table is not None:
            slides = table_slides(deck, item.section, item.table)
        elif item.kind == "rule" and item.rule:
            slides = rule_slides(deck, item)
        elif item.kind in {"check", "hint", "answer"}:
            slides, entry = task_slides(deck, item)
            if item.check_number is not None:
                stages[item.check_number, item.kind] = len(rendered) + entry
        else:
            slides = teaching_slide(deck, item)
        for slide in slides:
            write_notes(slide, item)
            rendered.append((slide, item))
    add_navigation(rendered, stages)
    data = BytesIO()
    deck.save(data)
    return data.getvalue()
