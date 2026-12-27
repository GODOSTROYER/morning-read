"""Sentences of a posting, and short quotes cut from them. A helper of the rules reader."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Final

from morning_read.schemas import MAX_SPAN_CHARS

Span = tuple[int, int]
MAX_QUOTE_WORDS: Final = 18
"""Well under the limit of 25, so that six quotes fit the limit for one posting."""
MAX_SENTENCE: Final = 700
"""A longer sentence is cut here. It bounds the time that any pattern can take."""

_END: Final = re.compile(r"[.!?]+[\"')\]]*[ \t]+")
_SHORT: Final = re.compile(
    r"(?:^|[\s(])(?:min|max|yrs?|exp|approx|no|vs|etc|e\.g|i\.e|incl|rs|dept|sr|jr|inc|ltd|"
    r"b|m|ph|b\.\s?tech|m\.\s?tech|mos)\.$",
    re.I,
)


def sentences(text: str) -> Iterator[Span]:
    """Sentences and list lines, in order. A line that starts with "or" goes on from the last."""
    held: Span | None = None
    for start, end in _pieces(text):
        joins = re.match(r"\s*or\b", text[start:end], re.I)
        if held and joins and end - held[0] <= MAX_SENTENCE:
            held = (held[0], end)
            continue
        if held:
            yield held
        held = (start, end)
    if held:
        yield held


def _pieces(text: str) -> Iterator[Span]:
    for line in re.finditer(r"[^\n]+", text):
        start = line.start()
        for stop in _END.finditer(text, line.start(), line.end()):
            head = text[max(start, stop.start() - 12) : stop.start() + 1]
            if not _SHORT.search(head):
                yield from _cut(text, start, stop.end())
                start = stop.end()
        yield from _cut(text, start, line.end())


def _cut(text: str, start: int, end: int) -> Iterator[Span]:
    while end - start > MAX_SENTENCE:
        space = text.rfind(" ", start + 1, start + MAX_SENTENCE)
        stop = space if space > start else start + MAX_SENTENCE
        yield start, stop
        start = stop
    if text[start:end].strip():
        yield start, end


def quote_around(text: str, core: Span, sentence: Span) -> str | None:
    """The sentence, or as many whole words around `core` as a short quote may hold."""
    low, high = sentence
    words = [match.span() for match in re.finditer(r"\S+", text[low:high])]
    words = [(low + a, low + b) for a, b in words]
    inside = [n for n, (a, b) in enumerate(words) if b > core[0] and a < core[1]]
    if not inside:
        return None
    first, last = inside[0], inside[-1]

    def fits(a: int, b: int) -> bool:
        within = a >= 0 and b < len(words) and b - a < MAX_QUOTE_WORDS
        return within and words[b][1] - words[a][0] <= MAX_SPAN_CHARS

    if not fits(first, last):
        return None
    while True:  # what follows a figure explains it more often than what precedes it
        if fits(first, last + 1):
            last += 1
        elif fits(first - 1, last):
            first -= 1
        else:
            return text[words[first][0] : words[last][1]]
