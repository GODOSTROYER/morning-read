"""Private reasons: recognised so that they can be left out before anything is stored.

A person may explain a work limit with an illness, a wedding or a prayer time. The limit is
kept. The explanation is not kept, shown or logged. The word list is broad on purpose: a work
limit quoted a little too short is a smaller fault than a stored illness.
"""

# The curly apostrophe is part of the subject here.
# ruff: noqa: RUF001

from __future__ import annotations

import re
from itertools import pairwise
from typing import Final

from morning_read.text import span_problem

_HEALTH: Final = (
    r"unwell|ill(?!-)|illness\w*|sick\w*|ailing|ailment\w*|health|healthy|medical\w*|medicines?|"
    r"medication\w*|hospital\w*|surger\w+|surgical|(?:an|my|his|her|knee|heart) operation|"
    r"treatments?|chemo\w*|cancer\w*|tumou?r\w*|diabet\w+|depress\w+|anxi\w+|therap\w+|"
    r"counsell?ing|pregnan\w+|ivf|miscarriage|disab\w+|injur\w+|recover\w*|recuperat\w+|"
    r"diagnos\w+|doctors?|asthma\w*|epilep\w+|autis\w+|adhd|burn(?:ed|t)?[- ]?out|"
    r"(?:back|chronic|knee|neck) (?:pain|problem)s?|migraines?|wheelchair|stroke|dialysis|"
    r"covid\w*|mental\w*|bedridden|paraly\w+|fractur\w+|slipped disc|arthritis|kidney|cardiac|"
    r"(?:not|n['’]t) (?:been |been keeping |keeping |doing |feeling |too |so |very )*well|"
    r"nurs(?:e|ing) (?:him|her|them)|sleep disorder|blood pressure|allerg\w+|immun\w+|rehab\w*"
)
_FAMILY: Final = (
    r"father\w*|mother\w*|parent\w*|mums?|moms?|mummy|dads?|daddy|papa|amma|appa|maa|"
    r"sons?|daughters?|child|children|childcare|kids?|bab(?:y|ies)|newborns?|toddlers?|"
    r"wife|husbands?|spouse|(?:my|our) (?:partner|girlfriend|boyfriend|better half)|"
    r"brothers?|sisters?|siblings?|grand(?:father|mother|parent|pa|ma|dad|mum|mom)s?|"
    r"in-?laws?|uncles?|aunt(?:y|ie)?s?|nephews?|nieces?|cousins?|famil(?:y|ies)|"
    r"marri\w+|weddings?|divorc\w+|fianc[eé]+s?|maternity|paternity|parental|caregiv\w+|"
    r"custody|widow\w*|elderly|(?:my|our|your|old|the) folks(?= (?:are|live|at home|back home|need|and i)\b)|(?:my|our) folks|look(?:ing)? after (?:him|her|them)|"
    r"tak(?:e|ing) care of (?:him|her|them)"
)
_BELIEF: Final = (
    r"temples?|church\w*|mosques?|gurudwaras?|gurdwaras?|synagogues?|pray\w*|religi\w+|faith|"
    r"fasting|ramadan|ramzan|namaz|jumm?a|sabbath|puja|pilgrim\w*|hajj|hindu\w*|muslims?|"
    r"islam\w*|christian\w*|sikhs?|jains?|jainism|buddhis\w+|jew(?:s|ish)|castes?|diwali|eid|"
    r"navratri|easter|lent|monastery|ashram|spiritual\w*|halal|kosher"
)
_OTHER: Final = (
    r"passed away|died|dying|deaths?|funeral|griev\w+|grief|bereave\w+|lost my|breakup|"
    r"broke up|gay|lesbian|bisexual|transgender|court case|police|lawsuit|loans?|debts?|"
    r"emis?|bankrupt\w*|personal (?:reasons?|issues?|problems?|matters?|emergency)|abus\w+|"
    r"harass\w+|addict\w+"
)
_PRIVATE: Final = re.compile(rf"(?<!\w)(?:{_HEALTH}|{_FAMILY}|{_BELIEF}|{_OTHER})(?!\w)", re.I)

# Where a clause may end. Splitting too often does no harm: what is kept is joined up again.
_JOINT: Final = re.compile(
    r"[,;:!?()\[\]\n–—]|\.(?!\d)|\s-+\s|(?<!\w)(?:"
    r"because|since|as|so|due to|owing to|thanks to|and|but|(?<!for a )while|until|till|(?<!look )(?<!looking )after|before|"
    r"given|with|near|beside|where|when|who|which|that|following|around|alongside|"
    r"looking after|taking care|caring for|helping|supporting|attending|recovering|"
    r"for(?=\s+(?:my|his|her|their|our|the|a|an|some|medical|health|family|religious|personal))|"
    r"to(?=\s+(?:look|care|be|take|help|support|attend|nurse|visit|stay|live|raise|get|"
    r"recover|have|sort|deal|celebrate|observe|pray|see))"
    r")(?!\w)",
    re.I,
)
_LEAD: Final = re.compile(
    r"^(?:[\s,;:.!?()\-–—\"'“”]+|(?:and|but|so|because|since|as|well|also|then|that|hi|hey|"
    r"hello|(?:ok|okay|yes|yeah)(?=,)|actually|please|oh|where|when|while|which|"
    r"i['’]m|i am|i['’]ve|i have|i['’]d|i|we['’]re|we are|we)(?=[\s,]))",
    re.I,
)
_TAIL: Final = re.compile(
    r"(?:[\s,;:.!?()\-–—\"'“”]+|\s(?:and|but|so|because|since|as|due to|for|to|with|near|"
    r"until|till|after|before|where|when|given|now that|"
    r"to (?:look|be|stay|live|help|support|care|take care|visit)))$",
    re.I,
)


def is_private(text: str) -> bool:
    """Whether a text touches health, family, belief or another private matter."""
    return bool(_PRIVATE.search(text))


def pieces(text: str) -> list[tuple[int, int]]:
    """A text cut at every joint, as offsets that together cover all of it."""
    cuts = [0, *(m.start() for m in _JOINT.finditer(text) if m.start()), len(text)]
    return [(a, b) for a, b in pairwise(cuts) if a < b]


def trim(text: str) -> str:
    """Drop joining words, "I'm" and punctuation at either end."""
    while cut := _LEAD.match(text):
        text = text[cut.end() :]
    while cut := _TAIL.search(text):
        text = text[: cut.start()]
    return text.strip()


def limit_quote(text: str, core: str | None = None) -> tuple[str | None, bool]:
    """The shortest part of `text` that states the work limit, and whether a reason was dropped.

    `core` is the phrase that must stay, such as the city. The result is always an exact part
    of `text`, or None when nothing can be kept without the reason.
    """
    dropped = is_private(text)
    kept = [trim(text)]
    if dropped:
        runs: list[tuple[int, int]] = []
        for start, end in pieces(text):
            if is_private(text[start:end]):
                continue
            if runs and runs[-1][1] == start:
                runs[-1] = (runs[-1][0], end)
            else:
                runs.append((start, end))
        kept = [trim(text[start:end]) for start, end in runs]
    if core is not None:
        kept = [quote for quote in kept if core in quote and not span_problem(quote)] or [core]
    # A phrase can be private only once its halves are joined, so look again.
    kept = [quote for quote in kept if quote and not is_private(quote) and not span_problem(quote)]
    return (max(kept, key=len) if kept else None), dropped
