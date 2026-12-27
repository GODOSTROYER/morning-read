"""Typed fields without a model: structured ATS data, the rules reader, the merge, span checks.

Everything here is a pure function of its inputs. The rules reader is also what runs on pasted
text, so it takes any text and reports what it cannot find as `not_stated`.
"""

# Curly marks and dashes are matched here on purpose.
# ruff: noqa: RUF001

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Self, get_args

import yaml

from morning_read.fields.passages import Span, quote_around, sentences
from morning_read.fields.pay import ashby_pay, lakh_per_year, lever_pay, read_pay, same_pay
from morning_read.fields.years import read_years
from morning_read.schemas import (
    CANARY_FIELD,
    FieldName,
    MergedField,
    Pay,
    QuoteRef,
    ReaderField,
    State,
)
from morning_read.text import Cities, TitleFamilies, canonical_text, find_quote, span_problem

__all__ = [
    "FIELDS",
    "FieldRead",
    "RulesReader",
    "SkillNames",
    "ats_fields",
    "lakh_per_year",
    "merge",
    "read_of",
    "same_reading",
    "span_problems",
    "to_rows",
]

FIELDS: Final[tuple[FieldName, ...]] = get_args(FieldName)
MAX_SKILLS: Final = 12
MAX_POSTING_WORDS: Final = 100
DROP_ORDER: Final[tuple[FieldName, ...]] = (
    "role_family",
    "employment_type",
    "work_mode",
    "location",
    "pay",
    "experience_years",
)
"""Which quote gives up its text first when a posting has too many quoted words."""


@dataclass(frozen=True)
class FieldRead:
    """One field as one reader sees it. `value` is in the plain form used in files."""

    value: Any = None
    state: State = "not_stated"
    quote_ref: QuoteRef | None = None
    ats_field: str | None = None


NOT_STATED: Final = FieldRead()


# --------------------------------------------------------------------------------------
# Skills
# --------------------------------------------------------------------------------------


class SkillNames:
    """Skill names from `data/skills.yaml`, found in a text or tidied from a list."""

    def __init__(self, data: Mapping[str, Mapping[str, Sequence[str]]]) -> None:
        self._names: dict[str, str] = {}
        self._exact: dict[str, str] = {}
        for name, others in data["any_case"].items():
            for word in (name, *others):
                self._names[_plain(word)] = name
        for group in ("exact", "letters"):
            for name, forms in data[group].items():
                self._names.setdefault(name, name)
                for form in forms:
                    self._exact[form] = name
                    self._names.setdefault(_plain(form), name)
        loose = [word for word in self._names if word not in map(_plain, self._exact)]
        letters = [form for forms in data["letters"].values() for form in forms]
        exact = [form for form in self._exact if form not in letters]
        self._loose = re.compile(rf"(?<![\w.+#-]){_any(loose)}(?![\w+#])", re.I)
        self._strict = re.compile(rf"(?<![\w.+#-]){_any(exact)}(?![\w+#]|\s(?:to|at)\b)")
        self._letters = re.compile(
            rf"(?:(?<=[,/(] )|(?<=[,/(])|(?<=\b(?:in|or) )|(?<=\b(?:and) )|(?<=\b(?:with) )|(?<=\bof )|^)"
            rf"{_any(letters)}"
            r"(?=\s?[,/().;:]|\s(?:and|or|programming|language|developer|services|microservices)\b|\s?$)",
            re.M,
        )

    def find(self, text: str) -> list[tuple[int, int, str]]:
        """Every known skill named in a text, in order, without overlaps."""
        found = [
            (m.start(), m.end(), self._names[_plain(m[0])]) for m in self._loose.finditer(text)
        ]
        for pattern in (self._strict, self._letters):
            found += [(m.start(), m.end(), self._exact[m[0]]) for m in pattern.finditer(text)]
        found.sort(key=lambda entry: (entry[0], -entry[1]))
        kept: list[tuple[int, int, str]] = []
        for entry in found:
            if not kept or entry[0] >= kept[-1][1]:
                kept.append(entry)
        return kept

    def top(self, text: str) -> list[str]:
        """Up to 12 names: those named most often, and of these the ones named first."""
        count: dict[str, int] = {}
        for _, _, name in self.find(text):
            count[name] = count.get(name, 0) + 1
        order = {name: n for n, name in enumerate(count)}
        return sorted(count, key=lambda name: (-count[name], order[name]))[:MAX_SKILLS]

    def tidy(self, names: Iterable[str]) -> list[str]:
        """The usual spelling of each name, once, in the order given."""
        plain = (_plain(name) for name in names)
        return list(dict.fromkeys(self._names.get(name, name) for name in plain if name))


def _plain(text: str) -> str:
    return " ".join(text.split()).lower()


def _any(words: Iterable[str]) -> str:
    longest_first = sorted(set(words), key=lambda word: (-len(word), word))
    return "(?:" + "|".join(re.escape(word) for word in longest_first) + ")"


# --------------------------------------------------------------------------------------
# Places
# --------------------------------------------------------------------------------------

_NO_CITY: Final = re.compile(
    r"\b(?:remote|hybrid|on-?site|office|anywhere|multiple|various|all|any|pan|region|north|south|"
    r"east|west|central|apac|emea|amer|americas|asia|europe|hq|headquarters|state|province|"
    r"andhra pradesh|assam|bihar|chhattisgarh|gujarat|haryana|himachal pradesh|jharkhand|"
    r"karnataka|kerala|madhya pradesh|maharashtra|odisha|punjab|rajasthan|tamil nadu|tamilnadu|"
    r"telangana|uttar pradesh|uttarakhand|west bengal|california|texas|virginia|maryland|ontario|"
    r"illinois|florida|colorado|massachusetts|new jersey|north carolina)\b|\d",
    re.I,
)
_MODE_WORDS: Final = re.compile(
    r"\b(?:fully |100% )?(?:remote|hybrid|on-?site)\b(?: (?:in|from|within))?", re.I
)


_REMOTE_IN: Final = re.compile(r"\bremote (?:in|within|from) (?:the )?$", re.I)


def _places(text: str, cities: Cities) -> list[dict[str, str | None]]:
    """Known places in a location text, such as "Bengaluru, India; Remote - US"."""
    found: list[tuple[str | None, str | None]] = []
    whole: set[str | None] = set()  # countries offered as such, beside any city in them
    for part in re.split(r"[;|•\n]|\bor\b", text):
        mentions = cities.find(part)
        named = [mention.place for mention in mentions]
        whole |= {
            mention.place.country
            for mention in mentions
            if not mention.place.city and _REMOTE_IN.search(part[: mention.start])
        }
        if not named:  # short names such as "US" count only when they stand alone
            alone = cities.resolve(_MODE_WORDS.sub("", part).strip(" ,-–—/()"))
            named = [alone] if alone else []
        known: list[tuple[str | None, str | None]] = [
            (place.country, place.city) for place in named if place.city
        ]
        countries = list(dict.fromkeys(place.country for place in named if not place.city))
        if not known and len(countries) == 1:
            first = re.split(r",| [-–—] |\(", part)[0].strip()
            is_city = "," in part and not cities.find(first) and not _NO_CITY.search(first)
            known = [
                (
                    countries[0],
                    first if is_city and re.fullmatch(r"[^\W\d_][\w .'’-]{2,40}", first) else None,
                )
            ]
        elif len(known) == 1 and len(countries) == 1 and known[0][0] != countries[0]:
            known = [(countries[0], known[0][1])]  # London, Canada
        else:
            inside = {country for country, _ in known}
            known += [(c, None) for c in countries if c not in inside or c in whole]
        found += known
    kept = dict.fromkeys(found)
    return [{"country": country, "city": city} for country, city in kept]


_PLACE_LABEL: Final = re.compile(
    r"\b(?:job |work |office |base )?locations?\s?[:–—-]\s?(?P<where>[^\n]{2,120})", re.I
)
_PLACE_SAID: Final = re.compile(
    r"\b(?:based (?:in|out of|at)|located in|(?:role|position|job) is in|join us in|"
    r"(?:in|from|at) our)\s(?P<where>[^\n.;]{2,60})",
    re.I,
)


# --------------------------------------------------------------------------------------
# Work mode, employment type, role family
# --------------------------------------------------------------------------------------

_DAYS: Final[Mapping[str, int]] = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
_OFFICE_DAYS: Final = re.compile(
    r"\b(?P<days>[1-6]|one|two|three|four|five|six)(?:\s?(?:-|–|to)\s?[1-6])?\+?\s(?:full\s)?days?\s?"
    r"(?:(?:a|per|each|every|/)\s?week\s)?(?:[\w-]+\s){0,3}?(?:in(?:-| the | our | )(?:\w+ )?office|"
    r"from (?:the |our )?(?:\w+ )?office|on-?site|in person|wfo)",
    re.I,
)
_OFFICE_THEN_DAYS: Final = re.compile(
    r"\b(?:from|in|at) (?:the |our )?(?:[\w-]+ )?office (?:for )?(?:at least |a minimum of )?"
    r"(?P<days>[1-6]|one|two|three|four|five|six) days?\s?(?:(?:a|per|each|every|/)\s?week)\b",
    re.I,
)
_JOB: Final = r"(?:role|position|job|opportunity|opening|internship)"
# A hybrid of two crafts, a hybrid cloud or a hybrid model of search says nothing about the job.
_HYBRID: Final = re.compile(
    r"\bhybrid(?:\s?\([^)\n]{2,40}\)|\s[-–—]\s\w+)?,?\s(?:remote |flexible |on-?site )?"
    r"(?:(?:role|position|job|opportunity|opening|internship)\b(?!\s(?:of|between|combining|blending|spanning|that))|"
    r"(?:work(?:ing|place)?|workweek|schedule|office|capacity|basis|mode)\b(?!\s?(?:loads?|flows?)))|"
    rf"\b(?:{_JOB}|this|work|team|we|you) (?:is|are|will be|can be) (?:a |fully )?hybrid"
    r"(?=\s*(?:$|[.,;:(–—-]|(?:with|and|in|from|based|requiring|where)\b))|"
    r"#\s?(?:LI\s?-\s?)?hybrid\b",
    re.I | re.M,
)
_HYBRID_MODEL: Final = re.compile(r"\bhybrid model\b", re.I)
_ABOUT_WORK: Final = re.compile(
    r"\b(?:office|remote(?:ly)?|home|days|relocate|based (?:in|out))\b", re.I
)
_LINK: Final = re.compile(
    r"\b(?:learn|read|find out|see|click)\b.{0,12}\b(?:more|about|here)\b", re.I
)
_LISTED: Final = re.compile(
    r"(?:^|[|•·,;:(\[/–—-])\s*(?P<mode>hybrid|remote|on-?site|in[- ]office)\s*(?=$|[|•·,;:)\]/.–—-])",
    re.I,
)
"""A mode that stands alone between marks, as in "Pune | Hybrid" or "Engineer (Remote)"."""
_TECHNICAL: Final = re.compile(
    r"\b(?:cloud|infrastructure|architectures?|aws|azure|gcp|identity|networks?|search|pricing|access)\b",
    re.I,
)


_DENIED: Final = re.compile(
    r"(?:\b(?:not|no|never|nor|without|cannot|isn['’]?t|aren['’]?t|don['’]?t|doesn['’]?t|won['’]?t)\b"
    r"(?: (?!but\b|just\b|only\b)[\w-]+,?){0,4} ?|\bnon[- ])$",
    re.I,
)
_LIMITED_BEFORE: Final = re.compile(
    r"\b(?:occasional(?:ly)?|sometimes|(?:days?|weeks?|months?)(?: (?:a|per|each|every) (?:week|month|"
    r"quarter|year))?(?: of)?)\s$",
    re.I,
)
_LIMITED_AFTER: Final = re.compile(
    r"\s(?:(?:for|up to|on|a|an?|maximum|about) ){0,3}(?:(?:\d{1,3}|one|two|three|four|five|six|a few|some) "
    r"(?:\w+ )?(?:days?|weeks?|months?)|occasional(?:ly)?|sometimes|when (?:needed|required)|"
    r"as needed|once (?:a|per)|from time to time)\b",
    re.I,
)


def _first(pattern: re.Pattern[str], text: str, limited: bool = False) -> re.Match[str] | None:
    """The first match that is not denied and, for `limited`, not for some days or weeks only."""
    for match in pattern.finditer(text):
        line = text.rfind("\n", 0, match.start()) + 1
        before = text[max(line, match.start() - 60) : match.start()]
        if _DENIED.search(re.split(r"[.!?;:]", before)[-1]):
            continue
        if limited and (_LIMITED_BEFORE.search(before) or _LIMITED_AFTER.match(text, match.end())):
            continue
        return match
    return None


def _hybrid(text: str) -> Span | None:
    """The first words that call the job, or how people work here, hybrid."""
    for start, end in sentences(text):
        sentence = text[start:end]
        if ("ybrid" not in sentence and "YBRID" not in sentence) or _LINK.search(sentence):
            continue
        match = (
            _first(_HYBRID, sentence)
            or re.search(r"(?i)\(hybrid model\)", sentence)
            or (_first(_HYBRID_MODEL, sentence) if _ABOUT_WORK.search(sentence) else None)
        )
        if match:
            return start + match.start(), start + match.end()
    return None


def _listed_mode(line: str) -> str | None:
    """The one mode that stands alone in a title or a short line."""
    if len(line.split()) > 10 or _TECHNICAL.search(line):
        return None
    named = {re.sub(r"\W", "", match["mode"]).lower() for match in _LISTED.finditer(line)}
    named = {"onsite" if name == "inoffice" else name for name in named}
    mode = _bare_mode(line)  # None if the line names more than one
    return mode if mode in named and not re.search(r"(?i)office[- ]based", line) else None


def _title_mode(title: str) -> str | None:
    leads = re.match(
        r"remote (?!sensing|support|access|monitoring|desktop|infrastructure)", title, re.I
    )
    return _listed_mode(title) or ("remote" if leads else None)


_REMOTE: Final = re.compile(
    r"\b(?:fully|100%|completely|entirely|permanent(?:ly)?) remote\b(?!,? or\b)|\bremote[- ]first\b|"
    r"\bremote (?:(?:role|position|job|opportunity|opening|work from|within|in|from|across|only)\b|\()|"
    r"#\s?(?:LI\s?-\s?)?remote\b|\b(?:role|position|job|this) (?:is|can be|will be) (?:fully |100% )?remote\b|"
    r"\bwork(?:ing)? (?:fully )?(?:remotely|from (?:home|anywhere))\b(?! (?:allowance|stipend|setup))|"
    r"\bwfh\b(?! (?:allowance|stipend|setup|budget|support))",
    re.I,
)
_ONSITE: Final = re.compile(
    r"\b(?:role|position|job|this|work) (?:is|will be) (?:fully |100% |an? )?(?:on-?site|in[- ]office|"
    r"in[- ]person|office[- ]based)\b|\b(?:on-?site|in[- ]office|office[- ]based) (?:role|position|job|only)\b|"
    r"#\s?(?:LI\s?-\s?)?on-?site\b|\bwork(?:ing)? from (?:the |our )?office\b|\bwfo\b|\bfully (?:on-?site|in[- ]office)\b|"
    r"\b(?:no|not(?: a)?) remote\b",
    re.I,
)
_MODE_LABEL: Final = re.compile(
    r"\b(?:work(?:ing)?|workplace|job|location)[ -]?(?:mode|model|type|arrangement|setup|style)s?\s?"
    r"[:–—-]\s?(?P<mode>[^\n]{2,60})",
    re.I,
)
_BARE_MODE: Final[Mapping[str, str]] = {"onsite": "onsite", "hybrid": "hybrid", "remote": "remote"}


def _bare_mode(text: str) -> str | None:
    """The one work mode a short label names, such as "On-site" or "Remote - India"."""
    words = {
        re.sub(r"\W", "", m.lower()) for m in re.findall(r"(?i)\bon-?site|hybrid|remote", text)
    }
    words |= (
        {"onsite"} if re.search(r"(?i)\b(?:in[- ]office|work from office|wfo)\b", text) else set()
    )
    return _BARE_MODE.get(words.pop()) if len(words) == 1 else None


_TYPES: Final[Mapping[str, re.Pattern[str]]] = {
    "internship": re.compile(r"\binterns?(?:hip)?\b", re.I),
    "contract": re.compile(
        r"\bcontract(?:or|ual)?\b|\bfixed[- ]term\b|\btemporary\b|\bfreelance\b|\bconsultant basis\b",
        re.I,
    ),
    "part_time": re.compile(r"\bpart[- ]?time\b", re.I),
    "full_time": re.compile(r"\bfull[- ]?time\b|\bpermanent\b|\bon[- ]roll\b", re.I),
}
_TERMS: Final = (
    r"(?:role|position|job|opportunity|opening|employment|engagement|contract|schedule|basis)"
)
_OTHERS_TERMS: Final = re.compile(
    r"\b(?:every|each|all|any|other|most|eligible|benefits?|for|our|support\w*|convert\w*)\W+(?:\w+\W+){0,2}$",
    re.I,
)
"""Words before "full-time" that make it about staff in general and not about this job."""


def _of_this_job(kind: str) -> re.Pattern[str]:
    """ "a full-time position", "this role is full-time", "join us full-time", or a line of its own."""
    return re.compile(
        rf"(?P<noun>\b{kind}\b(?:,?\s(?!and\b|or\b)[\w-]+){{0,3}}?\s{_TERMS}\b)|"
        rf"\b(?:{_JOB}|this|it) (?:is|will be) (?:an? )?{kind}\b(?=\s*(?:$|[.,;:(]|and\b|with\b|in\b|based\b))|"
        rf"\b(?:you|you['’]ll|you will|candidates? (?:must|will|should)|us|team) (?:(?:be|join|work|working) )?"
        rf"(?:us )?(?:on an? )?{kind}\b(?=\s*(?:$|[.,;:(]|and\b|with\b|in\b|from\b|for\b|building\b))|"
        rf"^\W*{kind}\W*(?:$|[|•·,;/(–—-])",
        re.I | re.M,
    )


_FULL, _PART_TIME = r"full[- ]?time", r"part[- ]?time"
_EITHER: Final = re.compile(
    rf"\b(?:{_FULL} (?:or|/) {_PART_TIME}|{_PART_TIME} (?:or|/) {_FULL})\b", re.I
)
_TYPE_SAID: Final[Mapping[str, re.Pattern[str]]] = {
    "internship": re.compile(
        r"\b(?:this|\d+[- ]months?|(?:one|two|three|four|six)[- ]months?) internship\b|"
        r"\binternship (?:duration|role|position|opportunity)\b|"
        r"\b(?:join\w*|work|working|you|hired|us|team) (?:\w+ )?as an? (?:\w+ )?intern\b",
        re.I,
    ),
    "contract": re.compile(
        r"\bon (?:a )?contract(?= (?:for|with us|until)\b|\s*(?:$|[.,;:)]))|"
        r"\b(?:contract(?:ual)? (?:role|position|basis|job|to[- ]hire)|"
        r"contract[- ]to[- ]hire|fixed[- ]term (?:role|position|contract|basis)|"
        r"\d+[- ]months? contract|freelance (?:role|position|basis))\b",
        re.I | re.M,
    ),
    "part_time": _of_this_job(_PART_TIME),
    "full_time": _of_this_job(_FULL),
}
_PERMANENT: Final = re.compile(r"\bpermanent (?:role|position|job|opportunity|contract)\b", re.I)


def _said(name: str, text: str) -> Span | None:
    """The first words that give this job's terms, not those of staff in general."""
    if name == "full_time" and (fixed := _PERMANENT.search(text)):
        return fixed.span()
    for match in _TYPE_SAID[name].finditer(text):
        general = name in ("full_time", "part_time") and match["noun"]
        line = text.rfind("\n", 0, match.start()) + 1
        before = text[max(line, match.start() - 60) : match.start()]
        if not (general and _OTHERS_TERMS.search(before)) or re.search(r"\bthis\W*$", before, re.I):
            return match.span()
    either = _EITHER.search(text) if name in ("full_time", "part_time") else None
    return either.span() if either else None


_TITLE_CONTRACT: Final = re.compile(
    r"(?:^|[(\[|,–—-])\s*(?:\d+[- ]months?\s)?contract(?:or|ual)?\s*(?:$|[)\]|,–—-])|"
    r"\bcontract(?:ual)? (?:role|position|basis|to[- ]hire)\b|\bon contract\b|\bfixed[- ]term\b|"
    r"\btemporary\b|\bfreelance\b",
    re.I,
)
_TITLE_INTERN: Final = re.compile(
    r"\bintern\b|\binternship\b(?! (?:program(?:me)?|coordinator|manager|lead))", re.I
)


def _title_types(title: str) -> list[str]:
    """Types a title gives. "Contract Manager" and "Internship Program Manager" give none."""
    found = _types(title)
    ruled = {"contract": _TITLE_CONTRACT, "internship": _TITLE_INTERN}
    return [name for name in found if name not in ruled or ruled[name].search(title)]


_TYPE_LABEL: Final = re.compile(
    r"\b(?:employment|job|contract|position|engagement)[ -]?(?:type|status|nature)\s?[:–—-]\s?"
    r"(?P<type>[^\n]{2,60})",
    re.I,
)


def _types(text: str) -> list[str]:
    """Employment types named by a short label. "Full-time contract" is a contract."""
    found = [name for name, pattern in _TYPES.items() if pattern.search(text)]
    return (
        found[:1]
        if found[1:] == ["full_time"] and found[0] in ("contract", "internship")
        else found
    )


_TITLE_LINE: Final = re.compile(
    r"^(?:job title|title|role|position|designation)\s?[:–—-]\s?(?P<title>[^\n]{2,120})$",
    re.I | re.M,
)


# --------------------------------------------------------------------------------------
# The rules reader
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RulesReader:
    cities: Cities
    skills: SkillNames
    families: TitleFamilies

    @classmethod
    def load(cls, data: Path) -> Self:
        """From the folder with `cities.yaml`, `skills.yaml` and `title_families.yaml`."""
        names = yaml.safe_load((data / "skills.yaml").read_text("utf-8"))
        families = TitleFamilies.load(data / "title_families.yaml")
        return cls(Cities.load(data / "cities.yaml"), SkillNames(names), families)

    def read(self, text: str, title: str = "", location: str = "") -> dict[FieldName, FieldRead]:
        """All seven fields. `text` is canonical text; `title` and `location` are the listing's."""
        named = self.skills.top(f"{title}\n{text}")
        return {
            "location": self._location(text, location),
            "work_mode": self._work_mode(text, title, location),
            "experience_years": self._experience(text, title),
            "pay": self._pay(text),
            "employment_type": self._employment_type(text, title),
            "role_family": self._role_family(text, title),
            "skills": FieldRead(named, "stated") if named else NOT_STATED,
        }

    def read_pasted(self, raw: str) -> tuple[str, dict[FieldName, FieldRead]]:
        """Text from a visitor, which may be anything: its canonical text and what it states."""
        text = canonical_text(raw)
        return text, self.read(text)

    # A model may name a city or a skill in another way. These two make readers comparable.

    def tidy(self, name: str, value: Any) -> Any:
        """A value with the usual names of cities, countries and skills."""
        if value is None:
            return None
        if name == "skills":
            return self.skills.tidy(value)[:MAX_SKILLS] or None
        if name == "location":
            places = [self._tidy_place(place) for place in value]
            return [place for n, place in enumerate(places) if place not in places[:n]]
        return value

    def _tidy_place(self, place: Mapping[str, str | None]) -> dict[str, str | None]:
        country, city = place["country"], place["city"]
        land = self.cities.resolve(country) if country else None
        if land and land.city is None:
            country = land.country
        elif land and city is None:
            return {"country": land.country, "city": land.city}
        known = self.cities.resolve(city) if city else None
        if known and country in (None, known.country):
            return {"country": known.country, "city": known.city}
        return {"country": country, "city": city}

    def agree(self, one: ReaderField, other: ReaderField) -> bool:
        return same_reading(one.name, read_of(one), read_of(other))

    def in_both(self, one: ReaderField, other: ReaderField) -> ReaderField:
        """The first of two readings that agree. Of two lists of skills, the names in both."""
        if one.name != "skills" or one.value is None:
            return one
        theirs = set(other.row()["value"])
        both = [name for name in one.row()["value"] if name in theirs]
        return ReaderField.model_validate({**one.row(), "value": both})

    # --- one method per field ---------------------------------------------------------

    def _location(self, text: str, location: str) -> FieldRead:
        places = _places(location, self.cities)
        if places:
            return FieldRead(places, "stated", None, "location")
        for pattern in (
            _PLACE_LABEL,
            _PLACE_SAID,
        ):  # a label says more than a sentence about a team
            for match in pattern.finditer(text):
                places = _places(match["where"], self.cities)
                if places:
                    return _quoted(text, match.span(), places)
        for n, line in enumerate(re.finditer(r"[^\n]+", text)):  # a listing's head: title, place
            if n >= 5:
                break
            places = _places(line[0], self.cities) if len(line[0]) <= 80 else []
            if places:
                return _quoted(text, line.span(), places)
        return NOT_STATED

    def _work_mode(self, text: str, title: str, location: str) -> FieldRead:
        for mode, field in ((_bare_mode(location), "location"), (_title_mode(title), "title")):
            if mode:
                return FieldRead(mode, "stated", None, field)
        for label in _MODE_LABEL.finditer(text):
            mode = _bare_mode(label["mode"])
            if mode:
                return _quoted(text, label.span(), mode)
        days = _OFFICE_DAYS.search(text) or _OFFICE_THEN_DAYS.search(text)
        if days:
            word = days["days"].lower()
            count = _DAYS.get(word) or int(word)
            return _quoted(text, days.span(), "onsite" if count >= 5 else "hybrid")
        hybrid = _hybrid(text)
        if hybrid:
            return _quoted(text, hybrid, "hybrid")
        for line in re.finditer(r"[^\n]+", text):
            listed = _listed_mode(line[0]) if len(line[0]) <= 120 else None
            if listed:
                return _quoted(text, line.span(), listed)
        remote, onsite = _first(_REMOTE, text, limited=True), _first(_ONSITE, text)
        if onsite and remote and "remote" not in onsite[0].lower():
            return _quoted(text, remote.span(), None, "ambiguous")
        if onsite:
            return _quoted(text, onsite.span(), "onsite")
        return _quoted(text, remote.span(), "remote") if remote else NOT_STATED

    def _experience(self, text: str, title: str) -> FieldRead:
        asked = read_years(text, self.skills.find)
        if asked is None or asked.value.scope == "skill":
            in_title = read_years(f"Experience: {title}", self.skills.find) if title else None
            if in_title and in_title.value.scope == "overall":
                return FieldRead(in_title.value.row(), "stated", None, "title")
        if asked is None:
            return NOT_STATED
        return FieldRead(asked.value.row(), "stated", find_quote(text, asked.quote))

    def _pay(self, text: str) -> FieldRead:
        found = read_pay(text)
        if not found:
            return NOT_STATED
        ref = find_quote(text, found[0].quote)
        if len(found) > 1:
            return FieldRead(None, "ambiguous", ref)
        return FieldRead(found[0].value.row(), "stated", ref)

    def _employment_type(self, text: str, title: str) -> FieldRead:
        named = _title_types(title)
        if len(named) == 1:
            return FieldRead(named[0], "stated", None, "title")
        for label in _TYPE_LABEL.finditer(text):
            named = _types(label["type"])
            if len(named) == 1:
                return _quoted(text, label.span(), named[0])
        said = [(name, span) for name in _TYPE_SAID if (span := _said(name, text))]
        if not said:
            return NOT_STATED
        if len(said) == 1:
            return _quoted(text, said[0][1], said[0][0])
        return _quoted(text, said[0][1], None, "ambiguous")

    def _role_family(self, text: str, title: str) -> FieldRead:
        if title.strip():
            return FieldRead(self.families.family(title), "stated", None, "title")
        labelled = _TITLE_LINE.search(text)
        if labelled:
            return _quoted(text, labelled.span(), self.families.family(labelled["title"]))
        first = re.match(r"[^\n]+", text)
        if first and len(first[0].split()) <= 12:
            family = self.families.family(first[0])
            if family != "other":  # the first line may be no title at all
                return _quoted(text, first.span(), family)
        return NOT_STATED


def _quoted(text: str, core: Span, value: Any, state: State = "stated") -> FieldRead:
    """A reading with the words around `core` as its source. Without a quote nothing is stated."""
    around = next((s for s in sentences(text) if s[0] <= core[0] < s[1]), core)
    core = (core[0], min(core[1], around[1]))
    quote = quote_around(text, core, around) or quote_around(text, (core[0], core[0] + 1), around)
    ref = find_quote(text, quote) if quote else None
    return FieldRead(value, state, ref) if ref else NOT_STATED


# --------------------------------------------------------------------------------------
# Structured ATS fields
# --------------------------------------------------------------------------------------

_TYPE_FIELDS: Final = ("Employment Type", "Time Type")


def ats_fields(structured: Mapping[str, Any], cities: Cities) -> dict[FieldName, FieldRead]:
    """What the ATS itself states, each with the name of its field. Other fields are absent.

    `isRemote` is never read: Ashby also sets it for hybrid jobs.
    """
    found: dict[FieldName, FieldRead] = {}

    def add(name: FieldName, value: Any, field: str) -> None:
        if value and name not in found:
            found[name] = FieldRead(value, "stated", None, field)

    add("location", _places(str(structured.get("location_text") or ""), cities), "location")
    workplace = re.sub(r"\W", "", str(structured.get("workplaceType") or "")).lower()
    add("work_mode", _BARE_MODE.get(workplace), "workplaceType")

    categories = structured.get("categories")
    commitment = categories.get("commitment") if isinstance(categories, dict) else None
    named: list[tuple[str, Any]] = [
        (
            "employmentType",
            re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(structured.get("employmentType") or "")),
        ),
        ("categories.commitment", commitment),
    ]
    for entry in structured.get("metadata") or []:
        if isinstance(entry, dict) and entry.get("name") in _TYPE_FIELDS:
            named.append((f"metadata: {entry['name']}", entry.get("value")))
    for field, words in named:
        types = _types(words) if isinstance(words, str) else []
        if len(types) == 1:
            add("employment_type", types[0], field)

    for pay, field in (
        (lever_pay(structured.get("salaryRange")), "salaryRange"),
        (ashby_pay(structured.get("compensation")), "compensation"),
    ):
        add("pay", pay.row() if pay else None, field)
    return found


def to_rows(
    content_hash: str, reader: str, reads: Mapping[FieldName, FieldRead]
) -> list[ReaderField]:
    """Readings in the form of `data/frozen/reader_fields.jsonl`: offsets and hashes, no text."""
    return [
        ReaderField.model_validate(
            {
                "content_hash": content_hash,
                "name": name,
                "reader": reader,
                "value": reads[name].value,
                "state": reads[name].state,
                "quote_ref": reads[name].quote_ref,
                "ats_field": reads[name].ats_field,
                "canary": CANARY_FIELD,
            }
        )
        for name in FIELDS
        if name in reads
    ]


# --------------------------------------------------------------------------------------
# Do two readings say the same?
# --------------------------------------------------------------------------------------


def same_reading(name: str, one: FieldRead, other: FieldRead) -> bool:
    """The same state and, field by field, the same meaning.

    Conditions are compared as present or absent, because each reader words them alone. Two
    lists of skills agree if they share at least half of all the names in them.
    """
    if one.state != other.state:
        return False
    a, b = one.value, other.value
    if a is None or b is None:
        return a is b
    if name == "experience_years":
        return a["scope"] == b["scope"] and _alternatives(a) == _alternatives(b)
    if name == "pay":
        return same_pay(Pay.model_validate(a), Pay.model_validate(b))
    if name == "location":
        return _place_set(a) == _place_set(b)
    if name == "skills":
        return skill_overlap(a, b) >= 0.5
    return bool(a == b)


def _alternatives(value: Mapping[str, Any]) -> set[tuple[Any, Any, bool]]:
    return {(a["min"], a["max"], a["condition"] is not None) for a in value["alternatives"]}


def _place_set(places: Iterable[Mapping[str, Any]]) -> set[tuple[str, str]]:
    return {(_plain(p["country"] or ""), _plain(p["city"] or "")) for p in places}


def skill_overlap(one: Iterable[str], other: Iterable[str]) -> float:
    """Names in both lists as a share of names in either."""
    a, b = set(one), set(other)
    return len(a & b) / len(a | b) if a | b else 1.0


# --------------------------------------------------------------------------------------
# Merge
# --------------------------------------------------------------------------------------


def read_of(row: ReaderField) -> FieldRead:
    return FieldRead(row.row()["value"], row.state, row.quote_ref, row.ats_field)


def _choose(
    name: FieldName, ats: FieldRead | None, rules: FieldRead | None, model: FieldRead | None
) -> FieldRead:
    if ats and ats.state == "stated":
        return ats
    rules_stated = rules is not None and rules.state == "stated"
    if model is None:
        return rules or NOT_STATED
    if (
        name in ("experience_years", "pay")
        and rules
        and rules_stated
        and not _agree(name, rules, model)
    ):
        source = model if model.quote_ref or model.ats_field else rules
        return FieldRead(None, "ambiguous", source.quote_ref, source.ats_field)
    if model.state == "not_stated" and rules:
        return rules
    return model


def _agree(name: FieldName, rules: FieldRead, model: FieldRead) -> bool:
    """Whether a stated value by rules fits the model's reading.

    A skill minimum sets no minimum for the job. So two of them agree, and so do one of them and
    "not stated".
    """
    if name == "experience_years" and rules.value["scope"] == "skill":
        return model.state == "not_stated" or (
            model.state == "stated" and model.value["scope"] == "skill"
        )
    return same_reading(name, rules, model)


def merge(content_hash: str, rows: Iterable[ReaderField], text: str | None) -> list[MergedField]:
    """The one reading that everything else uses, from the `ats`, `rules` and `model` rows.

    With `text` the rows carry their quotes, within the limits for one posting. Without it, in a
    clone that has no posting text, everything but the quotes comes out the same.
    """
    by_reader: dict[tuple[str, str], ReaderField] = {}
    for row in rows:
        if row.content_hash != content_hash:
            raise ValueError("a row belongs to another posting")
        if row.reader != "reference":
            by_reader[row.reader, row.name] = row
    chosen = {}
    for name in FIELDS:
        rows_here = (by_reader.get((reader, name)) for reader in ("ats", "rules", "model"))
        chosen[name] = _choose(name, *(read_of(row) if row else None for row in rows_here))
    spans = {} if text is None else _kept_spans(chosen, text)
    return [
        MergedField.model_validate(
            {
                "name": name,
                "value": read.value,
                "state": read.state,
                "span": spans.get(name),
                "start": read.quote_ref.start if read.quote_ref else None,
                "end": read.quote_ref.end if read.quote_ref else None,
                "span_hash": read.quote_ref.span_hash if read.quote_ref else None,
                "ats_field": read.ats_field,
                "reader": "merged",
                "content_hash": content_hash,
                "canary": CANARY_FIELD,
            }
        )
        for name, read in chosen.items()
    ]


def _kept_spans(chosen: Mapping[FieldName, FieldRead], text: str) -> dict[FieldName, str]:
    """Quotes that may be stored: none overlaps another, and all together stay within the limit."""
    refs = {name: read.quote_ref for name, read in chosen.items() if read.quote_ref}
    spans = {name: text[ref.start : ref.end] for name, ref in refs.items()}
    for name, span in spans.items():
        if _hash(span) != refs[name].span_hash:
            raise ValueError(f"the quote for {name} is not in the text at its place")
    spans = {name: span for name, span in spans.items() if span_problem(span) is None}

    def clash(name: FieldName) -> bool:
        a = refs[name]
        others = (refs[other] for other in spans if other != name)
        return any(
            a.start < b.end and b.start < a.end and (a.start, a.end) != (b.start, b.end)
            for b in others
        )

    for name in DROP_ORDER:
        too_long = sum(len(span.split()) for span in set(spans.values())) > MAX_POSTING_WORDS
        if name in spans and (clash(name) or too_long):
            del spans[name]
    return spans


def _hash(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def span_problems(
    rows: Iterable[MergedField | ReaderField], text_of: Callable[[str], str | None]
) -> list[str]:
    """Every stored quote that does not fit its hash, its limits or, if at hand, the posting."""
    problems = []
    for row in rows:
        where = f"{row.content_hash[:19]} {row.name}"
        if isinstance(row, MergedField):
            words, start, end, digest = row.span, row.start, row.end, row.span_hash
        else:
            ref = row.quote_ref
            words, start, end, digest = (
                (None, ref.start, ref.end, ref.span_hash) if ref else (None, None, None, None)
            )
        if words is not None:
            if _hash(words) != digest:
                problems.append(f"{where}: the hash is not that of the span")
            problem = span_problem(words)
            if problem:
                problems.append(f"{where}: {problem}")
        text = text_of(row.content_hash)
        if text is not None and start is not None and end is not None:
            source = text[start:end]
            if _hash(source) != digest or (words is not None and words != source):
                problems.append(f"{where}: the posting says something else there")
        if (
            row.state == "stated"
            and row.name != "skills"
            and not (row.ats_field or start is not None)
        ):
            problems.append(f"{where}: stated with no source")
    return problems
