"""The one text the system reads: canonical text, quotes, redaction and city names in it."""

# Curly quotes are the subject here, and word lists read better as one string.
# ruff: noqa: RUF001, SIM905

from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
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
    "find_quote",
    "load_colleges",
    "person_text",
    "redact",
    "repeats_words",
    "span_problem",
]

_TAG: Final = re.compile(r"</?([a-zA-Z][a-zA-Z0-9]*)[^<>]*>")
_COMMENT: Final = re.compile(r"<!--.*?-->", re.S)
_HIDDEN: Final = re.compile(r"<(script|style)\b[^<>]*>.*?</\1\s*>", re.S | re.I)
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
        raw = _HIDDEN.sub(" ", _COMMENT.sub(" ", raw))
        raw = re.sub(r"\s+", " ", raw)
        raw = html.unescape(_TAG.sub(_break_or_nothing, raw))
    text = _INVISIBLE.sub("", unicodedata.normalize("NFC", raw))
    lines = (" ".join(line.split()) for line in text.splitlines())
    # Removing or joining characters can expose a new composition, so normalise once more.
    return unicodedata.normalize("NFC", "\n".join(line for line in lines if line))


def _break_or_nothing(tag: re.Match[str]) -> str:
    return "\n" if tag.group(1).lower() in _BLOCKS else ""


# --------------------------------------------------------------------------------------
# Quotes
# --------------------------------------------------------------------------------------

_QUOTE_MARKS: Final = str.maketrans(
    {**dict.fromkeys("‘’‚‛′`´", "'"), **dict.fromkeys("“”„‟″«»", '"')}
)


def find_quote(text: str, quote: str) -> QuoteRef | None:
    """Locate a verbatim quote. Exact match first, then ignoring whitespace and quote style."""
    wanted = unicodedata.normalize("NFC", quote).strip()
    if not wanted:
        return None
    start = text.find(wanted)
    if start >= 0:
        return _ref(text, start, start + len(wanted), text.find(wanted, start + 1) >= 0)
    kept = [index for index, char in enumerate(text) if not char.isspace()]
    squeezed = "".join(text[index] for index in kept).translate(_QUOTE_MARKS)
    needle = "".join(wanted.split()).translate(_QUOTE_MARKS)
    at = squeezed.find(needle)
    if at < 0:
        return None
    multiple = squeezed.find(needle, at + 1) >= 0
    return _ref(text, kept[at], kept[at + len(needle) - 1] + 1, multiple)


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

_PRONOUNS: Final = (
    "he him his himself she her hers herself they them their theirs themself themselves "
    "ze zir zirs zirself hir hirs hirself xe xem xyr xyrs xemself xyrself".split()
)
_PRONOUN: Final = "(?:" + "|".join(sorted(_PRONOUNS, key=len, reverse=True)) + ")"
_PRONOUN_RUN: Final = re.compile(
    rf"(?<!\w){_PRONOUN}(?:\s?/\s?{_PRONOUN})*(?:['’](?:s|re|ve|ll|d))?(?!\w)", re.I
)


_TOKEN: Final = r"(?-i:\[(?:college|name|pronoun)\])"


def redact(text: str, display_name: str, colleges: Iterable[str]) -> str:
    """Replace the person's name, any third-person pronoun and any listed college.

    Swapping one name, pronoun set or college for another gives byte-identical output. Every
    form of a pronoun becomes the same token, because "her" is both "him" and "his".
    `colleges` is the committed list of invented colleges. Each also goes by its first word alone.
    """
    text = unicodedata.normalize("NFC", text)
    colleges = list(colleges)
    short = [college.split()[0] for college in colleges if college.strip()]
    text = _replace(text, [*colleges, *short], "[college]")
    name = unicodedata.normalize("NFC", display_name)
    text = _replace(text, [name], "[name]")
    text = _replace(text, [part for part in name.split() if len(part) > 1], "[name]")
    text = re.sub(r"\[name\](?:\s+\[name\])+", "[name]", text)
    return _PRONOUN_RUN.sub("[pronoun]", text)


def _replace(text: str, phrases: Iterable[str], token: str) -> str:
    """Replace whole phrases, longest first, whatever their case or spacing.

    Inside an email address, where names run together, a part of a word is enough.
    """
    patterns = [
        r"\s+".join(re.escape(word) for word in phrase.split())
        for phrase in sorted(set(phrases), key=lambda phrase: (-len(phrase), phrase))
        if phrase.strip()
    ]
    if not patterns:
        return text
    known = "|".join(patterns)

    def put(found: re.Match[str]) -> str:
        return found[1] or token

    def address(found: re.Match[str]) -> str:
        return re.sub(rf"({_TOKEN})|(?:{known})", put, found[0], flags=re.I)

    # A token that is already there is stepped over whole, so repeating changes nothing.
    text = re.sub(rf"({_TOKEN})|(?<!\w)(?:{known})(?!\w)", put, text, flags=re.I)
    return re.sub(r"(?<!\S)[^\s@]+@[^\s@]+", address, text)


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
