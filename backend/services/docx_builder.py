"""Сборка двух DOCX: лист ученика и лист ответов для учителя. Файлы создаются в памяти."""
import io

from docx import Document
from docx.shared import Pt

LETTERS = ["А", "Б", "В", "Г"]
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _doc(title: str):
    doc = Document()
    doc.core_properties.title = title
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"
    return doc


def _par(doc, text: str, size: int, bold: bool = False, indent: bool = False):
    p = doc.add_paragraph()
    if indent:
        p.paragraph_format.left_indent = Pt(24)
    run = p.add_run(text)
    run.bold = bold
    run.font.size = Pt(size)
    return p


def _to_bytes(doc) -> bytes:
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _head(session: dict) -> str:
    topic = session["topic"]
    return f"{topic['subject_title']}, {topic['grade']} класс. Тема: {topic['title']}"


def build_student(session: dict) -> bytes:
    large = bool(session["params"].get("large_font"))
    size = 16 if large else 12
    doc = _doc("Лист ученика")
    _par(doc, "Лист ученика", size + 4, bold=True)
    _par(doc, _head(session), size)
    _par(doc, "Фамилия, имя: ______________________    Дата: ____________", size)
    for i, task in enumerate(session["tasks"], 1):
        _par(doc, f"{i}. {task['question']}", size, bold=True)
        kind = task["type"]
        if kind == "choice":
            for letter, option in zip(LETTERS, task["options"]):
                _par(doc, f"{letter}) {option}", size, indent=True)
        elif kind == "true_false":
            _par(doc, "(  ) Верно        (  ) Неверно", size, indent=True)
        elif kind == "short_answer":
            _par(doc, "Ответ: ______________________", size, indent=True)
    return _to_bytes(doc)


def _answer_text(task: dict) -> str:
    kind = task["type"]
    if kind == "choice":
        i = task["correct_index"]
        return f"{LETTERS[i]}) {task['options'][i]}"
    if kind == "true_false":
        return "Верно" if task["answer"] else "Неверно"
    extra = [a for a in task.get("accepted_answers", []) if a != task["answer"]]
    text = task["answer"]
    if extra:
        text += " (допустимо также: " + "; ".join(extra) + ")"
    return text


def build_teacher(session: dict) -> bytes:
    large = bool(session["params"].get("large_font"))
    size = 16 if large else 12
    doc = _doc("Лист ответов")
    _par(doc, "Лист ответов (для учителя)", size + 4, bold=True)
    _par(doc, _head(session), size)
    for i, task in enumerate(session["tasks"], 1):
        _par(doc, f"{i}. {task['question']}", size)
        _par(doc, f"Ответ: {_answer_text(task)}", size, bold=True, indent=True)
    _par(doc, "Задания составлены с помощью ИИ. Проверьте их перед использованием на уроке.",
         max(size - 2, 9))
    return _to_bytes(doc)
