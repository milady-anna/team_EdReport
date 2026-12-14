import re
from dataclasses import dataclass
from typing import Literal

from export import ExportRequest, TheoryExample, TheorySection, TheoryTable, clean_text


SlideKind = Literal["concept", "rule", "example", "table", "check", "hint", "answer", "recap"]


@dataclass(frozen=True)
class LessonSlide:
    section: str
    title: str
    kind: SlideKind
    bullets: tuple[str, ...] = ()
    rule: str = ""
    example: str = ""
    explanation: str = ""
    table: TheoryTable | None = None
    check_number: int | None = None
    notes: str = ""
    options: tuple[str, ...] = ()
    correct_option: int | None = None
    answer: str = ""


SENTENCE_END = re.compile(r"[.!?…]+[»“”)]*(?=\s+|$)")
ABBREVIATION = re.compile(r"\b(?:[А-ЯЁ]|т|см|стр|рис|напр)\.$")
LIST_MARK = re.compile(r"^(?:[•–—-]|\d+[.)])\s+")
FOLLOW_UP = re.compile(
    r"^(?:это|так|здесь|поэтому|таки[ейм]|эти|они|их|об[ае]|он|она|оно|в этих|в них|в перво[йм]|во второ[йм])\b",
    re.I,
)
ILLUSTRATION = re.compile(r"^(?:например\b|сравни(?:те)?\b|допустим\b|представь(?:те)?\b)", re.I)
EXAMPLE_MARKER = re.compile(
    r"\b(?:например|сравни(?:те)?|слово|слова|в (?:слов[еах]+|предложени[ия][х]?|сочетани[ия][х]?|выражени[ия][х]?|фраз[еах]+))"
    r"[\s,:]+(?=«)",
    re.I,
)
QUOTED = re.compile(r"«([^«»\n]+)»")
QUOTED_SERIES = re.compile(r"«[^«»\n]+»(?:(?:(?:\s*[,;/–—-]\s*|\s+и\s+))«[^«»\n]+»)*")
WORD = re.compile(r"[а-яёa-z0-9]+", re.I)
REFLEXIVE_FORM = re.compile(r"[а-яё]{2,}ть?ся", re.I)
SPELLING_CUE = re.compile(r"\b(?:пиш[а-яё]*|напис[а-яё]*|мягк[а-яё]*\s+знак[а-яё]*)\b", re.I)
COMMON_ROOTS = {
    "какой", "какие", "почему", "зачем", "слов", "слово", "слове", "форм", "форма", "формы",
    "грамм", "опред", "работ", "прави", "прове", "приме", "вопро", "сравн", "новый", "пишем", "случа",
    "отлич", "найди", "всегд", "выбир", "выбор", "главн", "помог", "или", "что", "это", "котор",
}


def _sentences(text: str) -> list[str]:
    result = []
    for line in clean_text(text).splitlines():
        line = LIST_MARK.sub("", " ".join(line.split()))
        start = 0
        for match in SENTENCE_END.finditer(line):
            part = line[start : match.end()].strip()
            rest = line[match.end() :].lstrip()
            if rest and (rest[0].islower() or ABBREVIATION.search(part)):
                continue
            if part.count("«") > part.count("»") or part.count("„") > part.count("“"):
                continue
            result.append(part)
            start = match.end()
        if line[start:].strip():
            result.append(line[start:].strip())
    return result


def _theses(text: str, *, limit: int = 3, desired_length: int = 155, example: str = "") -> tuple[str, ...]:
    paragraphs = [_sentences(part) for part in re.split(r"\n(?:[ \t]*\n)+", clean_text(text))]
    sentences = [sentence for group in paragraphs for sentence in group]
    if not sentences:
        return ()

    def standalone(sentence: str) -> bool:
        return len(sentence) <= desired_length and not (FOLLOW_UP.match(sentence) or ILLUSTRATION.match(sentence))

    preferred = [sentence for sentence in sentences if standalone(sentence)]
    if preferred:
        words = " ".join(_key(example))
        if words:
            distinct = [sentence for sentence in preferred if f" {words} " not in f" {' '.join(_key(sentence))} "]
            preferred = distinct or preferred
        # Show a thought from each part of the chapter before using another from the same paragraph.
        first_in_each = [next((sentence for sentence in group if sentence in preferred), "") for group in paragraphs]
        selected = tuple(dict.fromkeys([*(s for s in first_in_each if s), *preferred]))[:limit]
        return tuple(sorted(selected, key=sentences.index))
    short = [sentence for sentence in sentences if len(sentence) <= desired_length and not FOLLOW_UP.match(sentence)]
    if short:
        return tuple(dict.fromkeys(short))[:limit]
    # Keep a complete sentence even if no short one was authored. The original remains in the notes.
    return (min(sentences, key=len),)


def _analysis(text: str) -> str:
    sentences = _sentences(text)
    if not sentences:
        return ""
    selected = sentences[:1]
    for candidate in sentences[1:3]:
        if sum(map(len, selected)) + len(candidate) + len(selected) > 225:
            break
        selected.append(candidate)
    return " ".join(selected)


def _roots(text: str) -> set[str]:
    return {word[:5] for word in WORD.findall(text.casefold().replace("ё", "е")) if len(word) >= 3} - COMMON_ROOTS


def _key(text: str) -> tuple[str, ...]:
    return tuple(WORD.findall(text.casefold().replace("ё", "е")))


def _chapter_match(title: str, body: str, section_roots: set[str], context: str) -> int:
    shared = _roots(context) - section_roots
    title_roots = _roots(title) - section_roots
    anchors = shared & title_roots
    details = (shared & _roots(body)) - title_roots
    return 5 * len(anchors) + min(3, len(details)) if anchors else min(5, len(details))


def _from_chapter(text: str) -> str:
    for candidate in _sentences(text):
        marker = EXAMPLE_MARKER.search(candidate)
        if marker:
            match = QUOTED_SERIES.match(candidate, marker.end())
            if match:
                return match[0]
        if ILLUSTRATION.match(candidate):
            lead = re.sub(r"^(?:например|сравни(?:те)?)[:,\s]+", "", candidate, flags=re.I)
            if len(lead) <= 165 and lead != candidate:
                return lead
    return ""


def _concept_example(title: str, body: str, section: TheorySection) -> str:
    inline = _from_chapter(body)
    if inline:
        return inline
    body_key = f" {' '.join(_key(body))} "
    candidates = [(rule.example, f"{rule.text} {rule.explanation}") for rule in section.rules if rule.example.strip()]
    for example, _ in candidates:
        words = _key(example)
        if len(words) >= 2 and f" {' '.join(words)} " in body_key:
            return example
    section_roots = _roots(section.title)
    ranked = sorted(
        ((_chapter_match(title, body, section_roots, context), example) for example, context in candidates),
        key=lambda item: item[0],
        reverse=True,
    )
    if ranked and ranked[0][0] >= 5 and (len(ranked) == 1 or ranked[0][0] > ranked[1][0]):
        return ranked[0][1]
    return ""


def _checkpoint(example: TheoryExample, section: str, number: int) -> tuple[LessonSlide, LessonSlide]:
    words = f" {' '.join(_key(example.text))} "
    terms = tuple(dict.fromkeys(
        term for term in QUOTED.findall(example.explanation)
        if 1 <= len(_key(term)) <= 3 and f" {' '.join(_key(term))} " in words
    ))
    reflexive = {word.casefold(): word for word in WORD.findall(example.text) if REFLEXIVE_FORM.fullmatch(word)}
    if len(reflexive) == 1 and SPELLING_CUE.search(example.explanation):
        prompt = f"Обоснуйте написание «{next(iter(reflexive.values()))}»."
    elif len(terms) == 1:
        term = terms[0]
        authentic = re.search(rf"(?<!\w){re.escape(term)}(?!\w)", example.text, flags=re.I)
        prompt = f"Объясните употребление «{authentic[0] if authentic else term}» в примере."
    else:
        prompt = "Объясните, как применить изученное правило к этому примеру."
    return (
        LessonSlide(section, "Попробуйте сами", "check", (prompt,), example=example.text, check_number=number),
        LessonSlide(
            section, "Проверьте себя", "answer", example=example.text,
            explanation=_analysis(example.explanation), notes=example.explanation, check_number=number,
        ),
    )


def _worked_examples(section: TheorySection) -> list[TheoryExample]:
    seen = {_key(rule.example) for rule in section.rules if rule.example.strip()}
    examples = []
    for case in section.examples:
        key = _key(case.text)
        if key and key not in seen:
            examples.append(case)
            seen.add(key)
    return examples


def _check_sources(sections: list[TheorySection]) -> list[tuple[int, TheoryExample]]:
    eligible = [
        (index, case)
        for index, section in enumerate(sections)
        if section.body.strip() or any(chapter.body.strip() for chapter in section.chapters)
        or any(rule.text.strip() for rule in section.rules)
        for case in _worked_examples(section)
        if case.explanation.strip() and len(case.text) <= 340
    ]
    if not eligible:
        return []
    first = eligible[0]
    last = next((pair for pair in reversed(eligible) if _key(pair[1].text) != _key(first[1].text)), None)
    return [first, last] if last else [first]


def _instruction_slides(section: TheorySection, title: str) -> list[LessonSlide]:
    slides = []
    if section.body.strip():
        example = _from_chapter(section.body)
        slides.append(
            LessonSlide(title, "С чего начнём" if section.chapters else title, "concept",
                        _theses(section.body, example=example), example=example, notes=section.body)
        )
    chapters = [chapter for chapter in section.chapters if chapter.body.strip()]
    rules_by_chapter: dict[int | None, list[LessonSlide]] = {}
    section_roots = _roots(title)
    for rule in (item for item in section.rules if item.text.strip()):
        scores = [
            _chapter_match(chapter.title, chapter.body, section_roots, f"{rule.text} {rule.explanation}")
            for chapter in chapters
        ]
        best = max(scores, default=0)
        matched = scores.index(best) if best >= 5 and scores.count(best) == 1 else None
        heading = chapters[matched].title.strip() if matched is not None else ""
        rules_by_chapter.setdefault(matched, []).append(
            LessonSlide(
                title, heading or "Правило", "rule", rule=rule.text, example=rule.example,
                explanation=_analysis(rule.explanation), notes=rule.explanation,
            )
        )
    for index, chapter in enumerate(chapters):
        chapter_title = chapter.title.strip() or title
        example = _concept_example(chapter_title, chapter.body, section)
        slides.append(LessonSlide(
            title, chapter_title, "concept", _theses(chapter.body, example=example),
            example=example, notes=chapter.body,
        ))
        slides.extend(rules_by_chapter.get(index, ()))
    slides.extend(rules_by_chapter.get(None, ()))
    return slides


def _checkpoint_position(slides: list[LessonSlide], example: TheoryExample) -> int:
    if not slides:
        return 0
    terms = _roots(example.explanation)
    scores = []
    for slide in slides:
        labels = _roots(f"{slide.title} {slide.rule}")
        details = _roots(slide.notes) - labels
        score = 3 * len(terms & labels) + len(terms & details)
        scores.append(score + int(slide.kind == "rule" and score >= 4))
    best = max(scores)
    if best >= 4 and scores.count(best) == 1:
        return scores.index(best) + 1
    return max(1, (len(slides) + 1) // 2)


def _review_slides(section: TheorySection, title: str, reserved: set[tuple[str, ...]]) -> list[LessonSlide]:
    slides = []
    examples = [case for case in _worked_examples(section) if _key(case.text) not in reserved]
    if examples:
        shown = list(dict.fromkeys((0, len(examples) // 2, len(examples) - 1)))
        remaining = "\n\n".join(
            f"{case.text}\n{case.explanation}" for index, case in enumerate(examples) if index not in shown
        )
        for index in shown:
            case = examples[index]
            notes = "\n\n".join(part for part in (case.explanation, remaining if index == shown[-1] else "") if part)
            slides.append(LessonSlide(
                title, "Разберём пример", "example",
                example=case.text, explanation=_analysis(case.explanation), notes=notes,
            ))
    for table in section.tables:
        slides.append(LessonSlide(title, table.title.strip() or "Таблица", "table", table=table))
    exceptions = [item for item in section.exceptions if item.strip()]
    for start in range(0, len(exceptions), 2):
        group = exceptions[start : start + 2]
        notes = "\n\n".join(group)
        example = _from_chapter(notes)
        slides.append(LessonSlide(
            title, "Исключения и частые ошибки", "concept", _theses(notes, limit=2, example=example),
            example=example, notes=notes,
        ))
    return slides


def plan_lesson(request: ExportRequest) -> list[LessonSlide]:
    sections = request.material.theory
    checkpoints = _check_sources(sections)
    reserved = {_key(case.text) for _, case in checkpoints}
    lesson: list[LessonSlide] = []
    takeaways: list[str] = []
    for index, section in enumerate(sections):
        title = section.title.strip() or "Теория"
        instruction = _instruction_slides(section, title)
        review = _review_slides(section, title, reserved)
        checks = [(number, example) for number, (owner, example) in enumerate(checkpoints, start=1) if owner == index]
        local_takeaways = [thesis for rule in section.rules for thesis in _theses(rule.text, limit=1)]
        if not local_takeaways:
            local_takeaways = [slide.bullets[0] for slide in instruction if slide.bullets]
        if local_takeaways:
            takeaways.append(local_takeaways[0])
            if len(sections) == 1 and len(local_takeaways) > 2:
                takeaways.append(local_takeaways[len(local_takeaways) // 2])
            if len(sections) == 1 and len(local_takeaways) > 1:
                takeaways.append(local_takeaways[-1])

        if checks:
            number, first = checks[0]
            midpoint = _checkpoint_position(instruction, first)
            lesson.extend(instruction[:midpoint])
            lesson.extend(_checkpoint(first, title, number))
            lesson.extend(instruction[midpoint:])
        else:
            lesson.extend(instruction)
        lesson.extend(review)
        if len(checks) > 1:
            number, second = checks[1]
            lesson.extend(_checkpoint(second, title, number))
    if takeaways:
        unique = tuple(dict.fromkeys(takeaways))
        selected = tuple(unique[i] for i in dict.fromkeys((0, len(unique) // 2, len(unique) - 1)))
        lesson.append(LessonSlide("", "Что запомнить", "recap", selected))
    return lesson
