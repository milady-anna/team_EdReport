from collections.abc import Callable

from models import Task, TaskType


# Each pair uses a real third-person form and its infinitive in the same context.
CONTEXTS = (
    ("Оля", "учится", "учиться", "плавать", False),
    ("Катя и Лена", "собираются", "собираться", "в поход", True),
    ("Тимур", "готовится", "готовиться", "к выставке", False),
    ("Илья", "улыбается", "улыбаться", "при встрече", False),
    ("Аня и Вера", "тренируются", "тренироваться", "перед стартом", True),
    ("Саша", "справляется", "справляться", "со сложной задачей", False),
    ("Ира и Оля", "возвращаются", "возвращаться", "из школы", True),
    ("Маша", "заботится", "заботиться", "о щенке", False),
    ("Рома", "интересуется", "интересоваться", "историей города", False),
    ("Миша и Коля", "договариваются", "договариваться", "о встрече", True),
    ("Даша", "делится", "делиться", "новостями с подругой", False),
    ("Алёна", "знакомится", "знакомиться", "с ребятами из нового класса", False),
    ("Лёша и Дима", "прощаются", "прощаться", "с гостями", True),
    ("Валя", "садится", "садиться", "у окна", False),
    ("Юра", "волнуется", "волноваться", "перед выступлением", False),
    ("Света и Вера", "советуются", "советоваться", "с тренером", True),
)
OPENINGS = ("", "Сегодня ", "После обеда ", "С утра ", "На этой неделе ", "В субботу ")
HINT = "Определите, отвечает ли глагол на вопрос начальной формы или обозначает действие того, о ком говорится."


def _cue(index: int) -> dict:
    position, infinitive = divmod(index, 2)
    subject, finite, initial, tail, plural = CONTEXTS[position % len(CONTEXTS)]
    opening = OPENINGS[(position // len(CONTEXTS)) % len(OPENINGS)]
    governor = ("будут" if plural else "будет") if infinitive else ""
    form = initial if infinitive else finite
    lead = f"{opening}{subject}{' ' + governor if governor else ''}"
    return {
        "subject": subject, "tail": tail, "finite": finite, "infinitive": initial,
        "form": form, "governor": governor, "plural": plural, "lead": lead,
        "sentence": f"{lead} {form} {tail}.",
    }


def task_cues(size: int, offset: int = 0) -> list[dict]:
    return [_cue(index) for index in range(offset, offset + size)]


def _build_task(kind: TaskType, index: int, practice: bool) -> Task:
    cue = _cue(index)
    initial = bool(cue["governor"])
    subject, form, lead, tail = (cue[key] for key in ("subject", "form", "lead", "tail"))
    ending = "ться" if initial else "тся"
    stem = form.removesuffix(ending)
    example = f"{lead} {stem}___ {tail}."
    question = "что делать?" if initial else "что делают?" if cue["plural"] else "что делает?"
    if initial:
        explanation = f"Задаём вопрос от слова «{cue['governor']}» ({question}). «{form}» стоит в начальной форме, поэтому пишется -ться."
    else:
        explanation = f"Задаём вопрос к действию ({subject} {question}). «{form}» стоит в третьем лице, поэтому пишется -тся."

    options = []
    answer = form
    if kind == "fill":
        prompt = "Что нужно написать в пропуске?"
        answer = ending
    elif kind == "choice":
        prompt = "Выберите правильное написание глагола в предложении."
        distractor = f"{stem}{'тся' if initial else 'ться'}"
        options = [form, distractor, f"{stem}тса"]
        position = index % len(options)
        options = options[position:] + options[:position]
    elif kind == "boolean":
        expected = "ться" if (index // 2) % 2 else "тся"
        prompt = f"В пропуске нужно написать -{expected}."
        options = ["Верно", "Неверно"]
        answer = options[0] if ending == expected else options[1]
    elif kind == "extended":
        prompt = "Почему выделенный глагол пишется именно так?"
        example = f"{lead} «{form}» {tail}."
        answer = explanation
        explanation = "Названы форма глагола и соответствующий вопрос. По ним объяснено написание слова."
    else:
        prompt = "Напишите глагол целиком, заполнив пропуск."

    return Task(type=kind, prompt=prompt, example=example, hint=HINT if practice else "",
                options=options, answer=answer, explanation=explanation)


def _build_pronunciation_task(kind: TaskType, index: int, practice: bool) -> Task:
    cue = _cue(index)
    form, lead, tail = (cue[key] for key in ("form", "lead", "tail"))
    ending = "ться" if cue["governor"] else "тся"
    example = f"{lead} «{form}» {tail}."
    hint = "Произнесите выделенный глагол и прислушайтесь к его концу." if practice else ""
    explanation = f"При произнесении сочетания -{ending} в слове «{form}» слышится [ца]."
    options = []
    answer = "[ца]"
    if kind == "fill":
        prompt = "Заполните пропуск обозначением звучания."
        example = f"{example}\nВ конце выделенного глагола слышится ___."
    elif kind == "choice":
        prompt = "Выберите, как произносится конец выделенного глагола."
        options = [answer, "[тса]", "[т’са]"]
        position = index % len(options)
        options = options[position:] + options[:position]
    elif kind == "boolean":
        correct = (index // 2) % 2 == 0
        prompt = f"Выделенное сочетание в конце глагола произносится как {answer if correct else '[тса]'}."
        options = ["Верно", "Неверно"]
        answer = options[0] if correct else options[1]
    elif kind == "extended":
        prompt = "Сравните звучание сочетаний в конце двух глаголов."
        example = f"«{cue['finite']}» и «{cue['infinitive']}»."
        answer = "И -тся, и -ться в конце глагола произносятся одинаково. В обоих случаях слышится [ца]."
        explanation = "Названы оба сочетания и объяснено их одинаковое звучание."
    else:
        prompt = "Как произносится конец выделенного глагола?"

    return Task(type=kind, prompt=prompt, example=example, hint=hint,
                options=options, answer=answer, explanation=explanation)


def _fallback_tasks(
    kinds: list[TaskType], previous: list[Task], *, offset: int, practice: bool,
    build_task: Callable[[TaskType, int, bool], Task],
) -> list[Task]:
    used = {" ".join(task.example.casefold().split()) for task in previous}
    tasks = []
    positions = iter(range(offset, offset + 2 * len(CONTEXTS) * len(OPENINGS)))
    for kind in kinds:
        for index in positions:
            task = build_task(kind, index, practice)
            key = " ".join(task.example.casefold().split())
            if key not in used:
                tasks.append(task)
                used.add(key)
                break
        else:
            raise ValueError("Не удалось подобрать разные примеры на -тся и -ться.")
    return tasks


def fallback_tasks(kinds: list[TaskType], previous: list[Task], *, offset: int, practice: bool) -> list[Task]:
    return _fallback_tasks(kinds, previous, offset=offset, practice=practice, build_task=_build_task)


def fallback_pronunciation_tasks(kinds: list[TaskType], previous: list[Task], *, offset: int, practice: bool) -> list[Task]:
    return _fallback_tasks(kinds, previous, offset=offset, practice=practice, build_task=_build_pronunciation_task)
