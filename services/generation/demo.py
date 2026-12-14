import re

from demo_bank import LESSONS, Example, Lesson
from demo_theory import LESSONS as DETAILED_LESSONS
from models import (
    ASSESSMENT_KINDS, PRACTICE_LIMIT, Difficulty, GenerateRequest, Material, ReviseRequest,
    Task, TaskType, TheoryBlock, TheoryExample, TheoryRule, TheoryTable, Topic, Variant, Work,
    broad_language_topic, material_title, practice_schedule, task_schedule, work_title,
)
from provider import ProviderError


def _lesson(topic: Topic) -> Lesson | None:
    title = topic.title.lower().replace("ё", "е")
    return next((lesson for lesson in LESSONS if any(marker in title for marker in lesson.markers)), None)


def _source_excerpt(topic: Topic) -> str:
    cleaned = " ".join(topic.context.split())
    return cleaned[:360].rsplit(" ", 1)[0].rstrip(".,;") + "…" if len(cleaned) > 360 else cleaned


def _worked_example(example: Example) -> TheoryExample:
    text = example.text.replace("…", example.insertion) if example.blank == example.text else example.text
    return TheoryExample(text=text, explanation=example.reason)


DEMO_EXPLANATIONS = {
    "безударн": (
        "Произнесите вместе с классом слова «трава́» и «тра́вы». В первом слове гласную корня слышно менее отчётливо, "
        "а во втором на неё падает ударение. Сопоставление этих форм помогает обосновать написание.\n\n"
        "На доске выделите корень и отметьте ударение в обоих словах. Когда ученик называет проверочное слово, "
        "попросите его показать, какая именно гласная стала ударной."
    ),
    "тся": (
        "Сравните «он учится» и «ему нужно учиться». На слух окончания очень похожи. Написание меняется потому, "
        "что у глаголов разная роль: первый сообщает о действии, второй называет само действие.\n\n"
        "Запишите рядом вопросы к двум формам. Попросите класс заметить итоговую букву перед -ся и объяснить её, "
        "опираясь на вопрос."
    ),
    "существительн": (
        "Падеж показывает, как существительное связано с другими словами. Сравните «подошли к пристани» и «ждали на пристани». "
        "В обоих сочетаниях звучит одна и та же форма, но отношения между словами разные.\n\n"
        "Соедините на доске существительное со словом, от которого задаётся вопрос. Сопоставьте предлог, вопрос и смысл связи."
    ),
    "прилагательн": (
        "В выражении «старый мост» прилагательное называет признак. В выражении «к старому мосту» признак остаётся прежним, "
        "но форма обоих слов меняется из-за их роли в предложении.\n\n"
        "Попросите учеников сначала найти существительное. Вместе измените его форму и посмотрите, какие изменения потребуются в прилагательном."
    ),
    "сложноподчин": (
        "При разборе предложения удобно сначала найти, о ком или о чём говорится в каждой части и что об этом сообщается. "
        "Так становятся заметны отдельные грамматические основы.\n\n"
        "Отметьте основы одной чертой для подлежащих и двумя для сказуемых, затем покажите, какие элементы предложения соединяет союз."
    ),
    "фонетик": (
        "При звуковом разборе удобно сначала произнести слово, а затем посмотреть, как оно записано. Например, в слове «ёж» две буквы, "
        "но на начале слова слышится сочетание [й’] и гласного.\n\n"
        "Разберите на доске два слова с одной и той же гласной буквой в разных позициях. Сравнение покажет, почему количество звуков "
        "зависит от места буквы в слове."
    ),
    "лексик": (
        "Смысл слова раскрывается в предложении. В сочетаниях «выход из здания» и «выход из ситуации» одно слово обозначает разные вещи. "
        "В первом случае речь о месте, во втором — о решении.\n\n"
        "Попросите класс подобрать замену слову в каждом примере и проверить, сохраняется ли смысл всей фразы."
    ),
    "деепричаст": (
        "В предложении «Читая письмо, мама улыбнулась» можно представить два действия одного человека. Главное сообщает сказуемое, "
        "а добавочное уточняет, что происходило в тот же момент.\n\n"
        "Обведите на доске всё добавочное действие вместе с зависимыми словами. Так классу проще увидеть границы оборота и место запятой."
    ),
    "причаст": (
        "Сравните «летящие гуси» и «сложенные доски». Оба выделенных слова называют признак через действие, но гуси летят сами, "
        "а доски сложил кто-то другой.\n\n"
        "Замените причастие оборотом со словом «который». Получившаяся фраза поможет увидеть, кто выполняет действие."
    ),
    "нареч": (
        "Слово «тихо» может описывать, как Маша закрыла дверь, или сообщать о состоянии комнаты. По одной форме слова это различие "
        "не увидеть. Помогает полный контекст предложения.\n\n"
        "Сопоставьте примеры на доске. Попросите класс показать, есть ли действие, которое уточняет слово «тихо»."
    ),
    "орфография": (
        "Сравните слова «подъём» и «вьюга». В обоих случаях между согласным и следующим сочетанием звуков есть разделение, "
        "но знаки стоят в разных частях слова.\n\n"
        "Покажите на доске границу приставки в слове «подъём». Затем разберите слово «вьюга» и проследите, где стоит знак во втором примере."
    ),
    "текст": (
        "Два текста могут быть посвящены одному дереву, но строиться по-разному. В одном автор перечисляет признаки клёна, "
        "в другом рассказывает, как ребята его посадили. Тема при этом остаётся близкой, а тип речи меняется.\n\n"
        "Предложите классу сжать каждый текст до одного предложения. Так станет проще сравнить тему, главную мысль и способ изложения."
    ),
}


def _theory(topic: Topic, detailed: bool = False) -> TheoryBlock:
    if detailed:
        prepared = DETAILED_LESSONS.get(broad_language_topic(topic.title))
        if prepared:
            return prepared.model_copy(update={"title": topic.title}, deep=True)
    lesson = _lesson(topic)
    if lesson:
        cases = lesson.examples
        rule_example = _worked_example(cases[0])
        return TheoryBlock(
            title=topic.title,
            body=f"{lesson.rule}\n\n{lesson.reminder}" if detailed else DEMO_EXPLANATIONS[lesson.markers[0]],
            rules=[TheoryRule(text=lesson.rule, example=rule_example.text, explanation=rule_example.explanation)],
            examples=[_worked_example(case) for case in cases[1:3]],
            exceptions=[lesson.reminder],
            tables=[TheoryTable(title="Как применить правило", headers=["Пример", "Ответ", "Объяснение"], rows=[
                [_worked_example(case).text, case.key, case.reason] for case in cases[3:6]
            ])],
        )

    excerpt = _source_excerpt(topic)
    body = (
        f"Для темы «{topic.title}» в деморежиме доступен общий план разбора. "
        "Начните с формулировки в рабочей программе, выделите ключевое понятие и найдите правило в учебнике."
        f"{f' Фрагмент программы: {excerpt}' if excerpt else ''}"
        "\n\nЗапишите исходный пример. Назовите языковой признак и покажите, как он связан с правилом."
    )
    return TheoryBlock(title=topic.title, body=body)


def _fallback(topic: Topic, index: int) -> Example:
    source = _source_excerpt(topic)
    activities = (
        ("Выписано новое для класса понятие.", "выделить ключевой термин и дать пример", "переписать заголовок без пояснений", "перечислить знакомые правила"),
        ("После разбора одного примера сделан вывод.", "проверить вывод на втором примере", "пропустить проверку вывода", "оценить только длину примера"),
        ("В предложении отмечено необычное употребление слова.", "назвать признак и объяснить наблюдение", "привести пример без наблюдения", "заменить объяснение пересказом"),
        ("В описании темы встретился незнакомый термин.", "отыскать связанное правило в учебнике", "выбрать правило по длине названия", "пропустить непонятный термин"),
        ("Учитель принёс два похожих примера с разными пояснениями.", "сравнить два языковых примера", "перечислить лишь номера страниц", "сделать вывод без примеров"),
    )
    situation, key, false_a, false_b = activities[index % len(activities)]
    text = situation
    if source:
        text += f" Фрагмент программы: {source}"
    question = "Какой следующий шаг поможет разобраться с правилом по этой теме?"
    return Example(text, question, key, (false_a, false_b, "заменить тему заголовком из другого раздела"),
                   "Продолжите фразу «Чтобы проверить правило по теме, стоит ___». Предложите конкретный учебный шаг.", key,
                   "Проверяемый языковой пример связывает формулировку темы с конкретным наблюдением. Возможен равноценный ответ с объяснением.")


def _example(topic: Topic, index: int) -> Example:
    lesson = _lesson(topic)
    return lesson.examples[index % len(lesson.examples)] if lesson else _fallback(topic, index)


EXAMPLE_AUTHORS = ("Маши", "Лены", "Саши", "Миши", "Пети", "Иры", "Жени", "Ромы", "Нины", "Риты", "Димы", "Яны")
EXAMPLE_CONTEXTS = (
    "рабочая тетрадь", "школьная заметка", "черновик доклада", "путевой дневник", "поля конспекта",
    "карточка для викторины", "заметки к экскурсии", "письмо другу", "рукопись рассказа", "классный сборник",
    "блокнот наблюдений", "листок для взаимопроверки", "черновик проекта", "упражнение для кружка",
)
PRACTICE_EXAMPLE_OFFSET = 8


def _practice_hint(example: Example) -> str:
    if example.blank == example.text:
        return "Найдите часть слова, в которой стоит пропуск, и вспомните правило для этой позиции."
    if "падеже" in example.question:
        return "Задайте вопрос от связанного слова и проверьте роль существительного в предложении."
    if "звук" in example.question or "слог" in example.question:
        return "Произнесите слово и сравните его произношение с буквенной записью."
    if "основ" in example.question or "части" in example.question or "союз" in example.question:
        return "Отметьте, какие слова или части предложения связаны между собой."
    return "Найдите в примере языковой признак, о котором спрашивает задание."


def _task(topic: Topic, task_type: TaskType, difficulty: Difficulty, index: int, practice: bool = False) -> Task:
    lesson = _lesson(topic)
    period = len(lesson.examples) if lesson else 5
    round_index = index // period
    example = _example(topic, index)
    text = example.text.replace("…", "___") if example.blank == example.text else example.text
    if round_index or difficulty == "hard":
        author = EXAMPLE_AUTHORS[round_index % len(EXAMPLE_AUTHORS)]
        location = EXAMPLE_CONTEXTS[(round_index // len(EXAMPLE_AUTHORS)) % len(EXAMPLE_CONTEXTS)]
        text = f"{location.capitalize()} {author}\n{text}"
    options: list[str] = []
    prompt = example.question
    answer, explanation = example.key, example.reason

    if task_type == "choice":
        options = [example.key, *example.distractors]
        position = index % len(options)
        if position:
            options = options[-position:] + options[:-position]
    elif task_type == "fill":
        if example.blank != example.text:
            prompt = f"{example.question} Ответ: ___"
        answer = example.insertion
    elif task_type == "boolean":
        correct = (index + round_index) % 2 == 0
        claim = example.key if correct else example.distractors[0]
        question = example.question.removesuffix("?")
        prompt = f"Верно ли, что ответ на вопрос «{question}» — «{claim}»?"
        options = ["Верно", "Неверно"]
        answer = "Верно" if correct else "Неверно"
    elif task_type == "extended":
        prompt = f"Обоснуйте ответ на вопрос. {example.question}"
        answer = f"{example.key.rstrip('.')}. {example.reason}"
        explanation += " Принимается равнозначное объяснение с верно названным языковым признаком."

    if difficulty == "easy" and task_type == "short":
        prompt = f"{prompt}\nОтвет запишите кратко."

    return Task(type=task_type, prompt=prompt, example=text, hint=_practice_hint(example) if practice else "",
                options=options, answer=answer, explanation=explanation)


def _tasks(request: GenerateRequest, base: int = 0, topic_offset: int = 0, practice: bool = False) -> list[Task]:
    schedule = practice_schedule(request.settings) if practice else task_schedule(request.settings)
    return [
        _task(request.topics[(index + topic_offset) % len(request.topics)], task_type, difficulty, base + index, practice)
        for index, (task_type, difficulty) in enumerate(schedule)
    ]


def generate_materials(requests: list[GenerateRequest]) -> list[Material]:
    materials = []
    assessment_offset = 0
    for request in requests:
        settings = request.settings

        def variant_for(work_index: int, variant_index: int) -> Variant:
            batch_index = assessment_offset + work_index * settings.variant_count + variant_index
            return Variant(
                title=f"Вариант {variant_index + 1}",
                tasks=_tasks(request, PRACTICE_EXAMPLE_OFFSET + PRACTICE_LIMIT + batch_index * settings.task_count, work_index),
            )

        works = []
        if settings.kind in ASSESSMENT_KINDS:
            works = [
                Work(title=work_title(settings, work_index), variants=[
                    variant_for(work_index, variant_index)
                    for variant_index in range(settings.variant_count)
                ])
                for work_index in range(settings.assignment_count)
            ]
            assessment_offset += settings.assignment_count * settings.variant_count
        materials.append(Material(
            title=material_title(settings, request.topics),
            theory=[_theory(topic, detailed=settings.kind == "theory") for topic in request.topics],
            practice=[] if settings.kind == "theory" else _tasks(request, base=PRACTICE_EXAMPLE_OFFSET, practice=True),
            works=works,
        ))
    return materials


def generate(request: GenerateRequest) -> Material:
    return generate_materials([request])[0]


def _number(instruction: str, pattern: str) -> int | None:
    match = re.search(pattern + r"\s*№?\s*(\d+)", instruction)
    return int(match.group(1)) - 1 if match else None


def revise(request: ReviseRequest) -> Material:
    text = request.instruction.casefold()
    material = request.material.model_copy(deep=True)
    work_filter = _number(text, r"работ[ауеы]")
    variant_filter = _number(text, r"вариант(?:а|е|у)?")
    task_filter = _number(text, r"задани[еяию]")
    shorter = bool(re.search(r"короче|сократи|упрости|попроще|проще", text))
    theory_only = request.settings.kind == "theory" or bool(re.search(r"\bтеори", text))
    if theory_only:
        for block, topic in zip(material.theory, request.topics):
            lesson = _lesson(topic)
            if shorter:
                block.body = block.body.split("\n\n", 1)[0]
            elif re.search(r"добав|ещ[её]", text) and lesson:
                examples = (_worked_example(case) for case in lesson.examples)
                seen = {point.example for point in block.rules} | {example.text for example in block.examples}
                additional = next((example for example in examples if example.text not in seen), None)
                if additional and len(block.examples) < 12:
                    block.examples.append(additional)
            else:
                continue
        if material != request.material:
            return material
        raise ProviderError("В деморежиме можно сократить теорию или добавить подготовленный пример. Для свободной правки подключите GigaChat.", 422)

    if not shorter and not re.search(r"замен|переформулир|обнов|усложни|сложнее", text):
        raise ProviderError("В деморежиме можно заменить упражнение, упростить или усложнить задания, сократить теорию или добавить пример. Для свободной правки подключите GigaChat.", 422)

    difficulty: Difficulty = request.settings.difficulty
    if shorter:
        difficulty = "easy"
    if re.search(r"усложни|сложнее", text):
        difficulty = "hard"

    sections = [] if material.works else [(None, None, material.practice)]
    sections.extend((wi, vi, variant.tasks) for wi, work in enumerate(material.works) for vi, variant in enumerate(work.variants))
    for wi, vi, tasks in sections:
        if (work_filter is not None and work_filter != wi) or (variant_filter is not None and variant_filter != vi):
            continue
        for index, task in enumerate(tasks):
            if task_filter is not None and task_filter != index:
                continue
            topic = request.topics[(index + (wi or 0)) % len(request.topics)]
            base = index + (wi or 0) * 3 + (vi or 0) * 2 + 5
            if shorter:
                lesson = _lesson(topic)
                base %= len(lesson.examples) if lesson else 5
            replacement = _task(topic, task.type, difficulty, base, practice=wi is None)
            if replacement == task:
                replacement = _task(topic, task.type, difficulty, base + 1, practice=wi is None)
            tasks[index] = replacement
    if material == request.material:
        raise ProviderError("В материале нет указанного задания или варианта для правки.", 422)
    return material
