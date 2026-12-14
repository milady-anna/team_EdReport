from dataclasses import replace

from export import ExportRequest, Task, TaskType, practice_support_items
from presentation_content import LessonSlide


PRACTICE_HINTS: dict[TaskType, str] = {
    "choice": "Вспомните правило и проверьте по нему каждый вариант.",
    "fill": "Посмотрите на слова рядом с пропуском. Они помогут определить нужную форму.",
    "boolean": "Назовите признак, по которому можно проверить утверждение.",
    "short": "Выделите ключевое слово в вопросе и вспомните подходящее правило.",
    "extended": "Начните с правила и объясните, по какому признаку вы его применили.",
}


def _task_slides(task: Task, number: int) -> list[LessonSlide]:
    if task.type == "boolean":
        options = ("Верно", "Неверно")
    elif task.type == "choice":
        options = tuple(option.strip() for option in task.options if option.strip())
    else:
        options = ()

    answer = task.answer.strip()
    answer_matches = [index for index, option in enumerate(options) if option.casefold() == answer.casefold()]
    correct_option = answer_matches[0] if len(answer_matches) == 1 else None
    hint = task.hint.strip()
    if not hint or hint.casefold() == answer.casefold():
        hint = PRACTICE_HINTS[task.type]

    question = LessonSlide(
        kind="check", section="Практика", title=f"Задание {number}",
        check_number=number, bullets=(task.prompt.strip(),), example=task.example.strip(), options=options,
    )
    return [
        question,
        replace(question, kind="hint", explanation=hint),
        replace(question, kind="answer", answer=answer, correct_option=correct_option, explanation=task.explanation.strip()),
    ]


def plan_practice(request: ExportRequest) -> list[LessonSlide]:
    slides = [
        LessonSlide(
            kind="rule" if support.rule else "example", section="Перед практикой", title=support.title,
            rule=support.rule, example=support.example, explanation=support.explanation,
        )
        for support in practice_support_items(request.material.theory)
    ]
    for number, task in enumerate(request.material.practice, start=1):
        slides.extend(_task_slides(task, number))
    return slides
