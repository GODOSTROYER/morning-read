"""Years of experience asked for in a text, by rules. A helper of the rules reader.

A figure counts only if the words around it speak of experience and not of something else that
lasts years: the age of the company, a vesting plan, a degree. A minimum for one tool, technique
or managing people is a `skill` minimum. It is never the minimum for the job.
"""

# Dashes and curly marks are matched here on purpose.
# ruff: noqa: RUF001

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Final

from morning_read.fields.passages import Span, quote_around, sentences
from morning_read.schemas import Experience, ExperienceAlternative

FindSkills = Callable[[str], Sequence[tuple[int, int, str]]]
MAX_YEARS: Final = 45
MAX_ALTERNATIVES: Final = 4

# --------------------------------------------------------------------------------------
# Figures
# --------------------------------------------------------------------------------------

_WORDS: Final = [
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
_NUMBER: Final = (
    rf"(?:\d{{1,3}}(?:\.\d{{1,2}})?|(?:{'|'.join(reversed(_WORDS))})(?![a-z]))(?:\sand\sa\shalf)?"
)
_PAREN: Final = r"(?:\s{0,2}\(\s?\d{1,3}\s?\+?\s?\))?"
_UNIT: Final = r"(?:(?:years?|yrs?|yoe)(?![a-z])\.?|(?:months?|mos)(?![a-z]))['’]?"
_FLOOR: Final = (
    r"at[\s-]least|(?:a\s)?min(?:imum)?\.?(?:\sof)?|no\s(?:less|fewer)\sthan|"
    r"not\s(?:less|fewer)\sthan|more\sthan|over|above|upwards?\sof|starting\s(?:from|at)|"
    r">=?|≥|⩾"
)
_CAP: Final = (
    r"up\s?to|(?:a\s)?max(?:imum)?\.?(?:\sof)?|at\smost|no\smore\sthan|not\smore\sthan|"
    r"(?:less|fewer)\sthan|under|below|<=?|≤|⩽"
)
_BEFORE: Final = rf"(?:(?:(?P<floor>{_FLOOR})|(?P<cap>{_CAP}))\s?:?\s?)?"
_MORE: Final = (
    r",?\s?(?:or|and|&)\s(?:more|above|over|up|upwards?|beyond|greater|higher|longer)(?![a-z])|"
    r"[\s-]?plus(?![a-z])(?!\s(?:an?|the)\s)|\sonwards?|\supwards?"
)
_AFTER: Final = (
    rf"(?:(?P<more>\s?\+|{_MORE}|,?\s(?:at\s(?:the\s)?(?:least|(?:very\s)?minimum)|min(?:imum)?)"
    r"(?![a-z]))|(?P<most>\s(?:at\s(?:the\s)?most|max(?:imum)?|or\s(?:less|fewer|under))(?![a-z])))?"
)
_EDGE: Final = r"(?<![\w.,$₹€£/#-])"
_DASH: Final = r"\s{0,2}(?:-|–|—|−|‑|~|to|till|until|through)\s{0,2}"
_THEN_CAP: Final = rf",?\s(?:(?:and|but|to)\s)?(?:{_CAP})\s"

_RANGE: Final = re.compile(
    rf"{_EDGE}{_BEFORE}(?:"
    rf"(?P<a>{_NUMBER}){_PAREN}(?:\s?\+)?(?:\s?(?P<u1>{_UNIT}))?(?:{_DASH}|{_THEN_CAP})"
    rf"|between\s(?P<c>{_NUMBER}){_PAREN}(?:\s?(?P<u3>{_UNIT}))?\s(?:and|to)\s)"
    rf"(?P<b>{_NUMBER}){_PAREN}(?P<open>\s?\+|{_MORE})?(?:\s?-?\s?(?P<u2>{_UNIT}){_AFTER})?",
    re.I,
)
_SINGLE: Final = re.compile(
    rf"{_EDGE}{_BEFORE}(?P<a>{_NUMBER}){_PAREN}(?P<open>\s?\+|{_MORE})?"
    rf"\s?-?\s?(?P<u1>{_UNIT}){_AFTER}",
    re.I,
)
_LABELLED: Final = re.compile(
    r"\b(?:experience|exp|yoe)\b[^\n.:;,\d]{0,30}(?:\s?[:–—-]\s?|\s\(?)"
    rf"(?P<all>{_BEFORE}(?P<a>{_NUMBER})(?P<plus>\s?\+)?(?:{_DASH}(?P<b>{_NUMBER})(?P<open>\s?\+)?)?)"
    rf"(?!\s?[\w%+]|{_DASH}\d|\.\d|-[a-z])",
    re.I,
)
_OR_BARE: Final = re.compile(
    rf"(?:\bor|\beither|[;,/(])\s(?P<all>{_BEFORE}(?P<a>{_NUMBER})(?P<open>\s?\+|{_MORE})?)"
    r"(?=\s(?:with|if|for|plus)\s)",
    re.I,
)


@dataclass(frozen=True)
class Figure:
    """One stated length of time, in years."""

    start: int
    end: int
    low: float | None
    high: float | None
    kind: str = "overall"
    """`overall`, `skill`, or `part`: a share of a figure given earlier in the sentence."""


def _years(number: str, unit: str | None) -> float:
    word, _, half = number.lower().partition(" and ")
    value = float(_WORDS.index(word)) if word in _WORDS else float(word)
    value += 0.5 if half else 0.0
    return round(value / 12, 2) if unit and unit.lower().startswith("mo") else value


def _figure(match: re.Match[str]) -> Figure | None:
    got = match.groupdict()
    first, unit = got.get("a") or got.get("c"), got.get("u2") or got.get("u1") or got.get("u3")
    if first is None:
        return None
    low: float | None = _years(first, got.get("u1") or got.get("u3") or unit)
    high = _years(got["b"], unit) if got.get("b") else None
    single = high is None
    if single and (got.get("cap") or got.get("most")) and not got.get("open"):
        low, high = None, low
    more = got.get("more") or ""
    if got.get("open") or (more and not re.search(r"min|least", more, re.I)):
        high = None  # "5-7+ years" states no ceiling, and "5-7 years minimum" does
    if low is not None and high is not None and high < low:
        return None
    if max(low or 0, high or 0) > MAX_YEARS:
        return None
    start, end = match.span("all") if "all" in got else match.span()
    return Figure(start, end, low, high)


def _figures(sentence: str) -> list[Figure]:
    """Every length of time in a sentence, whatever it is about, left to right."""
    found: list[Figure] = []

    def add(match: re.Match[str]) -> None:
        start, end = match.span("all") if "all" in match.groupdict() else match.span()
        if not any(start < other.end and end > other.start for other in found):
            figure = _figure(match)
            if figure:
                found.append(figure)

    for match in _RANGE.finditer(sentence):
        if match["u2"] or match["u1"] or match["u3"]:
            add(match)
    for match in _SINGLE.finditer(sentence):
        add(match)
    for match in _LABELLED.finditer(sentence):
        add(match)
    if found:  # "8+ years, or 5+ with a Master's": the second figure leaves the unit out
        for match in _OR_BARE.finditer(sentence):
            add(match)
    found.sort(key=lambda figure: figure.start)
    return _joined(found, sentence)


def _joined(figures: list[Figure], sentence: str) -> list[Figure]:
    """ "3 years minimum, 6 years maximum" is one range."""
    out: list[Figure] = []
    for figure in figures:
        last = out[-1] if out else None
        if (
            last
            and last.high is None
            and last.low is not None
            and figure.low is None
            and figure.high is not None
            and figure.high >= last.low
            and re.fullmatch(r"\W*(?:(?:and|but|to|with)\W*)?", sentence[last.end : figure.start])
        ):
            out[-1] = replace(last, end=figure.end, high=figure.high)
        else:
            out.append(figure)
    return out


# --------------------------------------------------------------------------------------
# What a figure is about
# --------------------------------------------------------------------------------------

_EXPERIENCE: Final = re.compile(
    r"\b(?:experienced?|exp|expertise|yoe|background|track record|hands[- ]on|seniority|"
    r"post[- ]qualification|worked|spent|tenure|under (?:your|their) belt)\b",
    re.I,
)
_ASKS: Final = re.compile(
    r"\b(?:you|your|you've|candidates?|applicants?|someone|must|requires?|required|requirements?|"
    r"needs?|needed|looking for|seeking|seeks?|wanted|ideal|ideally|expect|expects|minimum|"
    r"qualifications?|should|bring|brings)\b",
    re.I,
)
_FOLLOWED: Final = re.compile(
    r"\s{0,2}\)?\s{0,2}(?:of|in|as|with|using|working|\w{3,}ing)\b(?!\s(?:business|operation))",
    re.I,
)
_NOT_AFTER: Final = re.compile(
    r"[\s'’-]{0,3}(?:(?:ago|later|earlier|hence|old|young|of age|in a row|in business|in operation|in existence|"
    r"in the (?:making|market)|since|from now|(?:fixed[- ])?(?:contract|term|bond|commitment|lease|"
    r"warranty|visa|assignment|engagement|project|runway|roadmap|plan|vision|strategy|vesting|cliff|"
    r"degree|diploma|course|curriculum|program(?:me)?|b\.?\s?tech|bachelor|anniversary|horizon|"
    r"cycle|streak|journey|history|vest|probation|notice|internship|retention|period)|"
    r"(?:full[- ]time )?(?:degree|course))\b|"
    # "of growth" ends the thought. "of growth marketing" is a line of work.
    r"of (?!(?:\w+ ){0,2}experience)(?:(?!in )\w+ ){0,3}(?:growth|funding|runway|operations?|business|history|existence|success|"
    r"innovation|trust|data|revenue|profitability|vesting|heritage|leave|study|education|schooling|"
    r"college|university|partnership|commitment|service agreement|excellence|bond)"
    r"(?=\s*(?:$|[^\w\s]|(?:and|or|in|at|to|for|with|from|behind|on|as|before|under)\b)))",
    re.I,
)
_NOT_BEFORE: Final = re.compile(
    r"(?:\b(?:last|past|next|previous|coming|first|every|after|within|since|founded|established|"
    r"started|launched|celebrat\w+|turn(?:s|ed|ing)|aged?|vest\w*|over the|in just|in only|in under|"
    r"grow\w* .{0,30}\bin|each|once every|valid for|lasts?|took|takes?|taking|for the|"
    r"(?<!have )(?<!has )(?<!'ve )(?<!’ve )(?<!you )(?<!candidates )spent)\W{0,2})$",
    re.I,
)
_THEN_YOU: Final = re.compile(r",?\s(?:you|we|your|our|the)\b", re.I)
"""After "In 12 months": what will have happened by then."""
_HYPHENED: Final = re.compile(r"-(?:year|month)$", re.I)
_SOON_EXPERIENCE: Final = re.compile(r"(?:\W+\w+){0,3}?\W+(?:experience|exp|background)\b", re.I)
_WISHED: Final = re.compile(r"[^;,.()]{0,60}\bpreferred\b", re.I)
_USUAL: Final = re.compile(r"\b(?:typically|usually|on average)\b[^.;]{0,40}$", re.I)
_COMBINED: Final = re.compile(
    r"\b(?:combined|collective(?:ly)?|between (?:us|them)|cumulative)\b", re.I
)
_OTHERS: Final = re.compile(
    r"\b(?:we|we've|we're|our|ours|founded|founders?|co-?founders?|investors?|the (?:company|firm|"
    r"business|start-?up|platform|product|group|studio|agency|app|brand|office|team)|"
    r"(?:company|firm|business|start-?up) (?:has|is|was)|clients|customers|colleagues|"
    r"leaders)\b",
    re.I,
)
_LEARN_FROM: Final = re.compile(
    r"\b(?:learn from|work (?:closely )?(?:with|alongside|under)|report(?:ing)? to|join(?:ing)? (?:a|an|our|the)|"
    r"led by|guided by|mentored by|mentorship from|alongside|coached by|managed by|"
    r"(?:our|your|the|whose) (?:\w+ ){0,2}(?:manager|mentor|lead|founders?|team|colleagues|leaders) "
    r"(?:who )?(?:has|have|had|brings?))\b",
    re.I,
)
_ASKS_FOR: Final = re.compile(
    r"\b(?:requires?|required|needs?|looking for|look for|seek(?:ing)?|want|must|hire|hiring|expect|"
    r"ask(?:ing)? for|hear from|love to meet|open to|candidates?|applicants?|ideal|should|and bring|"
    r"you(?:'ve|'ll|’ve|’ll| have| need| will have| bring)?)\b",
    re.I,
)
"""Words that turn from the company to the person it wants."""
_OPTIONAL: Final = re.compile(
    r"\b(?:nice[- ]to[- ]have|good[- ]to[- ]have|bonus|(?:is|would be|are) (?:a |an )?(?:big |huge )?"
    r"(?:plus|advantage|asset)|desirable|not (?:required|mandatory|necessary|essential|needed)|"
    r"(?:but|though) not|"
    r"(?:encouraged|welcome|invited) to apply)\b",
    re.I,
)

_WISH: Final = r"(?:preferred|preferably|ideally|(?:nice|good)[- ]to[- ]have|bonus(?: points?)?)"
_WISH_OPENS: Final = re.compile(
    rf"(?:^|[.;(•])\W*{_WISH}\b(?! (?:candidate|location|start|joining)\b)(?P<rest>[^;()]*)$", re.I
)
"""A wish that opens its clause covers all that follows, up to another figure or a "but"."""
_WISH_NEAR: Final = re.compile(r"\b(?:ideally|preferably)\b(?P<rest>[^,;()]*)$", re.I)
_WISH_ENDS: Final = re.compile(
    r"\b(?:but|though|while|must|required|need)\b|\d[^,]*,(?!\s(?:with|including)\b)", re.I
)
_WISH_HEADING: Final = re.compile(
    rf"^\W*(?:what['’]?s? |what (?:would be|is) |skills |qualifications |experience )?(?:a |an )?{_WISH}\b",
    re.I,
)
_NO_WISH: Final = re.compile(
    r"\b(?:minimum|required|must|basic|mandatory|candidates?|profile|locations?|start|joining)\b",
    re.I,
)
_HEADING: Final = re.compile(
    r":\W*$|\b(?:requirements?|required|qualifications?|responsibilit\w+|must[- ]haves?|minimum|"
    r"basic|mandatory|essentials?|what you|what we|who you|who we|you have|you bring|about|benefits|perks|"
    r"compensation|education|eligibility|the role|your role|why|how to)\b",
    re.I,
)

# Lines of work. Years in one of these are years of experience for the job.
_LINE: Final = re.compile(
    r"\b(?:engineering|engineers?|developers?(?! level)|(?:software|web|full[- ]?stack|back[- ]?end|"
    r"front[- ]?end|mobile|application|app|product|business|game|embedded|platform|systems?|"
    r"cloud|api|corporate|partner|firmware|curriculum) (?:development|developer)|"
    r"back[- ]?end|front[- ]?end|full[- ]?stack|dev(?:sec)?ops|infrastructure|site reliability|sre|"
    r"data (?:science|engineering|platforms?)|(?<!google )analytics|machine learning|artificial intelligence|"
    r"deep learning|computer vision|ai research|(?:distributed|storage) systems|databases?|dba|"
    r"b[2f]b|b2c|b2g|d2c|bfsi|nbfcs?|fmcg|fmcd|bpo|kpo|ites|r&d|m&a|fp&a|p&l|ux|ui|ui/ux|vc|pe|"
    r"pharma(?:ceuticals?)?|retail|telecom|media|e-?commerce|automotive|energy|gaming|travel|food|"
    r"fashion|law|tax|taxation|treasury|credit|lending|payments|crypto|real estate|government|"
    r"healthcare|sports?|film|music|chemicals?|textiles?|steel|oil|gas|freight|trade|trading|"
    r"childcare|ml|ai/ml|(?:ed|health|med|agri|prop|insur|ad|mar|legal|clean|climate|bio|reg)[- ]?tech|big \d|agile|scrum|"
    r"gtm|go[- ]to[- ]market|demand generation|reliability|relationships|"
    r"product (?:management|management roles?|marketing|roles?|ownership|manager|owner|design)|"
    r"(?:project|program(?:me)?|account|risk|category|supply chain|operations) management|"
    r"sales|selling|marketing|customer (?:success|support|service|experience)|support|"
    r"business development|partnerships|consulting|consultancy|finance|banking|fintech|risk|"
    r"accounting|audit|operations|recruit(?:ing|ment)|human resources|hr|legal|design|research|"
    r"quality assurance|qa|testing|security|cyber ?security|architecture|(?:programming|coding)(?!(?: experience)? (?:in|with)\b| languages?)|it|"
    r"saas|software|technology|tech|industry|similar roles?|(?:a |the )?(?:similar|related|relevant|"
    r"same|comparable)|"
    r"(?:building|developing|designing) (?:[\w-]+ ){0,3}(?:software|products?|applications?|systems?|services|platforms?))\b",
    re.I,
)
_PEOPLE: Final = re.compile(
    r"\b(?:(?:manag|lead|mentor|supervis|coach)ing (?:[\w-]+ ){0,4}(?:teams?|people|engineers|developers|"
    r"managers|staff|employees|reports|individuals|others)|"
    r"(?:people|team|line|direct) (?:management|leadership|lead)|(?:leadership|managerial|"
    r"management) (?:role|position|experience|capacity))\b|^(?:in |of )?leadership\b",
    re.I,
)
_TOOLS: Final = re.compile(
    r"(?:with|using|in)\s(?:(?!(?:build|develop|creat|design|writ|deliver|manag|lead)ing\b)[\w-]+,?\s(?:and\s)?){0,6}(?:tools?|frameworks?|libraries|languages?)\b",
    re.I,
)
_PRODUCT: Final = re.compile(r"(?:of |in |with )?[A-Z][a-z]+[A-Z][a-z]\w*\b")
"""A name such as "LampSuite" at the start: years with one product."""
_PLACE_OF_WORK: Final = re.compile(
    r"(?:as|at)\b|(?:with|in|for|at)\s(?:an?|the|any)\s(?:\w+[- ]){0,5}(?:company|companies|start-?up|firm|"
    r"agency|environment|role|position|organi[sz]ation|industry|domain|sector|setting|capacity|"
    r"field|space|area|enterprise|bank|product)\b",
    re.I,
)
_FILLER: Final = re.compile(
    r"(?:\s|\)|,(?=\s(?:ideally|preferably))|['’]|\b(?:of|relevant|professional|hands[- ]on|"
    r"proven|solid|strong|prior|full[- ]time|practical|commercial|direct|deep|real[- ]world|work|"
    r"overall|total|progressive|demonstrated|recent|combined|significant|extensive|post[- ]\w+|"
    r"ideally|preferably|working|(?:work )?experience|exp|expertise|exposure|background)\b\.?)+",
    re.I,
)
_USED_BEFORE: Final = re.compile(
    r"[^,.;]{0,60}?(?:\b(?:for|of)|[:(–—-]|\bexperience|\bexp|\bskills?)\s{0,2}\(?$", re.I
)
_NAME_BEFORE: Final = re.compile(
    r"\b(?!(?:MBA|PGDM|MCA|BCA|CTC|YOE|EXP|JD|PM|AM|HR|IT|QA|US|UK|USA|UAE)\b)"
    r"(?:[A-Z][a-z]+[A-Z]\w*|[A-Z][A-Z0-9+#]{2,}|"
    r"(?<=\bused )[A-Z][\w.+#]*(?: [A-Z0-9][\w.+#]*){0,2}|(?<=\busing )[A-Z][\w.+#]*(?: [A-Z0-9][\w.+#]*){0,2})"
    r"(?=\W|$)"
)
"""A name in odd capitals before a figure ("AutoCAD: 4+ years"), or any name that one has used."""
_PART: Final = re.compile(
    r"(?:\b(?:includ(?:ing|es)|of which|out of which|incl\.?|with|where)\W{0,2}(?:the last\s)?)$",
    re.I,
)


_GOES_ON: Final = re.compile(
    r"(?:and|or|is|are|was|will|would|must|should|required|needed|mandatory|essential|but|so|since|"
    r"because|before|while|plus|if|when|under|to)\b",
    re.I,
)
"""Words after a figure that no longer say what the years are of."""
_IT: Final = re.compile(r"(?:(?:of|in|with|using) )*(?:it|them|this|these)\b")  # not "IT"
_LEAD_IN: Final = re.compile(
    r"(?:(?:of|in|on|with|using|writing|coding|programming|scripting|administering|configuring|"
    r"running|operating|maintaining|supporting)\s)+",
    re.I,
)
_WORD: Final = re.compile(r"[^\W_][\w.+#&/'’-]*")
_PLAIN_WORD: Final = re.compile(
    r"(?:\w*(?:ing|ion|ions|ment|ance|ence|ity|ics|ship|care|tech|ology|ure|ism|graphy|ery|ware|"
    r"ness|work|works|ial|ical|ive|ary|ate|ous|al|ed|er|ers|or|ors|s)|"
    r"an?|the|any|all|this|that|our|your|my|one|two|both|either|other|another|such|same|"
    r"more|most|some|high|large|big|small|fast|early|senior|lead|team|code|copy|content|text|"
    r"india|apac|emea|asia|europe|africa|us|usa|uk|uae|the)",
    re.I,
)
"""A word that names a trade, a place or a thing in general, by itself or by its ending."""


_TRADE: Final = re.compile(r"\w*(?:ing|ology|tion|ment|ance|ence|ics|care|tech|ship)", re.I)
_TRADE_NOUN: Final = re.compile(
    r"\s(?:roles?|positions?|domain|sector|space|team|function|field)\b", re.I
)
_SOME_PLACE: Final = re.compile(
    r"india|asia|apac|europe|emea|africa|us|usa|uk|uae|singapore|dubai|london|mumbai|delhi|pune|"
    r"bengaluru|bangalore|hyderabad|chennai|kolkata|gurgaon|gurugram|noida|english|hindi|"
    r"big|tier|series|i|a|the",
    re.I,
)


def _unlisted_name(words: str, led: bool, shouted: bool) -> bool:
    """Whether the words open with a name that `data/skills.yaml` does not have, such as "COBOL".

    A name has a capital, or is one odd word that ends the thought ("in cobol"). A trade in
    capitals ("Investment Banking") was found before this by `_LINE`. `led` says that "of" came
    just before, and `shouted` that the whole sentence is in capitals, which then say nothing.
    """
    lead = _LEAD_IN.match(words)
    rest = words[lead.end() :] if lead else words
    first = _WORD.match(rest)
    if first is None or _LINE.match(rest):
        return False
    word = first[0].rstrip(".,'’-/")
    capitals = re.match(r"[A-Z0-9][\w.+#&/-]*(?:\s[A-Z0-9][\w.+#&/-]*)*", rest)
    if _SOME_PLACE.fullmatch(word):
        return False
    if re.search(r"[A-Z]", word[1:]) and not shouted:  # "COBOL", "AutoCAD"
        return True
    if capitals and not shouted:
        if _TRADE_NOUN.match(rest[capitals.end() :]):  # "a Collections role"
            return False
        if " " not in capitals[0]:
            return not _TRADE.fullmatch(word)
        return not _PLAIN_WORD.fullmatch(capitals[0].split()[-1])
    ends = re.match(r"\s*(?:$|[^\w\s]|(?:and|or|for|at|is|are)\b)", rest[first.end() :], re.I)
    return bool((lead or led) and ends) and not _PLAIN_WORD.fullmatch(word)


def _kind(sentence: str, figure: Figure, stop: int, skills: FindSkills) -> str:
    """`skill` if the figure is about one tool, technique or managing people."""
    after = re.split(
        r"[;\n]|\.(?!\w)|,\s(?!and\b)|\s\(", sentence[figure.end : min(stop, figure.end + 200)]
    )[0]
    filler = _FILLER.match(after)
    about = after[filler.end() :] if filler else after
    about = about.strip(" ,:-–—()")
    if about and not _GOES_ON.match(about):
        rest = sentence[figure.end : min(stop, figure.end + 200)]
        clause = re.split(r"[;\n(]|\.(?!\w)", rest[rest.find(about) :])[0]
        led = filler is not None and re.search(r"\bof\W*$", filler[0], re.I) is not None
        return _about(about, skills, led, clause, shouted=not re.search(r"[a-z]{2}", sentence))
    return "skill" if _names_skill_before(sentence, figure, skills) else "overall"


def _names_skill_before(sentence: str, figure: Figure, skills: FindSkills) -> bool:
    """ "Python: 3+ years", "Tableau (2+ years)", "have used Terraform for 2 years"."""
    before = re.split(r"[;\n]|\.(?!\w)", sentence[max(0, figure.start - 120) : figure.start])[-1]
    if _LINE.search(before):
        return False
    ends = [end for _, end, _ in skills(before)[-1:]]
    ends += [match.end() for match in list(_NAME_BEFORE.finditer(before))[-1:]]
    return any(_USED_BEFORE.fullmatch(before[end:]) for end in ends)


def _about(words: str, skills: FindSkills, led: bool, clause: str, shouted: bool) -> str:
    if _PLACE_OF_WORK.match(words):
        return "overall"
    if _IT.match(words):
        return "skill"
    if _TOOLS.match(words):
        return "skill"
    line, people, named = _LINE.search(words), _PEOPLE.search(words), skills(words)
    far = len(words) + 1
    at_line = line.start() if line else far
    at_skill = min([start for start, _, _ in named] + [people.start() if people else far])
    if people and people.start() <= min(at_line, at_skill):  # "leading sales teams"
        return "skill"
    # "enterprise sales" is a known skill and also a line of work, so an overlap counts as work.
    if not named and _unlisted_name(words, led, shouted) and not _belongs(clause):
        return "skill"
    if at_line < far and at_line < max([at_skill + 1] + [end for _, end, _ in named[:1]]):
        return "overall"
    if at_skill < far:
        return "skill"
    if _PRODUCT.match(words):
        return "skill"
    return "skill" if re.match(r"(?:with|using)\s(?!an?\s)", words, re.I) else "overall"


def _belongs(clause: str) -> bool:
    """Whether a line of work goes with the name before it: "UX design", or trades in a list such
    as "Growth, Brand Marketing", but not "COBOL in banking". A small letter makes no name, so
    then any line of work in the clause is enough."""
    line = _LINE.search(clause)
    if line is None:
        return False
    between = clause[: line.start()]
    opening = _LEAD_IN.match(between)
    between = between[opening.end() if opening else 0 :]
    if not re.search(r"[A-Z]", between.split(" ")[0]):
        return True
    joints = r"\b(?:in|for|at|on|with)\b|[;(]"
    if re.match(r"\w*[a-z][A-Z]|[A-Z]{4}", between):  # "COBOL and testing": odd capitals are a name
        joints += r"|\b(?:and|or)\b|,"
    return not re.search(joints, between)


def _wished(sentence: str, figure: Figure) -> bool:
    """ "Preferred: 10+ years", "ideally 8+ years": the figure is a wish."""
    before = sentence[: figure.start]
    for pattern in (_WISH_OPENS, _WISH_NEAR):
        match = pattern.search(before)
        if match and not _WISH_ENDS.search(match["rest"]):
            return True
    return False


def _ruled_out(sentence: str, figure: Figure) -> bool:
    """The figure is about something else that lasts years, or about other people."""
    before, after = sentence[: figure.start], sentence[figure.end :]
    near = before[-160:]
    asks = [match.end() for match in _ASKS_FOR.finditer(near)]
    tail = near[asks[-1] :] if asks else near  # what is said after "you" is about the person
    return bool(
        _NOT_AFTER.match(after)
        or _COMBINED.search(sentence)
        or _NOT_BEFORE.search(before)
        or (re.search(r"\b(?:in|within|by)\W{0,2}$", before, re.I) and _THEN_YOU.match(after))
        # "a 3-month charter" describes the charter. "a 5-year track record" is experience.
        or (_HYPHENED.search(sentence[: figure.end]) and not _SOON_EXPERIENCE.match(after))
        or _WISHED.match(after)
        or _wished(sentence, figure)
        or _LEARN_FROM.search(tail)
        or _OTHERS.search(tail)
    )


def _is_experience(sentence: str, figure: Figure, heading: str, skills: FindSkills) -> bool:
    before, after = sentence[: figure.start], sentence[figure.end :]
    return bool(
        _EXPERIENCE.search(before[-100:])
        or _EXPERIENCE.search(after[:140])
        or _FOLLOWED.match(after)
        or _ASKS.search(sentence)
        or _DEGREE.search(sentence)
        or _names_skill_before(sentence, figure, skills)
        or (len(sentence) < 60 and _EXPERIENCE.search(heading))
    )


def _wanted(sentence: str, heading: str, skills: FindSkills) -> list[Figure]:
    """The figures that speak of experience the job asks for."""
    kept: list[Figure] = []
    for figure in _figures(sentence):
        if _ruled_out(sentence, figure):
            continue
        if kept and _USUAL.search(sentence[kept[-1].end : figure.start]):
            continue  # "minimum 5 years, but most have 15+": what is usual is no minimum
        goes_on = kept and re.search(r"\bor\b", sentence[kept[-1].end : figure.start], re.I)
        if goes_on or _is_experience(sentence, figure, heading, skills):
            kept.append(figure)
    return kept


# --------------------------------------------------------------------------------------
# Alternatives
# --------------------------------------------------------------------------------------

_DEGREE: Final = re.compile(
    r"\b(?P<doctor>ph\.?\s?d|doctorate|doctoral)\b|\b(?P<mba>mba|pgdm)\b|"
    r"\b(?P<master>master(?:['’]?s)?|m\.?\s?tech|m\.?\s?sc|m\.?\s?s\b|mca|post-?graduate|postgraduation)\b|"
    r"\b(?P<bachelor>bachelor(?:['’]?s)?|b\.?\s?tech|b\.?\s?e\b|b\.?\s?sc|b\.?\s?s\b|bca|undergraduate)\b|"
    r"\b(?P<degree>(?<!or )(?:advanced |relevant |technical )?(?:degree|diploma)|graduates?)\b",
    re.I,
)
_DEGREE_WORDS: Final = {
    "doctor": "with a doctorate",
    "mba": "with an MBA",
    "master": "with a master's degree",
    "bachelor": "with a bachelor's degree",
    "degree": "with a degree",
}
_OR_DEGREE: Final = re.compile(rf"\bor\b.*{_DEGREE.pattern}", re.I | re.S)
_LEVEL: Final = re.compile(
    r"\bfor (?:an? |the )?[\w/-]+(?: [\w/-]+)? (?:level|role|position|grade)s?\b", re.I
)
_CONDITION: Final = re.compile(r"\b(?:if|for|with|plus|provided|when|in|as|at)\s[^,;.()\n]+", re.I)


def _condition(segment: str) -> str | None:
    """A few of our own words for what an alternative asks for besides the years."""
    degree = _DEGREE.search(segment)
    if degree and degree.lastgroup:
        return _DEGREE_WORDS[degree.lastgroup]
    match = _CONDITION.search(segment)
    if match is None:
        return None
    words = match.group().split()[:5]  # six words in a row would copy the posting
    return " ".join(words)[:100].lower()


def _linked(sentence: str, first: Figure, second: Figure, stop: int) -> int | None:
    """Where the second alternative begins, or None if both figures are asked for together."""
    between = sentence[first.end : second.start]
    words = list(re.finditer(r"\b(?:or|and|plus)\b|[;/]", between, re.I))
    ors = [word for word in words if word.group().lower() == "or"]
    tail = sentence[second.end : stop]
    for word in reversed(ors):
        if word is words[-1] or _DEGREE.search(between[word.end() :]):
            return first.end + word.start()
    if (_DEGREE.search(between) and _DEGREE.search(tail)) or (
        _LEVEL.search(between) and _LEVEL.search(tail)
    ):
        marks = [match.start() for match in re.finditer(r"[,;/]|\band\b", between)]
        return first.end + marks[-1] if marks else None
    return None


def _only_degree(sentence: str, last: Figure) -> str | None:
    """ "5+ years, or a PhD": an alternative with no years."""
    rest = sentence[last.end :]
    match = re.search(r"\bor (?:an? )?", rest, re.I)
    if match is None or _DEGREE.search(rest[: match.start()]):
        return None
    degree = _DEGREE.match(rest, match.end())
    return _DEGREE_WORDS[degree.lastgroup] if degree and degree.lastgroup else None


def quote_holds(value: Experience, quote: str) -> bool:
    """Whether every figure of a value stands in the quote given for it, in years or in months."""
    said = {_years(number, None) for number in re.findall(r"\d+(?:\.\d+)?", quote)}
    said |= {float(n) for n, word in enumerate(_WORDS) if re.search(rf"\b{word}\b", quote, re.I)}
    said |= {round(number / 12, 2) for number in said}
    asked = {end for one in value.alternatives for end in (one.min, one.max) if end is not None}
    return asked <= said


@dataclass(frozen=True)
class Asked:
    """One requirement: its alternatives, what they are about, and the words that say so."""

    value: Experience
    quote: str
    optional: bool


def _alternative(figure: Figure, condition: str | None) -> ExperienceAlternative:
    return ExperienceAlternative(min=figure.low, max=figure.high, condition=condition)


def _asked_in(text: str, span: Span, heading: str, skills: FindSkills) -> list[Asked]:
    sentence = text[span[0] : span[1]]
    figures = _wanted(sentence, heading, skills)
    if not figures:
        return []
    placed = []
    for n, figure in enumerate(figures):
        stop = figures[n + 1].start if n + 1 < len(figures) else len(sentence)
        kind = _kind(sentence, figure, stop, skills)
        between = sentence[figures[n - 1].end : figure.start] if n else ""
        larger = n and (figure.low or 0) > (figures[n - 1].low or 0)  # no part of the one before
        if _PART.search(between) and not larger and not _OR_DEGREE.search(between):
            kind = "part"
        placed.append(replace(figure, kind=kind))

    groups: list[list[tuple[Figure, int]]] = []  # each figure with the start of its own words
    for n, figure in enumerate(placed):
        stop = placed[n + 1].start if n + 1 < len(placed) else len(sentence)
        cut = (
            _linked(sentence, placed[n - 1], figure, stop) if n and figure.kind != "part" else None
        )
        if cut is not None and groups:
            groups[-1].append((figure, cut))
        else:
            groups.append([(figure, 0 if n == 0 else placed[n - 1].end)])

    asked = []
    for number, group in enumerate(groups):
        ends = [cut for _, cut in group[1:]]
        ends.append(groups[number + 1][0][0].start if number + 1 < len(groups) else len(sentence))
        alternatives = []
        for (figure, begin), end in zip(group, ends, strict=True):
            around = sentence[begin : figure.start] + " " + sentence[figure.end : end]
            known = _DEGREE.search(around)
            own = around if known else sentence[figure.end : end]
            alternatives.append(_alternative(figure, _condition(own) if len(group) > 1 else None))
        last = group[-1][0]
        degree = _only_degree(sentence[: ends[-1]], last)
        if degree:
            alternatives.append(ExperienceAlternative(min=None, max=None, condition=degree))
        scope = "overall" if any(f.kind == "overall" for f, _ in group) else "skill"
        core = (span[0] + group[0][0].start, span[0] + last.end)
        first = (span[0] + group[0][0].start, span[0] + group[0][0].end)
        own_clause = (
            re.split(";", sentence[: last.end])[-1] + re.split(";", sentence[last.end :])[0]
        )
        quote = quote_around(text, core, span) or quote_around(text, first, span)
        if quote:
            value = Experience.model_validate(
                {"alternatives": [a.row() for a in alternatives[:MAX_ALTERNATIVES]], "scope": scope}
            )
            asked.append(Asked(value, quote, bool(_OPTIONAL.search(own_clause))))
    return asked


# --------------------------------------------------------------------------------------
# The whole text
# --------------------------------------------------------------------------------------


def read_years(text: str, skills: FindSkills) -> Asked | None:
    """What the text asks for, or None if it asks for no number of years.

    Several requirements for the whole job must all be met, so the highest one is the minimum.
    A `skill` minimum is given only if there is no other. What is merely welcome is left out.
    """
    found: list[Asked] = []
    heading, wishes = "", False
    for start, end in sentences(text):
        sentence = text[start:end]
        if _is_heading(text, start, end):
            wishes = bool(_WISH_HEADING.match(sentence)) and not _NO_WISH.search(sentence)
        if wishes:
            continue
        found += [a for a in _asked_in(text, (start, end), heading, skills) if not a.optional]
        if end - start < 80:
            heading = text[start:end]
    overall = [asked for asked in found if asked.value.scope == "overall"]
    if overall:
        return max(overall, key=_height)  # the first of equals
    return found[0] if found else None


def _is_heading(text: str, start: int, end: int) -> bool:
    """A short line of its own, with no figure, that names what follows it."""
    line = text[start:end].strip()
    own = (start == 0 or text[start - 1] == "\n") and (end == len(text) or text[end] == "\n")
    if not own or len(line.split()) > 8 or re.search(r"\d|[.!?]$", line):
        return False
    return bool(_HEADING.search(line) or _WISH_HEADING.match(line))


def _height(asked: Asked) -> tuple[float, bool]:
    first = asked.value.alternatives[0]
    return (first.min or 0.0, first.max is not None)
