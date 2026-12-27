"""The one text the system reads: canonical text, quotes, redaction and city names in it."""

# Curly quotes are the subject here, and word lists read better as one string.
# ruff: noqa: RUF001, SIM905

from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from collections import defaultdict, deque
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Self

import yaml

from morning_read.schemas import (
    MAX_SPAN_CHARS,
    MAX_SPAN_WORDS,
    Place,
    QuoteRef,
    RoleFamily,
    Turn,
)

__all__ = [
    "Cities",
    "PlaceMention",
    "TitleFamilies",
    "canonical_text",
    "count_words",
    "find_quote",
    "load_colleges",
    "person_text",
    "redact",
    "repeats_words",
    "span_problem",
]

_TAG: Final = re.compile(r"</?([a-zA-Z][a-zA-Z0-9]*)[^<>]*>")
_HIDDEN_START: Final = re.compile(r"<(script|style)\b[^<>]*>", re.I)
_HIDDEN_END: Final = re.compile(r"</(script|style)\s*>", re.I)
_BETWEEN_DIGITS: Final = re.compile("(?<=\\d)[\u200b-\u200d\u2060\ufeff\u00ad]+(?=\\d)")
"""Such a character in "8 10 years" stands for a dash that is not shown."""
_INVISIBLE: Final = re.compile("[\u200b\u2060\ufeff\u00ad\ud800-\udfff]")
_BLOCKS: Final = frozenset(
    "address article aside blockquote br dd div dl dt figcaption figure footer form h1 h2 h3 h4 "
    "h5 h6 header hr li main nav ol p pre section table tbody td tfoot th thead tr ul".split()
)


def canonical_text(raw: str) -> str:
    """Turn a posting as delivered (HTML, escaped HTML or plain text) into plain lines.

    Markup that arrives escaped is unescaped first. Tags are then stripped, with block tags as
    line breaks, and entities resolved last, so `&lt;3 years` can never be taken for a tag.
    """
    if not _TAG.search(raw):
        raw = html.unescape(raw)
    if _TAG.search(raw):
        raw = _without_hidden(raw)
        raw = re.sub(r"\s+", " ", raw)
        raw = html.unescape(_TAG.sub(_break_or_nothing, raw))
    text = _BETWEEN_DIGITS.sub("-", unicodedata.normalize("NFC", raw))
    text = _INVISIBLE.sub("", text)
    lines = (" ".join(line.split()) for line in text.splitlines())
    # Removing or joining characters can expose a new composition, so normalise once more.
    return unicodedata.normalize("NFC", "\n".join(line for line in lines if line))


def _without_hidden(raw: str) -> str:
    """Comments, scripts and styles, each replaced by a space up to its first closing mark.

    It does what `<!--.*?-->` and `<(script|style)\\b[^<>]*>.*?</\\1\\s*>` do. Those look through
    the rest of the text for every opening that is never closed. This walks the text once.
    """
    kept, at = [], 0
    while (start := raw.find("<!--", at)) >= 0 and (end := raw.find("-->", start + 4)) >= 0:
        kept += [raw[at:start], " "]
        at = end + 3
    raw = "".join([*kept, raw[at:]])

    ends: dict[str, deque[tuple[int, int]]] = defaultdict(deque)
    for match in _HIDDEN_END.finditer(raw):
        ends[_folded(match[1])].append(match.span())
    kept, at = [], 0
    start_tag = _HIDDEN_START.search(raw)
    while start_tag:
        left = ends[_folded(start_tag[1])]
        while left and left[0][0] < start_tag.end():
            left.popleft()
        if left:
            kept += [raw[at : start_tag.start()], " "]
            at = left.popleft()[1]
        start_tag = _HIDDEN_START.search(raw, max(at, start_tag.end()))
    return "".join([*kept, raw[at:]])


def _folded(name: str) -> str:
    """Small letters, one for one, as a pattern that ignores case compares them."""
    return "".join(char.lower()[0] for char in name)


def _break_or_nothing(tag: re.Match[str]) -> str:
    return "\n" if tag.group(1).lower() in _BLOCKS else ""


# --------------------------------------------------------------------------------------
# Quotes
# --------------------------------------------------------------------------------------

_QUOTE_MARKS: Final = str.maketrans(
    {**dict.fromkeys("‘’‚‛′`´", "'"), **dict.fromkeys("“”„‟″«»", '"')}
)


# Scripts written without spaces between words. A letter there always touches the next one, so
# it says nothing about where a word ends. Hangul is not listed: Korean puts spaces.
_UNSPACED: Final = re.compile(
    "["
    "\u0e00-\u0eff"  # Thai, Lao
    "\u1000-\u109f\ua9e0-\ua9ff\uaa60-\uaa7f"  # Burmese
    "\u1780-\u17ff\u19e0-\u19ff"  # Khmer
    "\u3005-\u3007\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f"  # kana
    "\u3100-\u312f\u31a0-\u31bf"  # Bopomofo
    "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003ffff"  # Chinese characters
    "]"
)


def _cuts(text: str, at: int) -> bool:
    """Whether a quote that starts or ends at this place would cut a word or a number in two."""
    if not 0 < at < len(text):
        return False
    before, after = text[at - 1], text[at]
    if before.isdigit() and after.isdigit():
        return True
    if before.isalnum() and after.isalnum():
        return not (_UNSPACED.match(before) or _UNSPACED.match(after))
    if after in ".,":  # "4|.5", "12|,000"
        return before.isdigit() and text[at + 1 : at + 2].isdigit()
    return before in ".," and after.isdigit() and text[max(0, at - 2) : at - 1].isdigit()


def count_words(text: str) -> int:
    """How many whole words and numbers a text holds, by the same rule as `find_quote`.

    A letter of a script written without spaces counts as a word of its own.
    """
    return sum(char.isalnum() and not _cuts(text, at) for at, char in enumerate(text))


def _whole(text: str, wanted: str) -> Iterator[int]:
    """Where `wanted` stands in the text without cutting a word or a number."""
    at = text.find(wanted)
    while at >= 0:
        if not _cuts(text, at) and not _cuts(text, at + len(wanted)):
            yield at
        at = text.find(wanted, at + 1)


def find_quote(text: str, quote: str) -> QuoteRef | None:
    """Locate a verbatim quote of whole words and numbers.

    Exact match first, then taking any run of whitespace as one space and any quote mark for
    another. Whitespace is never removed, so two words or numbers are never joined.
    """
    wanted = unicodedata.normalize("NFC", quote).strip()
    if not wanted:
        return None
    exact = _whole(text, wanted)
    start = next(exact, None)
    if start is not None:
        return _ref(text, start, start + len(wanted), next(exact, None) is not None)
    places = [
        index
        for index, char in enumerate(text)
        if not (char.isspace() and index and text[index - 1].isspace())
    ]
    plain = "".join(" " if text[index].isspace() else text[index] for index in places)
    needle = " ".join(wanted.split()).translate(_QUOTE_MARKS)
    loose = _whole(plain.translate(_QUOTE_MARKS), needle)
    at = next(loose, None)
    if at is None:
        return None
    multiple = next(loose, None) is not None
    return _ref(text, places[at], places[at + len(needle) - 1] + 1, multiple)


def _ref(text: str, start: int, end: int, multiple: bool) -> QuoteRef:
    digest = hashlib.sha256(text[start:end].encode("utf-8")).hexdigest()
    return QuoteRef(start=start, end=end, span_hash=f"sha256:{digest}", multiple=multiple)


def span_problem(span: str) -> str | None:
    """Why a span may not be kept, or None."""
    words = len(span.split())
    if words > MAX_SPAN_WORDS:
        return f"{words} words, limit {MAX_SPAN_WORDS}"
    if len(span) > MAX_SPAN_CHARS:
        return f"{len(span)} characters, limit {MAX_SPAN_CHARS}"
    return None


def repeats_words(text: str, source: str, run: int = 6) -> bool:
    """Whether `text` repeats `run` or more consecutive words of `source`."""
    ours, theirs = _words(text), _words(source)
    known = {tuple(theirs[i : i + run]) for i in range(len(theirs) - run + 1)}
    return any(tuple(ours[i : i + run]) in known for i in range(len(ours) - run + 1))


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", unicodedata.normalize("NFC", text).casefold())


# --------------------------------------------------------------------------------------
# Redaction
# --------------------------------------------------------------------------------------

# Where a word begins and ends. Unlike in "\w", "_" separates words: "Mira_Voss".
_BEGIN: Final = r"(?<![^\W_])"
_END: Final = r"(?![^\W_])"
# An address, a handle or a link: names run together there.
_LINK: Final = re.compile(r"[@/_]|[^\W_]\.[^\W_]")
_PRONOUNS: Final = (
    "he him his himself she her hers herself they them their theirs themself themselves "
    "ze zir zirs zirself hir hirs hirself xe xem xyr xyrs xemself xyrself".split()
)
_PRONOUN: Final = "(?:" + "|".join(sorted(_PRONOUNS, key=len, reverse=True)) + ")"
_PRONOUN_RUN: Final = re.compile(
    rf"{_BEGIN}{_PRONOUN}(?:\s?[/_]\s?{_PRONOUN})*(?:['’](?:s|re|ve|ll|d))?{_END}", re.I
)


_TOKEN: Final = r"(?-i:\[(?:college|name|pronoun)\])"


def redact(text: str, display_name: str, colleges: Iterable[str]) -> str:
    """Replace the person's name, any third-person pronoun and any listed college.

    Swapping one name, pronoun set or college for another gives byte-identical output. Every
    form of a pronoun becomes the same token, because "her" is both "him" and "his".
    `colleges` is the committed list of invented colleges. Any leading part of
    a name counts as the name: "Brightmere", "Brightmere College".
    """
    text = unicodedata.normalize("NFC", text)
    colleges = list(colleges)
    words = [college.split() for college in colleges]
    leading = [" ".join(name[:size]) for name in words for size in range(1, len(name) + 1)]
    text = _replace(text, leading, "[college]")
    name = unicodedata.normalize("NFC", display_name)
    both = [name.split(), name.split()[::-1]]
    handles = "|".join(r"[._\-]*".join(re.escape(part) for part in parts) for parts in both)
    if name.strip():
        joined = rf"({_TOKEN})|{_BEGIN}(?:{handles})\d*{_END}"
        text = re.sub(joined, lambda m: m[1] or "[name]", text, flags=re.I)
    text = _replace(text, [name], "[name]")
    text = _replace(text, [part for part in name.split() if len(part) > 1], "[name]")
    text = re.sub(r"\[name\](?:\s+\[name\])+", "[name]", text)
    return _PRONOUN_RUN.sub("[pronoun]", text)


def _replace(text: str, phrases: Iterable[str], token: str) -> str:
    """Replace whole phrases, longest first, whatever their case or spacing.

    Inside an address, a handle or a link, where names run together, a part of a word is enough.
    """
    patterns = [
        r"\s+".join(re.escape(word) for word in phrase.split())
        for phrase in sorted(set(phrases), key=lambda phrase: (-len(phrase), phrase))
        if phrase.strip()
    ]
    if not patterns:
        return text
    known = "|".join(patterns)
    inside = "|".join(pattern for pattern in patterns if len(pattern) > 2)

    def put(found: re.Match[str]) -> str:
        return found[1] or token

    def address(found: re.Match[str]) -> str:
        if not inside or not _LINK.search(found[0]):
            return found[0]
        return re.sub(rf"({_TOKEN})|(?:{inside})", put, found[0], flags=re.I)

    # A token that is already there is stepped over whole, so repeating changes nothing.
    text = re.sub(rf"({_TOKEN})|{_BEGIN}(?:{known}){_END}", put, text, flags=re.I)
    return re.sub(r"\S+", address, text)


def load_colleges(path: Path) -> tuple[str, ...]:
    """The committed list of invented colleges, `data/colleges.yaml`."""
    return tuple(yaml.safe_load(path.read_text("utf-8"))["colleges"])


def person_text(turns: Sequence[Turn], display_name: str, colleges: Iterable[str]) -> str:
    """A conversation as every reader sees it: redacted, one numbered line per turn."""
    lines = (f"{turn.turn}. {turn.speaker}: {' '.join(turn.text.split())}" for turn in turns)
    return canonical_text(redact("\n".join(lines), display_name, colleges))


def person_turn(text: str, turn: int) -> tuple[int, int] | None:
    """Where the words of one turn stand in a `person_text`, if the person said it."""
    found = re.search(rf"^{turn}\. person: (.*)$", text, re.M)
    return found.span(1) if found else None


# --------------------------------------------------------------------------------------
# Cities
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PlaceMention:
    start: int
    end: int
    place: Place


class Cities:
    """City and country names from `data/cities.yaml`. An unlisted place resolves to nothing."""

    def __init__(self, data: Mapping[str, Any]) -> None:
        self._places: dict[str, Place] = {}
        for country, others in data["countries"].items():
            for name in (country, *others):
                self._places[_plain(name)] = Place(country=country, city=None)
        for country, cities in data["cities"].items():
            self._places.setdefault(_plain(country), Place(country=country, city=None))
            for city, others in cities.items():
                for name in (city, *others):
                    self._places[_plain(name)] = Place(country=country, city=city)
        # Longer names win, so "New England" is read as itself and never as England.
        self._not_places = {_plain(name) for name in data.get("not_places", ())}
        known = {name for name in self._places if len(name) > 2} | self._not_places
        names = sorted(known, key=lambda n: (-len(n), n))
        words = (r"\s+".join(re.escape(word) for word in name.split()) for name in names)
        self._pattern = re.compile(rf"(?<!\w)(?:{'|'.join(words)})(?!\w)", re.I)

    @classmethod
    def load(cls, path: Path) -> Self:
        return cls(yaml.safe_load(path.read_text("utf-8")))

    def resolve(self, name: str) -> Place | None:
        """The place a whole text names, "Kochi" or "Kochi, India", or None."""
        found = self._places.get(_plain(name))
        if found is None and "," in name:
            city, country = (self._places.get(_plain(p)) for p in name.rsplit(",", 1))
            if city and country and country.city is None and city.country == country.country:
                return city
        return found

    def find(self, text: str) -> list[PlaceMention]:
        """Every known place named in a text, in order."""
        # The pattern ignores case more freely than `casefold` does: it takes "İstanbul" for
        # "Istanbul". Such a spelling is not in the table, so it is no known place.
        return [
            PlaceMention(m.start(), m.end(), self._places[_plain(m.group())])
            for m in self._pattern.finditer(text)
            if _plain(m.group()) in self._places and _plain(m.group()) not in self._not_places
        ]


def _plain(name: str) -> str:
    return " ".join(unicodedata.normalize("NFC", name).split()).casefold()


# --------------------------------------------------------------------------------------
# Titles
# --------------------------------------------------------------------------------------


class TitleFamilies:
    """The role family of a job title, by the ordered rules in `data/title_families.yaml`."""

    def __init__(self, rules: Sequence[Mapping[str, Any]]) -> None:
        self._rules: list[tuple[RoleFamily, tuple[str, ...]]] = [
            (rule["family"], tuple(_spaced(phrase) for phrase in rule["phrases"])) for rule in rules
        ]

    @classmethod
    def load(cls, path: Path) -> Self:
        return cls(yaml.safe_load(path.read_text("utf-8")))

    def family(self, title: str) -> RoleFamily:
        words = _spaced(title)
        for family, phrases in self._rules:
            if any(phrase in words for phrase in phrases):
                return family
        return "other"


def _spaced(text: str) -> str:
    """Words between single spaces, so that a phrase can only match whole words."""
    return f" {' '.join(_words(text))} "
