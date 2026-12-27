"""The rules reader for typed messages. No model, no network, no clock.

It reads city, work mode, willingness to move, pay, employment type and years of experience.
Whatever it cannot place it returns word for word in `not_understood`, so that nothing a person
typed disappears without a trace. The one exception is a private reason, which is dropped and
reported only as `reason_dropped`.

How it works: a message is cut into clauses. In each clause the things it knows (a city, "remote",
"18 LPA") are found first, and then the words around them say what is meant.
"""

# Curly apostrophes are straightened below, so they appear in one place.
# ruff: noqa: RUF001

from __future__ import annotations

import calendar
import datetime as dt
import re
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass, field, replace
from typing import Final, Literal, cast

from morning_read.prefs.private import has_reason, is_private, limit_quote, parts, reasons, trim
from morning_read.schemas import MAX_SPAN_CHARS, PrefEvent, PrefName, PrefOp, PrefValue, Strength
from morning_read.text import Cities, span_problem

Span = tuple[int, int]
MAX_MESSAGE: Final = 2000
NOT_ALL_READ: Final = "only the first 2,000 characters were read"
"""Stands last in `not_understood` when a message was cut. It is not a quote."""
"""Characters read. What follows is reported as not understood."""
MAX_CLAUSE: Final = 300
"""Nobody states a limit in a longer clause. It is quoted, not read."""


@dataclass(frozen=True)
class Reading:
    """What a reader found in one message or conversation."""

    events: tuple[PrefEvent, ...]
    """`active` for a clear statement, `pending` for a possible one. Ids are provisional."""
    not_understood: tuple[str, ...]
    reason_dropped: bool


@dataclass(frozen=True)
class Found:
    name: PrefName
    op: PrefOp
    value: PrefValue | None
    strength: Strength
    certain: bool
    core: Span
    until: str | None = None


@dataclass
class Clause:
    """One clause: its place in the message, its text in lower case, and what was used of it."""

    start: int
    text: str
    low: str
    found: list[Found] = field(default_factory=list)
    used: list[Span] = field(default_factory=list)
    typed: bool = True
    """False for a turn of a conversation. See `prefs.private.reasons`."""
    refused: bool = False
    """Understood too little to act on: the whole clause is quoted as not understood."""

    def search(self, pattern: str) -> re.Match[str] | None:
        return re.search(pattern, self.low)

    def add(
        self,
        name: PrefName,
        op: PrefOp,
        value: PrefValue | None,
        strength: Strength,
        core: Span,
        used: Span,
        certain: bool = True,
    ) -> None:
        self.found.append(Found(name, op, value, strength, certain, core))
        self.used.append(used)


# --------------------------------------------------------------------------------------
# Words
# --------------------------------------------------------------------------------------

# "for now", "back in": the person may not mean it to last, so it is only a possible change.
TENTATIVE: Final = (
    r"\b(?:for now|for the time being|for the moment|for a (?:while|bit|few \w+|couple of \w+|\w+)"
    r"|for (?:some|the next|another|\w+|\d+)(?: \w+)? (?:time|days?|weeks?|months?)|for some time"
    r"|these days|temporar\w+|at the moment|currently|right now|as of now|at present|presently"
    r"|short[- ]term|in the meantime|meanwhile|this (?:week|month|year)|until \w+(?: \w+)?"
    r"|till \w+(?: \w+)?|might|maybe|perhaps|possibly|probably|may (?:be|have|need|move|shift|go)"
    r"|not sure|thinking (?:of|about)|considering|consider|considered|toying with|ideally"
    r"|someday|one day|eventually|next (?:week|month|year)|soon|planning to|plan to|hoping to"
    r"|back (?:in|to|at|home)|came back|come back|gone back|go back|went back|going back"
    r"|(?:came|come|gone|go|moved|moving|went|shifted) home|moved back|moving back)\b"
)
SCOPED: Final = (
    r"\b(?:unless|except|only if|if|provided|as long as|so long as|depending|depends|apart from"
    r"|only when|when|but only|otherwise|in that case)\b"
)
THIRD_PARTY: Final = (
    r"^\W*(?:of\s+)?(?:my|our|a|an|the|his|her|their|some|one of my)\s+(?:\w+\s+)?(?:friends?|colleagues?|"
    r"manager|boss|team|company|employer|neighbours?|flatmates?|roommates?|landlord|batchmates?|"
    r"recruiter|cousins?|brothers?|sisters?|uncles?|aunts?|wife|husband|partner|parents|father|"
    r"mother|dad|mum|mom|son|daughter|kids|family|in-laws)\b(?!.*\b(?:i|me|i'm|i've)\b)"
)
PAST: Final = (
    r"\b(?:worked|studied|graduated|college|university|school|born|grew up|raised|previously|"
    r"previous|formerly|used to|was|were|last job|first job|old job|ex-\w+|originally|from there|"
    r"interned|did|completed|finished|had|during)\b"
)
NOT: Final = (
    r"(?:not|no|never|avoid|avoiding|cannot|can't|won't|don't|doesn't|didn't|isn't|aren't|"
    r"wouldn't|couldn't|without|nothing in|anything but|anywhere but|rule out|ruling out|skip|"
    r"stop|refuse|exclude|drop|neither|nor|hate|dislike)"
)
FINE_AFTER_ALL: Final = (
    r"\b(?:don't mind|do not mind|wouldn't mind|no (?:problem|issues?|objections?) (?:with|to|in)|"
    r"no (?:problem|issues?)|(?:no|not) more than|not against|not opposed to|not averse to|nothing against|not only|"
    r"not just|can't wait to)\b"
)
OPEN: Final = (
    r"(?:open|happy|willing|ready|fine|ok|okay|comfortable|glad|keen|cool|prepared|flexible|can|"
    r"could|would|also|even|including|include|add|mind|problem|issues?|against|opposed|averse|"
    r"works?|able|take|accept|do|consider|try|up for|yes to|love|only|just|plus)"
)
WANT: Final = (
    r"(?:want|need|looking|look|seeking|prefer|like|switch|change|searching|interested|after|"
    r"show|find|send|get|give|keep|stick|make it|set|update|choose|require|insist|expect|go)"
)
GOOD: Final = (
    r"(?:fine|ok|okay|good|great|works?|work|possible|alright|all right|acceptable|doable|too|"
    r"as well|also|yes|no problem|no issue|cool|perfect|suits? me|nice|in|welcome|on the table)"
)
SOFT: Final = r"\b(?:prefer\w*|would like|'d like|'d love|would love|ideal|rather|hope)\b"
FROM_NOW: Final = r"\b(?:from now on|going forward|from now|now on|please|instead)\b"

# Words that carry no wish of their own once something else in the clause was understood.
_FILLER: Final = frozenset(
    """a able about actually after again all also although am an and any anymore anyone anything
    anywhere are area around best as at available be because been being bit both but by can city cities
    come coming could current currently day days did do does doing don't done each either else even
    ever exactly far feel few fine first for from full fully get getting give go going gone good got
    great had happy has have having he here hers him his home i i'd i'll i'm i've ideally if in
    include including into is isn't it it's its job jobs just keen keep kind kindly kinds know last
    least less let like list little live living located location locations long look looking lot
    make many may maybe me mean might mind mine moment more most mostly move moved moving mostly much
    must my need needed next no nor not now of off ok okay on once one ones only open opening
    openings opportunities opportunity option options or other others our out over per
    perfectly place places please pls plus position positions possible prefer preferable preferably
    preferred probably quite ready really regular right role roles same say search see seeking
    send set settled shift shifted shifting should show since so some something somewhere soon sort
    state status staying stay still stuff such sure switch than that that's the their them then there
    there's these they thing things think this those though till time to today too type types
    under until up update us use very want wanted wants was way we we're week well were what
    when where whether which while who will willing with within work working works would year years
    yes yet you your interested based put moved relocated relocate relocating reside residing
    comfortable mode setup set-up arrangement style basis company companies employer offer offers
    never always strictly minimum min salary pay ctc package compensation expectation expectations
    expected expecting expect annum annually monthly yearly hand gross fixed total experience exp
    worth nothing below above back returned temporary temporarily present presently considering
    considered consider thinking planning hoping someday eventually months month weeks change changed
    changing add added remove drop dropped mind made fyi note rather instead forward onwards
    india indian anyway office employment contract job's acceptable alright welcome doable suits
    internship internships intern interned worked another two then""".split()  # noqa: SIM905
)
# Small talk. A clause made only of these is not worth quoting back.
_CHAT: Final = frozenset(
    """hi hey hello thanks thank you so much very ok okay yes yeah yep great good nice cool perfect
    morning evening afternoon night bye cheers please sure right well oh ah hmm lol haha wow sorry
    got it that that's all is for now the a an i i'm am and by way everyone there team sir madam
    fyi looks look sounds anyway actually btw also just quick update one more thing no worries""".split()  # noqa: SIM905
)


# --------------------------------------------------------------------------------------
# Clauses
# --------------------------------------------------------------------------------------

_SENTENCE: Final = re.compile(r"(?<=[.!?;\n])(?<!\bRs\.)(?<!\brs\.)(?<!\bapprox\.)\s+|\n+")
_BREAK: Final = re.compile(
    r"\s*,\s*(?:and|but|or|so|as|because|since)?\s+|\s+[-–—]+\s+|\s*;\s*|"
    r"\s+(?:and(?! a half)|(?<!thing )(?<!where )but|so|because|since|as(?= (?:my|our|his|her|their)\b)|although|though|however|while|whereas)\s+|\s*[()]\s*",
    re.I,
)
_LIST_BREAK: Final = re.compile(r"^\s*(?:,|and\b|,\s*and\b|,\s*or\b)\s*$", re.I)
# "Hybrid or remote, any of them is fine", "On-site, though, I don't want that".
_POINTS_BACK: Final = re.compile(
    r"^\W*(?:though\W*$|(?:both|either|each|all|any)(?: one)?(?: of)?(?: (?:it|them|those|these|"
    r"the (?:two|three)|\[pronoun\]))?(?: \w+)? (?:is|are|works?|suits?)\b|i'm (?:\w+ )?(?:open to|"
    r"ok(?:ay)? with|fine with|easy with|happy with) (?:either|both|any|all)\b|"
    r"i (?:don't|do not|won't) (?:want|do) (?:that|it|this|those)\b)"
)
_PREDICATE: Final = re.compile(
    r"\b(?:i'm|i|am|is|are|was|can|can't|could|would|want|need|will|won't|have|no|not|only|open|"
    r"also|prefer|looking|happy|don't|live|living|based|works?|fine|ok|okay|yes|too|never)\b|'s\b"
)


def _straight(text: str) -> str:
    """Lower case with plain apostrophes, the same length as the original."""
    low = "".join(c.lower() if len(c.lower()) == 1 else c for c in text)
    return low.translate(str.maketrans("‘’ʼ`´\u00a0\u202f", "''''' " + " "))


CITY: Final = "\x01"
MODE: Final = "\x02"
KIND: Final = "\x03"
_MODES: Final = (
    ("hybrid", r"\bhybrid\b|\b(?!five|5|six|6|all|every)(?:\w+|\d\s?-\s?\d) days? (?:a|per|in a|each) week (?:in|at|from) "
               r"(?:the |an )?office\b|\b(?!five|5|six|6|all|every)\w+ days? (?:in|at|from) (?:the |an )?office\b|\boffice (?!five|5|all)\w+ days? (?:a|per) week\b"),
    ("remote", r"\b(?:fully[- ]|100% |completely |purely )?remot(?:e|ely)\b|\bwfh\b|"
               r"\bwork(?:ing)?[- ]from[- ]home\b|\bfrom home\b"),
    ("onsite", r"\bon[- ]?site\b|\bin[- ]person\b|\bwfo\b|\bwork(?:ing)?[- ]from[- ](?:the[- ])?"
               r"office\b|\b(?:in[- ]|full[- ]time |from )?(?:the |an )?office(?:[- ]based)?\b"),
)  # fmt: skip
_KINDS: Final = (
    ("full_time", r"\bfull[- ]?time\b|\bpermanent\b"),
    ("internship", r"\binternships?\b|\bintern(?: roles?)?\b"),
    ("contract", r"\bcontract(?:ual|or|ing|s)?\b|\bfreelanc\w+\b"),
    ("part_time", r"\bpart[- ]?time\b"),
)


@dataclass(frozen=True)
class _Marked:
    """A clause with every known thing painted over, so one pattern fits any city or mode."""

    low: str
    items: tuple[tuple[Span, str], ...]


def _paint(low: str, spans: Iterable[tuple[Span, str]], mark: str) -> _Marked:
    items: list[tuple[Span, str]] = []
    for (start, end), value in sorted(spans, key=lambda item: (item[0][0], -item[0][1])):
        if items and start < items[-1][0][1]:
            continue
        items.append(((start, end), value))
        low = low[:start] + mark * (end - start) + low[end:]
    return _Marked(low, tuple(items))


def _words_painted(low: str, table: Iterable[tuple[str, str]], mark: str) -> _Marked:
    spans: list[tuple[Span, str]] = []
    for value, pattern in table:
        for m in re.finditer(pattern, low):
            if not any(a < m.end() and m.start() < b for (a, b), _ in spans):
                spans.append((m.span(), value))
    return _paint(low, spans, mark)


def _kinds_in(low: str, cities: Cities) -> set[str]:
    kinds = {"city"} if cities.find(low) else set()
    if any(re.search(pattern, low) for _, pattern in _MODES):
        kinds.add("mode")
    if any(re.search(pattern, low) for _, pattern in _KINDS):
        kinds.add("kind")
    return kinds


def _clauses(sentence: str, start: int, cities: Cities) -> list[Clause]:
    """Cut a sentence, but keep lists ("Pune, Hyderabad or Mumbai") and trailing words together."""
    low = _straight(sentence)
    parts: list[Span] = []
    at = 0
    joints: list[str] = []
    for m in _BREAK.finditer(low):
        if m.start() > at:
            parts.append((at, m.start()))
            joints.append(m.group())
        at = m.end()
    if at < len(low):
        parts.append((at, len(low)))
    merged: list[Span] = []
    for index, (a, b) in enumerate(parts):
        piece = low[a:b]
        if merged:
            before = low[merged[-1][0] : merged[-1][1]]
            same = _kinds_in(piece, cities) & _kinds_in(before, cities)
            listed = bool(same) and _LIST_BREAK.match(joints[index - 1]) is not None
            both_say = bool(_PREDICATE.search(before) and _PREDICATE.search(piece))
            only_time = not _kinds_in(piece, cities) and _only_marker(piece)
            before_time = not _kinds_in(before, cities) and _only_marker(before)
            points_back = bool(_POINTS_BACK.match(piece)) and bool(_kinds_in(before, cities))
            if (listed and not both_say) or only_time or before_time or points_back:
                merged[-1] = (merged[-1][0], b)
                continue
        merged.append((a, b))
    return [Clause(start + a, sentence[a:b], low[a:b]) for a, b in merged]


def _only_marker(low: str) -> bool:
    rest = re.sub(TENTATIVE, " ", low)
    return rest != low and not [w for w in _tokens(rest) if w not in _FILLER]


def _tokens(low: str) -> list[str]:
    return re.findall(r"[^\W_]+(?:['\-/][^\W_]+)*", low)


# --------------------------------------------------------------------------------------
# What a clause says about a list of known things
# --------------------------------------------------------------------------------------

Sense = tuple[Literal["only", "no", "add", "want", "bare"], Span]


def _sense(low: str, mark: str) -> Sense | None:
    """The part the words around a list play, and the stretch of text that says so."""
    item = rf"{mark}+"
    noun = r"(?:\s+(?:jobs?|roles?|positions?|work|every day)\b)?"
    many = rf"{item}(?:{noun}(?:\s*(?:,|/|&|\bor\b|\band\b)\s*)+(?:(?:an?|the|to|in)\s+)?{item})*"
    gap = rf"\b[^{mark}]{{0,45}}?"
    neutral = re.sub(FINE_AFTER_ALL, lambda m: " " * (len(m.group()) - 4) + "open", low)
    tests: tuple[tuple[Literal["only", "no", "add", "want", "bare"], str], ...] = (
        ("no", rf"\b{NOT}{gap}{many}"),
        ("no", rf"{many}\s*(?:jobs?|roles?|work)?[\s,]*(?:though)?[\s,]*(?:i\s+)?"
               r"\b(?:(?:do|does|did|would|will|could|can) not|don't|doesn't|won't|wouldn't|can't)"
               r" (?:suit|want|work|do|like|take|accept)\b(?: (?:that|it|this|for me|me))?"),
        ("no", rf"\b(?:take|keep|leave|strike|cross)\s+{many}\s+(?:off|out)\b"),
        ("only", rf"{many}\s+(?:is|are)\s+the only\b(?: \w+){{0,5}}"),
        ("no", rf"{many}\s*(?:jobs?|roles?|work)?\s*(?:is|are|'s|would be)?\s*(?:both|all)?\s*"
               r"(?:\bnot\b|\bout\b|\bnever\b|\bno\b(?! (?:problem|issue))|n't|\bdoesn't\b|"
               r"\bdon't\b|\bwon't\b|\bisn't\b)(?: \w+){0,3}"),
        ("only", rf"\b(?:only|strictly|exclusively|purely|nothing but|has to be|must be|just)"
                 rf"\s+(?:\w+\s+){{0,3}}?{many}"),
        ("only", rf"{many}\s+(?:\w+\s+)?(?:only|or nothing)\b"),
        ("add", rf"{many}\s*(?:jobs?|roles?|work)?\s*(?:is|are|'s|would be|would|will|also|sounds?|"
                rf"looks?|be|seems?|both|all|perfectly|totally|absolutely|equally|each|just as|\s)*"
                rf"\b{GOOD}\b"),
        ("add", rf"\bso (?:is|are)\s+{many}"),
        ("add", rf"{many}[\s,]+(?:i'm|both|either|each|all|any)\b[^{mark}]{{0,45}}?"
                rf"\b(?:{GOOD}|either|any|both|all)\b"),
        ("add", rf"\b{OPEN}{gap}{many}"),
        ("want", rf"\b{WANT}{gap}{many}"),
        ("want", rf"{many}(?=.*{FROM_NOW})"),
        ("want", rf"\b(?:jobs?|roles?|work|positions?|openings?)\s+(?:in|at|around)\s+{many}"),
    )  # fmt: skip
    for sense, pattern in tests:
        m = re.search(pattern, neutral)
        if m:
            return sense, m.span()
    m = re.search(many, neutral)
    if m and not [w for w in _tokens(neutral.replace(mark, " ")) if w not in _FILLER]:
        return "bare", m.span()
    return None


_OPS: Final[dict[str, tuple[PrefOp, Strength]]] = {
    "only": ("set", "never"),
    "no": ("remove", "never"),
    "add": ("add", "prefer"),
    "want": ("set", "prefer"),
    "bare": ("set", "prefer"),
}


_MUST: Final = r"\b(?:should|must|has to|have to|want|need|looking for|only)\b"


def _list_wish(clause: Clause, name: PrefName, marked: _Marked, mark: str) -> None:
    if not marked.items:
        return
    said = _sense(marked.low, mark)
    if said is None:
        return
    sense, span = said
    inside = [item for item in marked.items if span[0] <= item[0][0] < span[1]]
    values = sorted({value for _, value in inside})
    others = [item for item in marked.items if item not in inside and item[1] not in values]
    op, strength = _OPS[sense]
    certain = sense != "bare" and not (sense == "want" and re.search(SOFT, clause.low))
    core = (inside[0][0][0], inside[-1][0][1])
    clause.add(name, op, values, strength, core, span, certain)
    if others and sense == "no":  # "remote, not hybrid"
        rest = _paint(marked.low[: span[0]], others, mark)
        if rest.items and rest.items[-1][0][1] <= span[0]:
            first = [item for item in others if item[0][1] <= span[0]]
            here = (first[0][0][0], first[-1][0][1])
            wanted = sorted({v for _, v in first})
            if wanted == ["full_time"] and re.search(_MUST, clause.low[: here[0]]):
                # "It should be a full-time job, no contract work": full-time is all there is.
                clause.found.pop()
                clause.add(name, "set", wanted, "never", here, here)
            else:
                clause.add(name, "add", wanted, "prefer", here, here)


# --------------------------------------------------------------------------------------
# One reader per field
# --------------------------------------------------------------------------------------

_MOVE: Final = r"(?:move|moving|relocat\w+|shift(?:ing)?|(?:change|switch)(?:ing)? cit(?:y|ies))"
_MOVE_TAIL: Final = (
    r"(?:\s+(?:to )?(?:(?:a |any |an)?(?:other|another|different|new)\s+)?cit(?:y|ies)|\s+anywhere"
    r"(?: else)?|\s+elsewhere|\s+out|\s+for (?:work|a job|the right \w+))?"
)
_NO_MOVE: Final = (
    rf"(?:can't|cannot|can not|won't|will not|don't|do not|not|never|no|unable|refuse|rather not|"
    rf"wouldn't|isn't|nor)\s+(?:\w+\s+){{0,3}}?(?:{_MOVE}|leave|leaving|relocation){_MOVE_TAIL}"
    rf"|\bstay(?:ing)? put\b|\b(?:i'm|i am|we're) staying (?:right )?here\b"
    r"|\bnot looking (?:at|in) (?:any )?other cit(?:y|ies)\b"
    r"|\bnothing (?:in|that needs a move to) (?:another|any other|other) cit(?:y|ies)\b"
    r"|\brelocation (?:is |'s )?(?:not|out|a no|impossible|off)\b[\w ]{{0,20}}"
)
_CAN_MOVE: Final = (
    rf"(?:can|could|willing|open|happy|ready|fine|ok|okay|would|able|prepared|up for|glad|like|"
    rf"want|keen|flexible|comfortable|don't mind|considering|consider|might|may|about|yes to)"
    rf"\s+(?:\w+\s+){{0,3}}?{_MOVE}{_MOVE_TAIL}"
    r"|\bpack (?:up|my bags)\b"
    r"|\brelocation (?:is |'s |would be )?(?:also )?(?:fine|ok|okay|possible|works?|no problem|"
    r"not (?:a|an) (?:problem|issue)|welcome|good)\b"
    r"|\banywhere in india\b|\bany city\b|\bany indian city\b"
)
_LIVES: Final = (
    r"\b(?:i'm|i am|we're|now|living|live|based|stay(?:ing)?|reside|residing|settled|home is|"
    r"home city is|city is|located|working|moved|shifted|relocated|moving|shifting|relocating|"
    r"back|returned|returning|came|come|coming|gone|went|going|go|stuck|put up|be|here|home)\b"
    rf"(?:\s+[\w']+){{0,4}}?\s+(?:in|at|to|from|out of|near|around|is)\s+(?:the\s+)?{CITY}+"
    rf"|\b(?:home|home city|city|location)\s*(?:is|:|=)\s*(?:now\s+)?{CITY}+"
)


_CITY_LIST: Final = rf"{CITY}+(?:[\s,/&]*(?:\bor\b|\band\b)?[\s,]*(?:to\s+)?{CITY}+)*"
# "I'd move to Pune" offers a city. "I'm moving to Pune" is a change of home.
_WOULD_MOVE: Final = (
    rf"\b(?:would|could|can|i'd|we'd|open|willing|happy|ready|glad|okay|ok|fine)\b[^{CITY}]{{0,30}}?"
    rf"\b(?:move|moving|shift(?:ing)?|relocat(?:e|ing)|pack(?:ing)? (?:up|my bags))\b"
    rf"\s+(?:\w+\s+)?(?:to|for)\s+{_CITY_LIST}"
)


def _read_city(clause: Clause, cities: Cities) -> None:
    mentions = [m for m in cities.find(clause.text) if m.place.city]
    if not mentions:
        return
    marked = _paint(
        clause.low, [((m.start, m.end), cast(str, m.place.city)) for m in mentions], CITY
    )
    low = marked.low
    tentative = clause.search(TENTATIVE) is not None

    if re.search(rf"\b(?:leave|leaving|(?:out of|from)\s+{CITY})", low) and re.search(
        rf"\b{NOT}\b", low
    ):
        return  # "can't leave Pune" is about moving, and is read there
    if re.search(r"\b(?:any ?more|any longer|no longer)\b", low):
        return
    past = re.search(PAST, low)
    settled = re.search(r"\b(?:moved|shifted|relocated|now|had to|have to|came|went|gone)\b", low)
    if past and not settled and not tentative:
        return
    if re.search(rf"\b(?:from|weather in|trip to|visit\w*|flight to|holiday in)\s+{CITY}", low):
        return

    would = re.search(_WOULD_MOVE, low)
    if would and not re.search(rf"\b{NOT}\b", re.sub(FINE_AFTER_ALL, "open", low)):
        named = [item for item in marked.items if would.start() <= item[0][0] < would.end()]
        core = (named[0][0][0], named[-1][0][1])
        values = sorted({city for _, city in named})
        clause.add("cities_ok", "add", values, "prefer", core, would.span())
        clause.add("relocation", "set", True, "prefer", core, would.span())
        return
    lives = re.search(_LIVES, low)
    offers = re.search(rf"\b(?:{OPEN}|{WANT})\b[^{CITY}]{{0,45}}{CITY}", low)
    refuses = re.search(rf"\b{NOT}\b", re.sub(FINE_AFTER_ALL, "open", low))
    stays = re.search(r"\b(?:be|stay\w*|liv\w+|back|based)\b", low)
    offers_only = offers and not (tentative and stays) and not re.search(r"\bi'm (?:in|at)\b", low)
    if lives and not refuses and (not offers_only or settled):
        span = lives.span()
        _home(clause, marked, span, not tentative)
        return
    said = _sense(low, CITY)
    if said and said[0] not in ("bare",) and not (tentative and stays and said[0] == "want"):
        _list_wish(clause, "cities_ok", marked, CITY)
        if said[0] == "want":  # asking for one city does not withdraw the others
            clause.found[-1] = replace(clause.found[-1], op="add")
        # "Can move to Pune" also says that moving is fine; "Pune is fine" does not.
        moves = re.search(rf"{_MOVE}\b[^{CITY}]{{0,20}}{CITY}", low)
        if moves and said[0] in ("add", "want"):
            clause.add("relocation", "set", True, "prefer", clause.found[-1].core, moves.span())
        return
    if tentative and not refuses:
        _home(clause, marked, marked.items[0][0], False)
    elif said:
        if len(marked.items) == 1:
            _home(clause, marked, said[1], False)
        else:
            values = sorted({city for _, city in marked.items})
            clause.add("cities_ok", "add", values, "prefer", said[1], said[1], False)


def _home(clause: Clause, marked: _Marked, span: Span, certain: bool) -> None:
    core, city = next(item for item in marked.items if item[0][1] > span[0])
    clause.add(
        "home_city",
        "set",
        city,
        "prefer",
        core,
        (min(span[0], core[0]), max(span[1], core[1])),
        certain,
    )


def _read_moving(clause: Clause, cities: Cities) -> None:
    if any(f.name == "relocation" for f in clause.found):
        return
    low = clause.low
    if not re.search(FINE_AFTER_ALL, low) and (no := re.search(_NO_MOVE, low)):
        to_city = any(m.place.city and m.start >= no.end() - 1 for m in cities.find(clause.text))
        leaving = re.search(r"\b(?:leav\w+|from|out of)\b", low)
        if not to_city or leaving:
            clause.add(
                "relocation",
                "set",
                False,
                "never",
                no.span(),
                (no.start(), len(low) if leaving else no.end()),
            )
        return
    if yes := re.search(_CAN_MOVE, low):
        clause.add("relocation", "set", True, "prefer", yes.span(), yes.span())


_NUMBER_WORDS: Final = {
    word: number
    for number, word in enumerate(
        [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
            "thirteen",
            "fourteen",
            "fifteen",
            "sixteen",
            "seventeen",
            "eighteen",
            "nineteen",
            "twenty",
        ]
    )
} | {"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80}
_TENS: Final = "twenty|thirty|forty|fifty|sixty|seventy|eighty"
_WORD_NUMBER: Final = rf"(?:(?:{_TENS})[- ](?:one|two|three|four|five|six|seven|eight|nine)|{'|'.join(sorted(_NUMBER_WORDS, key=len, reverse=True))})"
_AMOUNT: Final = rf"(?:\d[\d,]*(?:\.\d+)?|\b{_WORD_NUMBER}\b(?: and a half\b)?|\bone and a half\b)"
_PAY: Final = re.compile(
    rf"(?P<rupee>₹|\brs\.?|\binr\b)?\s*(?P<low>{_AMOUNT})"
    rf"(?:\s*(?:-|–|to)\s*(?:₹|rs\.?\s*)?(?P<high>{_AMOUNT}))?\s*\+?\s*"
    r"(?P<unit>lpa\b|lakhs?\b|lacs?\b|l\b|cr\b|crores?\b|k\b|thousand\b)?\+?"
    r"(?P<period>\s*(?:/|\ban?\b|\bper\b|\bevery\b)?\s*(?:lpa\b|p\.?a\b\.?|annum\b|annually\b|"
    r"years?\b|yr\b|months?\b|monthly\b|pm\b|p\.m\.))?"
)


def number(text: str) -> float:
    text = text.strip().replace(",", "")
    if text.endswith(" and a half"):
        return number(text.removesuffix(" and a half")) + 0.5
    if text[:1].isdigit():
        return float(text)
    return float(sum(_NUMBER_WORDS[part] for part in re.split(r"[- ]", text)))


def _lakh_a_year(m: re.Match[str]) -> tuple[float, bool] | None:
    """The lower figure as INR lakh a year, and whether the period was said."""
    amount, unit = number(m["low"]), m["unit"] or ""
    period = (m["period"] or "").strip(" /.")
    monthly = "month" in period or period.replace(".", "") == "pm"
    if unit.startswith("cr"):
        lakh = amount * 100
    elif unit in ("k", "thousand"):
        lakh = amount / 100
    elif unit:
        lakh = amount
    elif m["rupee"] or amount >= 10_000:
        lakh = amount / 100_000
    else:
        return None
    if monthly:
        lakh *= 12
    lakh = round(lakh, 2)
    clear = bool(period) or unit == "lpa" or lakh >= 3
    return (lakh, clear) if 0 < lakh <= 1000 else None


_ANY_PAY: Final = (
    r"\b(?:no (?:minimum|floor)(?: pay| salary)?|(?:pay|salary|money) (?:doesn't|does not) "
    r"matter|any (?:pay|salary) (?:is|works)(?: \w+)?)\b"
)
_CHANGE_PAY: Final = (
    r"\b(?:add|raise|raising|increas\w+|lower(?:ing)?(?! than)|reduc\w+|cut|decreas\w+|bump\w*|bring|drop|up|"
    r"hike|push|go up|go down|come down)\b"
)
_ABOVE: Final = r"(?:above|over|beyond|past|exceed\w*|(?:more|higher|greater) than)"
_BELOW: Final = r"(?:below|under|(?:less|lower) than)"
_NONE: Final = r"\b(?:\w+n't|not|no|never|cannot|nothing|without)\b"


def _no_floor(low: str, figure: re.Match[str]) -> bool:
    """Whether a figure is a step ("by 5 lakh"), a ceiling ("won't go above") or a floor given up
    ("could go lower than"). None of them says what the least pay is."""
    begin = figure.start() + len(figure.group()) - len(figure.group().lstrip())
    before, after = low[:begin].rstrip(), low[figure.end() :]
    if re.search(
        r"\b(?:by|another|extra|additional)(?: (?:about|around|roughly|at least))?$", before
    ):
        return True
    if re.match(r"\s*(?:more|less|higher|lower|extra|on top|additional)\b", after):
        return True
    if change := re.search(_CHANGE_PAY, before):
        rest = before[change.end() :]
        if figure["high"] or not re.search(r"\b(?:to|at)\b|[:=]", rest):
            return True
    if figure["high"] and re.search(r"\b(?:chang\w+|mov\w+|tak\w+|switch\w*)\b.*\bfrom$", before):
        return True
    near = r"(?: (?:about|around|even|a|the|say))*$"
    if re.search(rf"{_NONE}[^.]*\b{_ABOVE}{near}", before):
        return True
    neutral = re.sub(FINE_AFTER_ALL, "open", before)
    gives_way = (
        r"\b(?:can|could|would|i'd|may|might|will|willing|happy|ok|okay|fine|open|ready|go|going)\b"
    )
    return bool(
        re.search(rf"{gives_way}[^.]*\b{_BELOW}{near}", neutral) and not re.search(_NONE, neutral)
    )


def _read_pay(clause: Clause) -> None:
    low = clause.low
    if drop := re.search(_ANY_PAY, low):
        clause.add("pay_floor_lpa", "remove", None, "prefer", drop.span(), drop.span())
        return
    if re.search(r"\$|€|£|\busd\b|\beur\b|\bdollars?\b", low):
        return
    figures = [(m, value) for m in _PAY.finditer(low) if (value := _lakh_a_year(m))]
    if not figures:
        return
    # What someone earns now, or a ceiling, is not the least they would take.
    if re.search(
        r"\b(?:current(?:ly)?|present|(?:i|we) (?:now )?(?:make|earn|get|draw)|i\'m (?:at|on)|making|earning|drawing|paid|"
        r"up to|upto|said|told|earlier|at most|maximum|max|hike|bonus|joining|esops?|stock)\b",
        low,
    ) and not re.search(r"\b(?:at least|minimum|below|less than|under|floor|expect\w*)\b", low):
        return
    if any(_no_floor(low, m) for m, _ in figures):
        clause.refused = True
        return
    m, (lakh, clear) = figures[-1]
    hard = re.search(
        r"\b(?:at least|minimum|min|not? (?:below|under|less)|n't|nothing (?:below|under|less)|"
        r"no less than|won't|never|floor|cannot|must|or more|or above|upwards|above|over|"
        r"more than|and above|not go)\b|\+",
        low,
    )
    wish = re.search(
        r"\b(?:want|need|mean|meant|expect\w*|looking|ask\w*|like|hop\w+|around|about|target\w*|aim\w*|"
        r"salary|pay|ctc|package|compensation|make it|raise|lower|set|change|"
        r"accept|take|settle|ok|okay|fine|works?)\b",
        low,
    )
    unsure = re.search(r"\b(?:around|about|roughly|approx\w*|hop\w+|like)\b", low) and not hard
    certain = clear and bool(hard or wish) and not (unsure and not wish)
    clause.add(
        "pay_floor_lpa", "set", lakh, "never" if hard else "prefer", m.span(), m.span(), certain
    )
    for other, _ in figures[:-1]:  # "from 18 to 22 LPA", "not 18 but 22"
        clause.used.append(other.span())
    for words in (hard, wish):
        if words:
            clause.used.append(words.span())


# --------------------------------------------------------------------------------------
# Experience
# --------------------------------------------------------------------------------------

_MONTHS: Final = {name.lower(): n for n, name in enumerate(calendar.month_abbr) if name} | {
    name.lower(): n for n, name in enumerate(calendar.month_name) if name
} | {"sept": 9}  # fmt: skip
_MONTH: Final = rf"(?:{'|'.join(sorted(_MONTHS, key=len, reverse=True))})\.?"
_YEAR: Final = r"(?:20\d\d|19\d\d|'\d\d)"
_RANGE: Final = re.compile(
    rf"\b(?:from\s+|between\s+|since\s+)?"
    rf"(?:(?P<m1>{_MONTH})(?:\s*,?\s*(?P<y1>{_YEAR}))?|(?P<n1>\d\d?)/(?P<x1>20\d\d)|(?P<b1>20\d\d))"
    rf"\s*(?:-|–|—|to|till|until|through|and)\s*"
    rf"(?:(?P<m2>{_MONTH})\s*,?\s*(?P<y2>{_YEAR})|(?P<n2>\d\d?)/(?P<x2>20\d\d)|(?P<b2>20\d\d)|"
    rf"(?P<now>present|now|today|date|current))\b"
)
_SINCE: Final = re.compile(rf"\bsince\s+(?:(?P<m>{_MONTH})\s*,?\s*)?(?P<y>20\d\d)\b")
_WORKED: Final = r"\b(?:intern\w*|work\w*|jobs?|roles?|engineer|developer|analyst|manager|employed|joined|stint|contract|freelanc\w+|trainee|apprentice\w*)\b"
_STUDIED: Final = r"\b(?:b\.?\s?tech|btech|m\.?\s?tech|mba|bca|mca|b\.?sc|degree|studied|studying|college|university|school|course|bootcamp|semester|graduat\w+)\b"
_TOTAL: Final = re.compile(
    rf"(?P<y>{_AMOUNT})\s*(?:\+|plus)?\s*(?:years?|yrs?\.?)(?:\s*(?:,|and|&)?\s*"
    rf"(?P<m>{_AMOUNT})\s*(?:months?|mos?))?|(?P<only>{_AMOUNT})\s*(?:months?|mos?)\b"
)


def _year(text: str) -> int:
    return 2000 + int(text[1:]) if text.startswith("'") else int(text)


def _month_index(month: str, year: str) -> int:
    return _year(year) * 12 + _MONTHS[month.rstrip(".")] - 1


def months_worked(low: str, today: str) -> tuple[int, list[Span]]:
    """Months covered by dated jobs and internships, overlaps counted once, first and last
    month included."""
    day = dt.date.fromisoformat(today)
    this_month = day.year * 12 + day.month - 1
    covered: set[int] = set()
    spans: list[Span] = []
    for sentence in re.finditer(r"[^\n;]+?(?:[.!?](?=\s|$)|$|\n|;)", low):
        text = sentence.group()
        works, studies = re.search(_WORKED, text), re.search(_STUDIED, text)
        if studies and not works:
            continue
        for m in _RANGE.finditer(text):
            before = text[max(0, m.start() - 30) : m.start()]
            if studies and re.search(_STUDIED, before) and not re.search(_WORKED, before):
                continue
            if m["now"]:
                last = this_month
            elif m["m2"]:
                last = _month_index(m["m2"], m["y2"])
            elif m["n2"]:
                last = int(m["x2"]) * 12 + int(m["n2"]) - 1
            else:
                last = int(m["b2"]) * 12 - 1  # a bare year: up to, not through, that year
            if m["m1"]:
                year = m["y1"] or m["y2"]
                if year is None:
                    continue
                first = _month_index(m["m1"], year)
                if not m["y1"] and first > last:
                    first -= 12
            elif m["n1"]:
                first = int(m["x1"]) * 12 + int(m["n1"]) - 1
            else:
                first = int(m["b1"]) * 12
            last = min(last, this_month)
            if first <= last and last - first < 600:
                covered |= set(range(first, last + 1))
                spans.append((sentence.start() + m.start(), sentence.start() + m.end()))
        if works and not studies:
            for m in _SINCE.finditer(text):
                month = m["m"] or "jan"
                first = _month_index(month, m["y"])
                place = (sentence.start() + m.start(), sentence.start() + m.end())
                if first <= this_month and not any(a < place[1] and place[0] < b for a, b in spans):
                    covered |= set(range(first, this_month + 1))
                    spans.append(place)
    return len(covered), spans


_WORK_NAME: Final = (
    r"(?:engineer(?:ing)?|developer|development|sales|marketing|product|management|manager|data|"
    r"science|scientist|learning|analyst|analytics|design|designer|tester|testing|backend|frontend)"
)
_CORRECTED: Final = re.compile(
    r"\b(?:wrong|correct(?:ion)?|mistake|slip|fix|sorry|said|told)\b[^\n]*?(?<!not )"
    r"\b(?:it's|it is|(?:number|figure) is|make that|i meant|should be)(?: actually| really)? "
    rf"(?=(?:{_AMOUNT})\s*(?:years?|yrs?|months?)\b)"
)


def _years_in(m: re.Match[str]) -> float:
    if m["only"]:
        return round(number(m["only"]) / 12, 1)
    return round(number(m["y"]) + (number(m["m"]) / 12 if m["m"] else 0), 1)


def _total_years(low: str) -> tuple[float, Span] | None:
    """A stated total. "3 years of Java" is a skill, not a total."""
    if corrected := _CORRECTED.search(low):
        m = cast("re.Match[str]", _TOTAL.match(low, corrected.end()))
        return _years_in(m), m.span()
    for m in _TOTAL.finditer(low):
        before, after = low[max(0, m.start() - 45) : m.start()], low[m.end() : m.end() + 45]
        follows = re.match(
            r"\s*(?:of\s+)?(?:total\s+|overall\s+|work\s+|working\s+|professional\s+|relevant\s+|"
            r"full-time\s+|industry\s+|internship\s+)*(?:experience|exp\b|work\b|under my belt|in (?:the )?"
            r"(?:industry|total|all|sales|product|tech|data|software)|as an?\b|total|overall|"
            r"into my career|(?:in|into it|of it|in it)(?=[\s,]*(?:now)?[\s]*(?:[.,!;]|$))|now\b|so far|"
            r"behind me)",
            after,
        )
        leads = re.search(
            r"\b(?:experience(?: is| of|:)?|total(?: of)?|been (?:working|\w+ing(?: (?:this|it))?|at it|"
            r"an? [\w ]+)|"
            r"worked|working|for the (?:last|past))\s*(?:for |about |around |over |roughly |"
            r"almost |nearly |of |is |in \w+ (?:for )?|as an? [\w ]+? for )*$",
            before,
        )
        # "Software engineer, 11.5 years." A figure on its own, right after a kind of work.
        alone = re.match(r"\s*[.!;]\s|\s*[.!;]?$", after) and re.search(
            rf"\b{_WORK_NAME}[\s\w]{{0,20}}[.,]\s+(?:for )?$", before
        )
        if not (follows or leads or alone) or re.match(
            r"\s*(?:ago|old|break|gap|notice|bond)", after
        ):
            continue
        years = _years_in(m)
        if years <= 60:
            return years, (m.start(), m.end() + (follows.end() if follows else 0))
    return None


# --------------------------------------------------------------------------------------
# End dates
# --------------------------------------------------------------------------------------


def _until(low: str, today: str) -> str | None:
    """The last day of a change that says when it ends."""
    day = dt.date.fromisoformat(today)
    if m := re.search(
        rf"\bfor (?:the next |about |around |another |at least )*(?P<n>{_AMOUNT}|a few|a couple of|a)"
        r" (?P<unit>days?|weeks?|months?)\b",
        low,
    ):
        count = {"a few": 3, "a couple of": 2, "a": 1}.get(m["n"]) or int(number(m["n"]))
        if not 0 < count <= 366:
            return None
        if m["unit"].startswith("month"):
            return _add_months(day, count).isoformat()
        return (day + dt.timedelta(days=count * (7 if "week" in m["unit"] else 1))).isoformat()
    if m := re.search(
        rf"\b(?:until|till) (?:the )?(?:end of )?(?:(?P<d>\d\d?)(?:st|nd|rd|th)? )?(?P<m>{_MONTH})"
        r"(?: (?P<d2>\d\d?)(?:st|nd|rd|th)?\b)?(?: (?P<y>20\d\d))?",
        low,
    ):
        month = _MONTHS[m["m"].rstrip(".")]
        year = int(m["y"]) if m["y"] else day.year + (month < day.month)
        last = calendar.monthrange(year, month)[1]
        number_of_day = int(m["d"] or m["d2"] or last)
        return dt.date(year, month, min(max(number_of_day, 1), last)).isoformat()
    return None


def _add_months(day: dt.date, count: int) -> dt.date:
    index = day.year * 12 + day.month - 1 + count
    year, month = index // 12, index % 12 + 1
    return dt.date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


# --------------------------------------------------------------------------------------
# A message
# --------------------------------------------------------------------------------------


def parse_message(
    text: str, person_id: str, today: str, cities: Cities, turn: int | None = None
) -> Reading:
    """Read one typed message. `today` dates the events and closes "until March"."""
    if len(text) > MAX_MESSAGE:
        cut = max(text.rfind(" ", 0, MAX_MESSAGE + 1), text.rfind("\n", 0, MAX_MESSAGE + 1))
        cut = cut if cut > 0 else MAX_MESSAGE
        read = parse_message(text[:cut], person_id, today, cities, turn)
        return Reading(
            read.events,
            (*read.not_understood, NOT_ALL_READ),
            read.reason_dropped or has_reason(text[cut:], typed=turn is None),
        )
    typed = turn is None
    low = _straight(text)
    events: list[PrefEvent] = []
    unread: list[str] = []
    dropped = lone_reason = False

    years, used = _experience(low, today)
    if years is not None:
        value, core = years
        events.append(_event("years_experience", "set", value, "prefer", True, core, None, person_id, today, turn))  # fmt: skip
        quote, private = _experience_quote(text, used, core, typed=typed)
        events[-1] = _with(events[-1], source_quote=quote, reason_dropped=private)

    clauses: list[Clause] = []
    at = 0
    sentences: list[Span] = []
    for m in _SENTENCE.finditer(text):
        sentences.append((at, m.start()))
        at = m.end()
    sentences.append((at, len(text)))
    for start, end in sentences:
        sentence = text[start:end]
        if not sentence.strip():
            continue
        found = _clauses(sentence, start, cities)
        hidden = [(start + a, start + b) for a, b in reasons(sentence, typed=typed)]
        asks = sentence.rstrip().endswith("?") and not re.match(
            r"\W*(?:can|could|would|will) you|\W*please", _straight(sentence)
        )
        scoped = re.search(SCOPED, _straight(sentence)) is not None
        first, private_here = len(events), False
        for clause in found:
            clause.typed = typed
            end_of = clause.start + len(clause.text)
            if any(a <= clause.start and end_of <= b for a, b in hidden):
                private_here = True  # a clause cut from "because my ..." is still the reason
                continue
            if used and any(
                a < clause.start + len(clause.text) and clause.start < b for a, b in used
            ):
                clause.used += [(max(a - clause.start, 0), b - clause.start) for a, b in used]
            if not asks and not re.search(THIRD_PARTY, clause.low):
                _read_clause(clause, cities)
            if scoped:
                clause.found = [replace(f, certain=False) for f in clause.found]
            if clauses and not clause.found and _only_marker(clause.low):
                _make_tentative(clauses[-1], clause, events, today)
                continue
            for item in clause.found:
                made, private = _to_event(clause, item, person_id, today, turn)
                events.append(made)
                private_here |= private
            phrases, private = _leftover(clause, dropped or private_here)
            unread += [] if scoped else phrases
            private_here |= private
            clauses.append(clause)
        if scoped:  # a condition is never kept by the events, so say so
            phrase, private = limit_quote(sentence, typed=typed)
            unread += [phrase] if phrase else []
            private_here |= private
        # The reason explains the wish beside it, or the whole message if it stands alone.
        if private_here:
            dropped = True
            lone_reason |= len(events) == first
            for n in range(first, len(events)):
                events[n] = _with(events[n], reason_dropped=True)
    if lone_reason:
        events = [_with(event, reason_dropped=True) for event in events]

    if not events and not unread and not dropped and not _small_talk(low):
        unread = [trim(text) or text.strip()]
    numbered = tuple(_with(e, event_id=f"new-{n}") for n, e in enumerate(events, 1))
    shown = tuple(phrase[:MAX_SPAN_CHARS] for phrase in unread if phrase)
    return Reading(numbered, shown, dropped)


def _experience(low: str, today: str) -> tuple[tuple[float, Span] | None, list[Span]]:
    total = _total_years(low)
    if total:
        return total, [total[1]]
    months, spans = months_worked(low, today)
    if spans:  # dated work counts, also for someone who calls it "no experience"
        return (round(months / 12, 1), spans[0]), spans
    if none := re.search(
        r"\b(?:fresher|no (?:work |job |prior |professional )?experience|zero experience)\b", low
    ):
        return (0.0, none.span()), [none.span()]
    return None, []


def _experience_quote(
    text: str, used: Sequence[Span], core: Span, *, typed: bool
) -> tuple[str | None, bool]:
    whole = text[min(a for a, _ in used) : max(b for _, b in used)]
    private = has_reason(whole, typed=typed)
    if not span_problem(whole) and not private:
        return whole, False
    return text[core[0] : core[1]], private


# "No full-time job yet" is a fact about the past, not a refusal.
_NEVER_HAD: Final = (
    r"\b(?:(?:no|never|not|n't|without)\b[^.]{0,40}?\b(?:jobs?|roles?|work|positions?|experience)\b"
    r"[^.]{0,15}?\b(?:yet|so far|(?:till|until|as of) now|before)\b"
    r"|(?:never|haven't|hadn't|have not)\s+(?:\w+\s+)?(?:had|held|done|worked)\b.*"
    r"|(?:have no|don't have|had no|without)\s+(?:any |a )?(?:[\w-]+ ){0,2}experience\b)"
)


# "I wouldn't say no to Chennai", "no job without remote": two negatives, whose sum this reader
# would get wrong. "I don't need remote" says that it is not required, not that it is unwanted.
_NEGATIVE: Final = (
    r"(?:\w+n't|cannot|not|never|nothing|nowhere|nobody|hardly|without|"
    r"no(?! (?:i|i'm|i'd|i'll|we|thanks|thank|please|problem|issues?)\b))"
)
_AGAIN: Final = (
    r"(?:\w+n't|cannot|not(?! (?:even|at all)\b)|never|no|nothing|without|against|averse|opposed|avoid\w*|"
    r"refus\w+|reject\w*|declin\w+|rul(?:e|ing) out|turn(?:ing)? down|exclud\w+|skip\w*|hat(?:e|ing)|"
    r"dislik\w+|object\w*|say no|leav(?:e|ing) out)"
)
_REQUIRED: Final = (
    r"(?:need(?:s|ed)?|requir\w+|insist\w*|have to be|has to be|must|mandatory|necessary|necessity|"
    r"essential|important|compulsory|crucial|critical|deal[- ]?breaker|fuss(?:ed|y)|bother(?:ed)?|"
    r"matters?|care)"
)
_GAP: Final = r"(?:\s+(?!(?:as|since|because|and|but|or|nor|so|if|than)\b)[\w']+)"
_TWICE: Final = re.compile(
    rf"\b(?P<one>{_NEGATIVE}){_GAP}{{0,6}}?\s+(?P<two>{_AGAIN})\b"
    rf"|\b(?:\w+n't|not|never|no){_GAP}{{0,2}}?\s+{_REQUIRED}\b"
)


def _twice_negated(low: str, cities: Cities) -> bool:
    low = re.sub(_ANY_PAY, "open", re.sub(FINE_AFTER_ALL, "open", low))
    for table in (_MODES, _KINDS):
        low = _words_painted(low, table, MODE).low
    low = _paint(low, [((m.start, m.end), "") for m in cities.find(low)], MODE).low
    # "No relocation no contract" refuses two things; it does not take the first refusal back.
    return any(m["one"] is None or m["one"] != m["two"] for m in _TWICE.finditer(low))


def _read_clause(clause: Clause, cities: Cities) -> None:
    if len(clause.text) > MAX_CLAUSE or private_only(clause.text, clause.low, cities):
        return
    if _twice_negated(clause.low, cities):
        clause.refused = True
        return
    _read_city(clause, cities)
    _read_moving(clause, cities)
    past = re.search(PAST, clause.low) and not re.search(r"\bfrom now\b", clause.low)
    modes = _words_painted(clause.low, _MODES, MODE)
    kinds = _words_painted(clause.low, _KINDS, KIND)
    if modes.items and kinds.items:  # "full-time office" is one thing, about the office
        kinds = _Marked(kinds.low, tuple(k for k in kinds.items if not any(
            a <= k[0][0] < b for (a, b), _ in modes.items)))  # fmt: skip
    if never_had := re.search(_NEVER_HAD, clause.low):
        clause.used.append(never_had.span())
    elif not past:
        _list_wish(clause, "work_modes_ok", modes, MODE)
        _list_wish(clause, "employment_types_ok", kinds, KIND)
    _read_pay(clause)
    tentative = clause.search(TENTATIVE)
    if tentative:
        for m in re.finditer(TENTATIVE, clause.low):
            clause.used.append(m.span())
        clause.found = [replace(f, certain=False) for f in clause.found]


def private_only(text: str, low: str, cities: Cities) -> bool:
    """A clause that gives a private reason and names nothing this reader knows."""
    return is_private(text) and not _kinds_in(low, cities) and not re.search(_MOVE, low) and not (
        _PAY.search(low) and re.search(r"\b(?:lpa|lakhs?|lacs?)\b", low)
    )  # fmt: skip


def _make_tentative(before: Clause, marker: Clause, events: list[PrefEvent], today: str) -> None:
    """ "I'm in Jaipur. Just for now." The second sentence is about the first."""
    until = _until(marker.low, today)
    for n in range(1, len(before.found) + 1):
        events[-n] = _with(events[-n], status="pending", valid_until=until)


def _to_event(
    clause: Clause, item: Found, person_id: str, today: str, turn: int | None
) -> tuple[PrefEvent, bool]:
    quote, private = limit_quote(
        clause.text, clause.text[item.core[0] : item.core[1]], typed=clause.typed
    )
    event = _event(
        item.name, item.op, item.value, item.strength, item.certain, item.core,
        _until(clause.low, today), person_id, today, turn,
    )  # fmt: skip
    return _with(event, source_quote=quote, reason_dropped=private), private


def _event(
    name: PrefName, op: PrefOp, value: PrefValue | None, strength: Strength, certain: bool,
    core: Span, until: str | None, person_id: str, today: str, turn: int | None,
) -> PrefEvent:  # fmt: skip
    return PrefEvent(
        event_id="new",
        person_id=person_id,
        field=name,
        op=op,
        value=value,
        strength=strength,
        status="active" if certain else "pending",
        valid_until=until,
        source_quote=None,
        reason_dropped=False,
        turn=turn,
        supersedes=None,
        at=today,
    )


def _with(event: PrefEvent, **changes: object) -> PrefEvent:
    return PrefEvent.model_validate({**event.model_dump(), **changes})


# --------------------------------------------------------------------------------------
# What was not understood
# --------------------------------------------------------------------------------------


def _small_talk(low: str) -> bool:
    words = _tokens(low)
    return bool(words) and all(word in _CHAT for word in words)


def _leftover(clause: Clause, after_reason: bool) -> tuple[list[str], bool]:
    """The phrases of a clause that no rule used, and whether a private one was left out."""
    if not _tokens(clause.low) or _small_talk(clause.low):
        return [], False
    if clause.refused:
        phrase, private = limit_quote(clause.text, typed=clause.typed)
        if phrase is None and not private:  # too long for a quote: it is cut when shown
            phrase = trim(clause.text)
        return [phrase] if phrase else [], private
    known: Collection[str] = _FILLER if clause.found or clause.used else _CHAT
    phrases: list[str] = []
    private = False
    for start, end, hidden in parts(clause.text, typed=clause.typed):
        words = [
            m
            for m in re.finditer(r"[^\W_]+(?:['\-/.][^\W_]+)*%?", clause.low[start:end])
            if m.group() not in known
            and m.group() not in _CHAT
            and not any(a <= start + m.start() < b for a, b in clause.used)
        ]
        if not words:
            continue
        if hidden or (
            after_reason and not clause.found and re.match(r"\W*(?:he|she|they|it)\b", clause.low)
        ):
            private = True
            continue
        if clause.found or clause.used:
            phrase = clause.text[start + words[0].start() : start + words[-1].end()]
        else:
            phrase = clause.text[start:end]
        phrases.append(phrase)
    if not (clause.found or clause.used) and not private and phrases:
        phrases = [clause.text]
    if private:
        phrases = [phrase for phrase in phrases if not is_private(phrase)]
    return [trim(phrase) for phrase in phrases], private


# --------------------------------------------------------------------------------------
# A whole conversation, as the baseline for the recorded reads
# --------------------------------------------------------------------------------------


def parse_conversation(
    turns: Iterable[tuple[int, str]], person_id: str, today: str, cities: Cities
) -> Reading:
    """Read the person's turns in order. A possible first statement about something counts as
    said, because there is no earlier wish that it could overwrite."""
    events: list[PrefEvent] = []
    unread: list[str] = []
    dropped = False
    for turn, text in turns:
        reading = parse_message(text, person_id, today, cities, turn)
        for event in reading.events:
            same = [earlier for earlier in events if earlier.field == event.field]
            if event.status == "pending" and any(e.value == event.value for e in same):
                continue  # said before, so there is nothing to ask
            known = bool(same)
            events.append(event if known else _with(event, status="active"))
        unread += reading.not_understood
        dropped |= reading.reason_dropped
    numbered = tuple(_with(e, event_id=f"new-{n}") for n, e in enumerate(events, 1))
    return Reading(numbered, tuple(unread), dropped)


# --------------------------------------------------------------------------------------
# Tidying what a recorded answer returned
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Tidy:
    """Brings recorded events to the same form: known city and company names, short quotes and
    no private reason. `prefs.read` applies it to everything it returns."""

    cities: Cities
    companies: tuple[str, ...]

    def event(self, event: PrefEvent) -> PrefEvent:
        changes: dict[str, object] = {}
        if event.field in ("home_city", "cities_ok"):
            changes["value"] = self._each(event.value, self._city)
        elif event.field == "excluded_companies":
            changes["value"] = self._each(event.value, self._company)
        elif event.field == "skills":
            changes["value"] = self._each(event.value, lambda name: " ".join(name.lower().split()))
        if event.source_quote is not None:
            quote, private = limit_quote(event.source_quote, typed=event.turn is None)
            changes |= {"source_quote": quote, "reason_dropped": event.reason_dropped or private}
        return _with(event, **changes)

    def phrase(self, text: str) -> str | None:
        """A phrase that may be shown as not understood, or None if it is private."""
        if is_private(text):
            return None
        return limit_quote(text)[0] if reasons(text) else text

    def holds_reason(self, text: str) -> bool:
        """Whether a whole message gives a private reason, quoted or not."""
        return has_reason(text)

    @staticmethod
    def _each(value: object, change: Callable[[str], str]) -> object:
        if isinstance(value, str):
            return change(value)
        return sorted({change(item) for item in value}) if isinstance(value, list) else value

    def _city(self, name: str) -> str:
        place = self.cities.resolve(name)
        return place.city if place and place.city else name

    def _company(self, name: str) -> str:
        known = {company.casefold(): company for company in self.companies}
        return known.get(name.strip().casefold(), name.strip())
