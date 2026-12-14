"""Narrow lookups in Rosenthal's spelling and punctuation handbook."""

import asyncio
import re
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from html.parser import HTMLParser
from time import monotonic
from typing import Protocol

import httpx


HOST = "https://old-rozental.ru"
MAX_REFERENCES = 3
MAX_SUBTOPICS = 9
MAX_EXCERPT_LENGTH = 620
MAX_HTML_BYTES = 400_000
SUCCESS_TTL = 6 * 60 * 60
FAILURE_TTL = 2 * 60
ARTICLE = re.compile(
    r"<!--\s*@+\s*(?P<name>(?:or|pt)_[a-z\d_]+)\s*@+\s*-->(?P<body>.*?)"
    r"<!--\s*@+\s*end\s+(?P=name)\s*@+\s*-->",
    re.IGNORECASE | re.DOTALL,
)
ANCHOR = re.compile(r"ppp_\d{1,3}")
WORDS = re.compile(r"[а-я0-9]+")
LITERAL_TERMS = {"бсп", "ссп", "спп", "пол", "тся", "ться"}
CONJUNCTION_FORMS = {"союз", "союза", "союзу", "союзом", "союзе", "союзы", "союзов", "союзам", "союзами", "союзах"}


class ReferenceTopic(Protocol):
    title: str
    context: str


@dataclass(frozen=True)
class ReferenceSource:
    title: str
    url: str
    excerpt: str

    def public(self) -> dict[str, str]:
        return {"title": self.title, "url": self.url}


@dataclass(frozen=True)
class Section:
    sid: int
    title: str
    terms: str

    @property
    def url(self) -> str:
        category = "orfografia" if self.sid < 85 else "punctuatio"
        return f"{HOST}/{category}.php?sid={self.sid}"


# Section IDs and headings are from the handbook's two tables of contents. The
# phrases include curriculum wording and useful forms of each grammatical term.
SECTIONS = (
    Section(3, "§ 1. Проверяемые безударные гласные в корне", "проверяем безударн гласн|безударн проверяем гласн|проверочн слов|безударн гласн корн|безударн гласн корен"),
    Section(4, "§ 2. Непроверяемые безударные гласные в корне", "непроверяем безударн гласн корн|безударн непроверяем гласн корн|непроверяем безударн гласн|безударн непроверяем гласн|непроверяем гласн корн|словарн слов"),
    Section(5, "§ 3. Чередующиеся гласные в корне", "чередующ гласн корн|чередован гласн корн|корн чередован гласн|кас кос|лаг лож|раст рос|гар гор|бер бир"),
    Section(6, "§ 4. Гласные после шипящих в корне", "шипящ корн|корн шипящ|е о после шипящ корн|о е после шипящ корн"),
    Section(7, "§ 5. Гласные после ц в корне", "ц в корн|корн после ц"),
    Section(10, "§ 7. Звонкие и глухие согласные в корне", "звонк глух согласн|парн согласн корн|проверяем согласн корн"),
    Section(11, "§ 8. Двойные согласные в корне и на стыке приставки и корня", "двойн согласн|удвоенн согласн|стык приставк корн"),
    Section(12, "§ 9. Непроизносимые согласные в корне", "непроизносим согласн"),
    Section(14, "§ 10. Прописная буква в начале текста", "прописн букв начал|заглавн букв начал"),
    Section(15, "§ 11. Собственные имена лиц и клички животных", "собственн имен|имен собственн|кличк животн|заглавн букв имен"),
    Section(17, "§ 13. Географические названия", "географическ назван|географическ имен"),
    Section(29, "§ 25. Сложносокращённые слова и аббревиатуры", "сложносокращенн слов|аббревиатур"),
    Section(31, "Раздел 4. Разделительные ъ и ь", "разделительн ъ|разделительн ь|тверд знак|мягк знак разделительн"),
    Section(33, "§ 27. Приставки на -з и приставка с-", "приставк на з|приставк на с|з с приставк|с з приставк"),
    Section(34, "§ 28. Приставки пре- и при-", "пре при|при пре"),
    Section(35, "§ 29. Буквы ы и и после приставок", "ы и приставк|и ы приставк"),
    Section(37, "§ 30. Буквы о и е после шипящих", "шипящ суффикс|шипящ окончан|суффикс шипящ|окончан шипящ"),
    Section(38, "§ 31. Гласные после ц", "ы и после ц|и ы после ц|гласн после ц|ц окончан|ц суффикс"),
    Section(40, "§ 32. Окончания существительных", "окончан существительн|существительн окончан|склонен существительн|существительн склонен"),
    Section(41, "§ 33. Суффиксы существительных", "суффикс существительн|существительн суффикс|чик щик|ек ик"),
    Section(43, "§ 34. Окончания прилагательных", "окончан прилагательн|прилагательн окончан|склонен прилагательн|прилагательн склонен"),
    Section(44, "§ 35. Суффиксы прилагательных", "суффикс прилагательн|прилагательн суффикс|н нн прилагательн|нн н прилагательн|прилагательн н нн"),
    Section(46, "§ 36. Сложные слова с соединительными гласными", "соединительн гласн|сложн слов соединительн"),
    Section(48, "§ 38. Сложные существительные", "сложн существительн|дефис существительн"),
    Section(49, "§ 39. Сложные прилагательные", "сложн прилагательн|дефис прилагательн"),
    Section(51, "§ 40. Числительные количественные, порядковые, дробные", "количественн числительн|порядков числительн|дробн числительн|склонен числительн|форм числительн|правописан числительн|имя числительн"),
    Section(52, "§ 41. Числительное пол-", "пол полу|написан пол"),
    Section(54, "§ 42. Отрицательные местоимения", "отрицательн местоимен|местоимен не ни|не ни местоимен"),
    Section(55, "§ 43. Местоименные сочетания", "местоименн сочетан|неопределенн местоимен|дефис местоимен"),
    Section(57, "§ 44. Личные окончания глаголов", "личн окончан глагол|окончан глагол|спряжен глагол|глагол спряжен"),
    Section(58, "§ 45. Употребление буквы ь в глагольных формах", "тся ться|ться тся|мягк знак глагол|ь глагольн форм|ь повелительн наклонен|ь инфинитив"),
    Section(59, "§ 46. Суффиксы глаголов", "суффикс глагол|глагол суффикс|ова ева|ыва ива"),
    Section(61, "§ 47. Гласные в суффиксах причастий", "суффикс причаст|причаст суффикс|ущ ющ|ащ ящ|ем им причаст"),
    Section(62, "§ 48. Н и НН в причастиях и отглагольных прилагательных", "н нн причаст|нн н причаст|причаст н нн|н нн отглагольн|нн отглагольн прилагательн"),
    Section(64, "§ 49. Гласные на конце наречий", "гласн конц нареч|о а нареч|нареч суффикс о а"),
    Section(65, "§ 50. Буква ь на конце наречий", "ь конц нареч|мягк знак нареч|шипящ нареч|нареч шипящ"),
    Section(66, "§ 51. Н и НН в наречиях", "н нн нареч|нн н нареч|нареч н нн"),
    Section(67, "§ 52. Отрицательные наречия", "отрицательн нареч|не ни нареч|нареч не ни"),
    Section(68, "§ 53. Слитное и дефисное написание наречий", "слитн написан нареч|дефисн написан нареч|дефис нареч|слитн дефисн нареч"),
    Section(70, "§ 54. Раздельное написание наречных выражений", "раздельн написан нареч|наречн выражен|раздельн нареч"),
    Section(72, "Раздел 15. Правописание предлогов", "правописан предлог|производн предлог|предлог слитн|предлог раздельн|предлог"),
    Section(73, "Раздел 16. Правописание союзов", "правописан союз|союз слитн|союз раздельн|союз чтобы|союз тоже|союз также|союз зато|союз"),
    Section(75, "§ 55. Правописание неотрицательных частиц", "правописан частиц|дефис частиц|частиц бы ли же|частиц то таки|неотрицательн частиц"),
    Section(76, "§ 56. Частица не с существительными", "не с существительн|существительн с не"),
    Section(77, "§ 57. Частица не с прилагательными", "не с прилагательн|прилагательн с не"),
    Section(78, "§ 58. Частица не с числительными и местоимениями", "не с числительн|не с местоимен"),
    Section(79, "§ 59. Частица не с глаголами", "не с глагол|глагол с не|не с деепричаст|деепричаст с не"),
    Section(80, "§ 60. Частица не с причастиями", "не с причаст|причаст с не"),
    Section(81, "§ 61. Частица не с наречиями", "не с нареч|нареч с не"),
    Section(82, "§ 62. Правописание частицы ни", "частиц ни|различен не ни|различ не ни|не и ни|ни и не"),
    Section(83, "Раздел 18. Правописание междометий и звукоподражательных слов", "правописан междомет|звукоподражательн слов|дефис междомет"),
    Section(88, "§ 2. Вопросительный знак", "вопросительн знак|знак вопросител"),
    Section(89, "§ 3. Восклицательный знак", "восклицательн знак|знак восклицател"),
    Section(92, "§ 5. Тире между подлежащим и сказуемым", "тире подлежащ сказуем|подлежащ сказуем тире"),
    Section(93, "§ 6. Тире в неполном предложении", "тире неполн предложен|неполн предложен тире"),
    Section(97, "§ 9. Однородные члены предложения без союзов", "однородн член без союз|однородн член бессоюзн|однородн член предложен|однородн член"),
    Section(98, "§ 10. Однородные и неоднородные определения", "однородн неоднородн определен|неоднородн определен|однородн определен"),
    Section(100, "§ 12. Однородные члены с неповторяющимися союзами", "однородн член неповторяющ союз|однородн член одиночн союз|однородн союз но|однородн союз и"),
    Section(101, "§ 13. Однородные члены с повторяющимися союзами", "однородн повторяющ союз|повторяющ союз однородн|однородн член повторн союз"),
    Section(102, "§ 14. Однородные члены с двойными или парными союзами", "однородн двойным союз|однородн парн союз|двойн союз однородн"),
    Section(103, "§ 15. Обобщающие слова при однородных членах", "обобщающ слов однородн член|однородн член обобщающ слов|обобщающ слов однородн|обобщающ слов"),
    Section(109, "§ 18. Согласованные определения", "согласованн определен|обособлен определен|причастн оборот|определительн оборот|обособлен член"),
    Section(110, "§ 18. Несогласованные определения", "несогласованн определен"),
    Section(111, "§ 19. Обособленные приложения", "обособлен приложен|знак препинан приложен"),
    Section(113, "§ 20. Деепричастные конструкции", "деепричастн конструкц|деепричастн оборот|обособлен деепричаст|деепричаст"),
    Section(114, "§ 20. Обстоятельства, выраженные существительными", "обособлен обстоятельств|обстоятельств выраженн существительн"),
    Section(116, "§ 21. Обособленные дополнения", "обособлен дополнен"),
    Section(118, "§ 22. Уточняющие члены предложения", "уточняющ член|уточняющ обстоятельств|уточнен обособлен"),
    Section(119, "§ 23. Пояснительные конструкции", "пояснительн конструкц|пояснительн член"),
    Section(120, "§ 24. Присоединительные конструкции", "присоединительн конструкц|присоединительн член"),
    Section(122, "§ 25. Вводные слова и словосочетания", "вводн слов|вводн словосочетан|вводн конструкц"),
    Section(124, "§ 26. Вводные предложения", "вводн предложен"),
    Section(125, "§ 26. Вставные предложения и словосочетания", "вставн конструкц|вставн предложен|вставн словосочетан"),
    Section(126, "§ 27. Обращения", "обращен"),
    Section(128, "§ 28. Междометия и частицы", "пунктуац междомет|знак препинан междомет|запят междомет|междомет"),
    Section(133, "§ 30. Запятая в сложносочинённом предложении", "запят сложносочинен предложен|сложносочинен предложен запят|сложносочинен предложен|ссп"),
    Section(135, "§ 32. Тире в сложносочинённом предложении", "тире сложносочинен предложен|сложносочинен предложен тире"),
    Section(137, "§ 33. Запятая между главной и придаточной частями", "главн придаточн част|запят сложноподчинен предложен|сложноподчинен предложен запят|сложноподчинен предложен|спп"),
    Section(138, "§ 34. Запятая при сложных подчинительных союзах", "сложн подчинительн союз|составн подчинительн союз"),
    Section(139, "§ 35. Знаки препинания в СПП с несколькими придаточными", "нескольк придаточн|однородн придаточн|неоднородн придаточн|последовательн подчинен"),
    Section(140, "§ 36. Запятая на стыке двух союзов", "стык двух союз|стык союз"),
    Section(147, "§ 42. Сравнительный оборот", "сравнительн оборот|оборот с как|запят перед как"),
    Section(149, "§ 43. Запятая и точка с запятой в бессоюзном сложном предложении", "бессоюзн сложн предложен|сложн бессоюзн предложен|бессоюзн запят|бсп"),
    Section(150, "§ 44. Двоеточие в бессоюзном сложном предложении", "двоеточ бессоюзн сложн предложен|бессоюзн сложн предложен двоеточ|двоеточ бессоюзн|бессоюзн двоеточ|двоеточ бсп"),
    Section(151, "§ 45. Тире в бессоюзном сложном предложении", "тире бессоюзн сложн предложен|бессоюзн сложн предложен тире|тире бессоюзн|бессоюзн тире|тире бсп"),
    Section(155, "§ 47. Оформление прямой речи", "прям реч|косвенн реч"),
    Section(156, "§ 48. Прямая речь после слов автора", "прям реч после слов автор|слов автор перед прям реч"),
    Section(157, "§ 49. Прямая речь перед словами автора", "прям реч перед слов автор|слов автор после прям реч"),
    Section(158, "§ 50. Слова автора внутри прямой речи", "слов автор внутри прям реч|разрыв прям реч"),
    Section(160, "§ 52. Знаки препинания при диалоге", "диалог знаки препинан|знак препинан диалог|оформлен диалог"),
    Section(164, "§ 55. Кавычки при цитатах", "цитат кавычк|кавычк цитат|оформлен цитат|цитирован"),
)

PART_OF_SPEECH_RULES = {
    "существительн": {40, 41, 48, 76},
    "прилагательн": {43, 44, 49, 62, 77},
    "числительн": {51, 52, 78},
    "местоимен": {54, 55, 78},
    "глагол": {57, 58, 59, 79},
    "причаст": {61, 62, 80},
    "деепричаст": {79},
    "нареч": {64, 65, 66, 67, 68, 70, 81},
    "предлог": {72},
    "союз": {73},
    "частиц": {75, 76, 77, 78, 79, 80, 81, 82},
    "междомет": {83},
}
PART_SPECIFIC_RULES = set.union(*PART_OF_SPEECH_RULES.values())


def words(text: str) -> list[str]:
    return WORDS.findall(text.casefold().replace("ё", "е").replace("\u0301", ""))


def matches(word: str, stem: str) -> bool:
    if stem == "союз":
        return word in CONJUNCTION_FORMS
    return word == stem if len(stem) <= 2 or stem in LITERAL_TERMS else word.startswith(stem)


def specificity(tokens: list[str], phrases: str, *, minimum: int = 1) -> int:
    strongest = 0
    for phrase in phrases.split("|"):
        stems = phrase.split()
        if len(stems) < max(strongest + 1, minimum):
            continue
        for i, word in enumerate(tokens):
            if not matches(word, stems[0]):
                continue
            remaining = iter(tokens[i + 1 : i + len(stems) + 4])
            if all(any(matches(candidate, stem) for candidate in remaining) for stem in stems[1:]):
                strongest = len(stems)
                break
    return strongest


def ranked_sections(topic: ReferenceTopic, subtopics: Sequence[str]) -> list[Section]:
    title = words(topic.title)
    context = words(topic.context[:12_000])
    narrow_titles = [words(value[:400]) for value in subtopics[:MAX_SUBTOPICS]]
    identified_parts = [rules for stem, rules in PART_OF_SPEECH_RULES.items() if any(matches(word, stem) for word in title)]
    allowed_rules = set.union(*identified_parts) if identified_parts else PART_SPECIFIC_RULES
    scores = []
    narrow_best = [0] * len(narrow_titles)
    for section in SECTIONS:
        narrow = [specificity(tokens, section.terms) for tokens in narrow_titles]
        narrow_best = [max(best, value) for best, value in zip(narrow_best, narrow, strict=True)]
        main = specificity(title, section.terms)
        eligible = section.sid in allowed_rules or section.sid not in PART_SPECIFIC_RULES
        related = specificity(context, section.terms, minimum=2) if eligible else 0
        if any(narrow) or main or related:
            scores.append((max(narrow, default=0), main, related, narrow, section))
    scores.sort(key=lambda result: result[:3], reverse=True)
    if narrow_titles:
        scores = [item for item in scores if any(value and value == best for value, best in zip(item[3], narrow_best, strict=True))]
    elif scores and scores[0][1] > 2:
        strongest_title = scores[0][1]
        scores = [item for item in scores if item[1] or item[2] >= strongest_title]
    return [result[4] for result in scores[:MAX_REFERENCES]]


@dataclass(frozen=True)
class Paragraph:
    text: str
    anchor: str = ""


class ArticleParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.paragraphs: list[Paragraph] = []
        self.parts: list[str] | None = None
        self.anchor = ""
        self.ignored_tag = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.ignored_tag:
            return
        if tag in {"script", "style", "noscript", "iframe", "svg", "template"}:
            self.ignored_tag = tag
        elif tag == "a":
            attributes = dict(attrs)
            name = attributes.get("name") or attributes.get("id") or ""
            if ANCHOR.fullmatch(name):
                self.anchor = name
        elif tag == "p":
            self.finish_paragraph()
            self.parts = []
        elif tag == "br" and self.parts is not None:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if self.ignored_tag:
            if tag == self.ignored_tag:
                self.ignored_tag = ""
            return
        if tag == "p":
            self.finish_paragraph()

    def handle_data(self, data: str) -> None:
        if self.parts is not None and not self.ignored_tag:
            self.parts.append(data)

    def finish_paragraph(self) -> None:
        if self.parts is None:
            return
        text = " ".join("".join(self.parts).split())
        self.parts = None
        if len(text) >= 30 and len(words(text)) >= 5:
            self.paragraphs.append(Paragraph(text, self.anchor))


def parse_article(html: str) -> tuple[Paragraph, ...]:
    match = ARTICLE.search(html)
    if not match:
        return ()
    parser = ArticleParser()
    parser.feed(match["body"])
    parser.close()
    parser.finish_paragraph()
    return tuple(parser.paragraphs)


_cache: OrderedDict[int, tuple[float, tuple[Paragraph, ...]]] = OrderedDict()
_inflight: dict[int, asyncio.Task[tuple[Paragraph, ...]]] = {}
_fetch_slots = asyncio.Semaphore(4)


async def download(section: Section) -> tuple[Paragraph, ...]:
    try:
        async with asyncio.timeout(4), _fetch_slots, httpx.AsyncClient(
            follow_redirects=False, trust_env=False, timeout=httpx.Timeout(2.5, connect=1.5),
            headers={"Accept": "text/html", "Accept-Encoding": "identity", "User-Agent": "Razdatka-Education/1.0"},
        ) as client:
            async with client.stream("GET", section.url) as response:
                content_type = response.headers.get("Content-Type", "").lower()
                encoding = response.headers.get("Content-Encoding", "identity").lower()
                if response.status_code != 200 or "text/html" not in content_type or encoding != "identity":
                    return ()
                content = bytearray()
                async for chunk in response.aiter_raw():
                    if len(content) + len(chunk) > MAX_HTML_BYTES:
                        return ()
                    content.extend(chunk)
            return parse_article(content.decode("utf-8-sig", errors="replace"))
    except (TimeoutError, httpx.HTTPError, AssertionError, ValueError):
        return ()


async def fetch_page(section: Section) -> tuple[Paragraph, ...]:
    async def load() -> tuple[Paragraph, ...]:
        try:
            paragraphs = await download(section)
            _cache[section.sid] = monotonic() + (SUCCESS_TTL if paragraphs else FAILURE_TTL), paragraphs
            _cache.move_to_end(section.sid)
            while len(_cache) > 128:
                _cache.popitem(last=False)
            return paragraphs
        finally:
            _inflight.pop(section.sid, None)

    cached = _cache.get(section.sid)
    if cached and cached[0] > monotonic():
        _cache.move_to_end(section.sid)
        return cached[1]
    pending = _inflight.get(section.sid)
    if pending is None:
        pending = asyncio.create_task(load())
        _inflight[section.sid] = pending
    return await asyncio.shield(pending)


def as_source(section: Section, paragraphs: tuple[Paragraph, ...], focus: str, context: str) -> ReferenceSource:
    def stems_for(text: str) -> set[str]:
        return {word[:-2] if len(word) > 5 else word for word in words(text) if len(word) >= 4}

    stems = stems_for(focus)
    context_stems = stems_for(context) - stems
    requested_endings = {"тся", "ться"}.intersection(words(f"{focus} {context}"))
    lead = paragraphs[0]

    def relevance(paragraph: Paragraph) -> tuple[int, int, int]:
        tokens = words(paragraph.text)
        return (
            sum(any(token.endswith(ending) for token in tokens) for ending in requested_endings),
            sum(any(matches(token, stem) for token in tokens) for stem in stems),
            sum(any(matches(token, stem) for token in tokens) for stem in context_stems),
        )

    def clip(text: str, budget: int) -> str:
        if len(text) <= budget:
            return text
        return text[: budget - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"

    best = max(paragraphs[:24], key=relevance)
    # Keep the general rule in view when a later paragraph addresses a more
    # specific case. An exception by itself can be misleading.
    if best != lead:
        raw = clip(lead.text, 390)
        raw += "\n" + clip(best.text, MAX_EXCERPT_LENGTH - len(raw) - 1)
    else:
        raw = clip(lead.text, MAX_EXCERPT_LENGTH)
        if len(paragraphs) > 1 and len(raw) < MAX_EXCERPT_LENGTH // 2:
            nearby = paragraphs[1]
            if nearby.anchor == lead.anchor and len(raw) + len(nearby.text) + 1 <= MAX_EXCERPT_LENGTH:
                raw += "\n" + nearby.text
    url = f"{section.url}#{lead.anchor}" if lead.anchor else section.url
    return ReferenceSource(f"Д. Э. Розенталь. {section.title}", url, raw)


async def references_for(topic: ReferenceTopic, *, subtopics: Sequence[str] = ()) -> list[ReferenceSource]:
    """Find real excerpts for a topic. Unrelated or unavailable pages are omitted."""
    sections = ranked_sections(topic, subtopics)
    if not sections:
        return []
    pages = await asyncio.gather(*(fetch_page(section) for section in sections))
    focus = " ".join(value[:400] for value in subtopics[:MAX_SUBTOPICS]) if subtopics else topic.title[:400]
    context = "" if subtopics else topic.context[:2400]
    return [as_source(section, paragraphs, focus, context) for section, paragraphs in zip(sections, pages, strict=True) if paragraphs]
