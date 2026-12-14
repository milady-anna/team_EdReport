import re


_SHORT_WORDS = frozenset("а в во да до за и из к ко ли на над не ни но о об от по под при с со у".split())
_WORD = re.compile(r"\S+")
_SPACES = re.compile(r"[ \u00a0\u202f]+")
_CLOSING = re.compile(r"[.,;:!?…»”’)]+$")
_END = re.compile(r"[.!?…»”’)]$")
_BLANK = re.compile(r"_{2,}")
_MAX_LINKED_LENGTH = 36


def keep_words_together(text: str) -> str:
    """Apply nonbreaking spaces without changing the saved text or its line breaks."""
    return "".join(_bind_line(line) for line in text.splitlines(keepends=True))


def _bind_line(line: str) -> str:
    matches = list(_WORD.finditer(line))
    if len(matches) < 2:
        return line

    tokens = [match[0] for match in matches]
    gaps = [line[left.end():right.start()] for left, right in zip(matches, matches[1:])]
    closing = [bool(_CLOSING.fullmatch(token)) for token in tokens]
    words = [index for index, punctuation in enumerate(closing) if not punctuation]
    required = {index - 1 for index, punctuation in enumerate(closing) if index and punctuation}
    if len(words) >= 2:
        required.update(range(words[-2], words[-1]))
    for index, token in enumerate(tokens):
        if not _BLANK.search(token):
            continue
        if index + 1 < len(tokens) and not closing[index + 1] and not _END.search(token):
            required.add(index)
        elif index:
            required.add(index - 1)

    bindable = [bool(_SPACES.fullmatch(gap)) for gap in gaps]
    bound = [eligible and (index in required or " " not in gaps[index]) for index, eligible in enumerate(bindable)]
    starts = [0]
    for index, linked in enumerate(bound, start=1):
        starts.append(starts[-1] if linked else index)

    end = len(tokens) - 1
    for index in range(len(gaps) - 1, -1, -1):
        short_word = _CLOSING.sub("", tokens[index].lstrip("«„“‘(")).casefold() in _SHORT_WORDS
        length = matches[end].end() - matches[starts[index]].start()
        if bound[index] or (bindable[index] and short_word and length <= _MAX_LINKED_LENGTH):
            gaps[index] = gaps[index].replace(" ", "\u00a0")
        else:
            end = index

    return "".join((
        line[:matches[0].start()],
        tokens[0],
        *[gap + token for gap, token in zip(gaps, tokens[1:])],
        line[matches[-1].end():],
    ))
