from functools import lru_cache
from io import BytesIO
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from export import ExportRequest, TheoryTable, clean_text, short_text, theory_content

SLIDE_WIDTH, SLIDE_HEIGHT = 960, 540
LEFT, RIGHT = 62, 62
CONTENT_WIDTH = SLIDE_WIDTH - LEFT - RIGHT
BOTTOM = 485
FONT = "Arial"
INK = "172D3B"
SECONDARY = "475C64"
GREEN = "166A54"
LIGHT = "F6F9F8"
WHITE = "FFFFFF"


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
    lines = []
    for source in clean_text(text).split("\n"):
        line = ""
        for word in source.split():
            combined = f"{line} {word}" if line else word
            if pdfmetrics.stringWidth(combined, font, size) <= limit:
                line = combined
                continue
            if line:
                lines.append(line)
            line = ""
            for char in word:
                if line and pdfmetrics.stringWidth(line + char, font, size) > limit:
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


def textbox(slide, lines, *, name, y, size, leading, x=LEFT, width=CONTENT_WIDTH, **style):
    height = len(lines) * leading + 4
    shape = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(width), Pt(height))
    shape.name = name
    frame = shape.text_frame
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = Pt(0)
    style_frame(frame, lines, size, leading, **style)
    return height


def add_slide(deck, *, cover=False):
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = RGBColor.from_string(LIGHT if cover else WHITE)
    if not cover:
        textbox(slide, [str(len(deck.slides) - 1)], name="Slide number", y=507, size=12, leading=15,
                x=SLIDE_WIDTH - RIGHT - 35, width=35, color=SECONDARY, alignment=PP_ALIGN.RIGHT)
    return slide


def title_slide(deck, request):
    slide = add_slide(deck, cover=True)
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Pt(LEFT), Pt(132), Pt(72), Pt(5))
    bar.fill.solid()
    bar.fill.fore_color.rgb = RGBColor.from_string(GREEN)
    bar.line.fill.background()
    textbox(slide, [f"Русский язык, {request.settings.grade} класс"], name="Subtitle", y=95,
            size=21, leading=27, color=GREEN, bold=True)
    title = request.material.title.strip() or "Теория русского языка"
    for size in (44, 42, 40, 38, 36, 32, 28, 24, 20):
        lines = wrap_text(title, size, CONTENT_WIDTH, bold=True)
        if len(lines) * (size + 9) <= 320 and (len(lines) == 1 or len(lines[-1].split()) > 1 or len(lines) > 5):
            break
    textbox(slide, lines, name="Title", y=160, size=size, leading=size + 9, bold=True)


def body_slide(deck, title, *, subtitle=""):
    slide = add_slide(deck)
    for size in (32, 28, 26, 22, 18, 14):
        lines = wrap_text(title, size, CONTENT_WIDTH, bold=True)
        if len(lines) * (size + 7) <= 170:
            break
    y = 44 + textbox(slide, lines, name="Title", y=44, size=size, leading=size + 7, bold=True)
    if subtitle:
        lines = wrap_text(subtitle, 16, CONTENT_WIDTH)
        if len(lines) > 3:
            slide.notes_slide.notes_text_frame.text = clean_text(subtitle)
            lines = wrap_text(short_text(subtitle, 140), 16, CONTENT_WIDTH)
        y += textbox(slide, lines, name="Subtitle", y=y, size=16, leading=20, color=SECONDARY)
    return slide, y + 22


def table_slides(deck, section_title, table: TheoryTable):
    title = table.title.strip() or "Таблица"
    subtitle = section_title if section_title.strip().casefold() != title.casefold() else ""
    slide, y = body_slide(deck, title, subtitle=subtitle)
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

    for number, (rows, heights) in enumerate(batches):
        if number:
            slide, y = body_slide(deck, title, subtitle=subtitle)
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
                cell.fill.fore_color.rgb = RGBColor.from_string(GREEN if row_number == 0 else LIGHT if row_number % 2 else WHITE)
                is_header = row_number == 0
                style_frame(cell.text_frame, lines, header_size if is_header else font_size,
                            header_leading if is_header else line_height, color=WHITE if is_header else INK, bold=is_header)


def section_slides(deck, section):
    blocks = list(theory_content(section))
    section_title = section.title.strip() or "Теория"
    slide = None
    subsection = ""

    def open_page(label=""):
        next_slide, point = body_slide(deck, section_title)
        if label:
            lines = wrap_text(label, 24, CONTENT_WIDTH, bold=True)
            point += textbox(next_slide, lines, name="Section heading", y=point, size=24, leading=31, color=GREEN, bold=True) + 8
        return next_slide, point

    def example_height(index):
        if index + 1 >= len(blocks):
            return 0
        example, explanation = blocks[index : index + 2]
        if (isinstance(example, TheoryTable) or isinstance(explanation, TheoryTable)
                or example.style != "Условие задания" or explanation.style != "Пояснение"):
            return 0
        return (len(wrap_text(example.text, 22, CONTENT_WIDTH)) * 29
                + len(wrap_text(explanation.text, 20, CONTENT_WIDTH - 24)) * 27 + 32)

    for index, block in enumerate(blocks):
        if isinstance(block, TheoryTable):
            table_slides(deck, section_title, block)
            slide = None
            continue
        heading = block.style == "Heading 2"
        if heading and index + 1 < len(blocks) and isinstance(blocks[index + 1], TheoryTable):
            continue
        if slide is None:
            slide, y = open_page()
            fresh_top = y
        bullet = block.style == "List Bullet"
        detail = block.style == "Пояснение"
        size, leading = (24, 31) if heading else (20, 27) if detail else (22, 29)
        inset = 24 if detail else 0
        width = CONTENT_WIDTH - inset
        lines = wrap_text(block.text, size, width - (18 if bullet else 0), bold=heading)
        if heading:
            label_height = len(lines) * leading + 12
            reserve = example_height(index + 1) or 65
            if y + label_height + min(reserve, BOTTOM - fresh_top - label_height) > BOTTOM:
                slide, y = open_page()
                fresh_top = y
            subsection = block.text
        elif pair_height := example_height(index):
            label_height = len(wrap_text(subsection, 24, CONTENT_WIDTH, bold=True)) * 31 + 12 if subsection else 0
            if pair_height <= BOTTOM - fresh_top - label_height and y + pair_height > BOTTOM:
                slide, y = open_page(subsection)
        while lines:
            available = int((BOTTOM - y - 10) // leading)
            if available <= 0 or (available < 2 and len(lines) > available):
                slide, y = open_page("" if heading else subsection)
                available = max(1, int((BOTTOM - y - 10) // leading))
            page, lines = lines[:available], lines[available:]
            y += textbox(slide, page, name="Section heading" if heading else "Theory text", y=y, size=size, leading=leading,
                         x=LEFT + inset, width=width, bold=heading, bullet=bullet,
                         color=GREEN if heading else SECONDARY if detail else INK) + (8 if heading else 12)
            bullet = False
            if lines:
                slide, y = open_page("" if heading else subsection)


def pptx_bytes(request: ExportRequest) -> bytes:
    deck = Presentation()
    deck.slide_width = Pt(SLIDE_WIDTH)
    deck.slide_height = Pt(SLIDE_HEIGHT)
    deck.core_properties.title = clean_text(request.material.title)[:255]
    deck.core_properties.author = "Генератор раздаточного материала"
    title_slide(deck, request)
    for section in request.material.theory:
        section_slides(deck, section)
    data = BytesIO()
    deck.save(data)
    return data.getvalue()
