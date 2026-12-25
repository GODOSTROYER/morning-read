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
    r"hiv|(?-i:AIDS)|lupus|bipolar|pcos|pcod|endometriosis|thyroid\w*|hypertension|schizo\w+|"
    r"ptsd|ocd|parkinson\w*|alzheimer\w*|dementia|sclerosis|hepatitis|tuberculosis|crohn\w*|ibs|"
    r"psoriasis|eczema|vertigo|insomnia|sciatica|scoliosis|spondyl\w+|transplant\w*|"
    r"menopaus\w+|menstrua\w+|infertil\w+|abortion\w*|dyslexi\w*|deaf|blind|disorder\w*|"
    r"disease\w*|syndrome\w*|infection\w*|chronic\w*|"
    r"crutch\w*|walking stick|impair\w*|hearing (?:aids?|loss|problems?)|hard of hearing|eyesight|"
    r"(?:poor|low|weak|bad|partial) vision|(?:limited|reduced|poor) mobility|limp|prosthe\w+|"
    r"amput\w+|pals(?:y|ies)|polio|seizures?|glaucoma|cataracts?|an(?:a)?emi\w+|ulcers?|colitis|"
    r"gastri\w+|hernia|gout|fibromyalgia|osteo\w+|insulin|obes\w+|dizz\w+|stammer\w*|"
    r"stutter\w*|panic attacks?|trauma\w*|hormon\w+|"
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
    r"catholic\w*|protestant\w*|parsis?|zoroastrian\w*|atheis\w+|dalits?|brahmins?|adivasis?|obc|"
    r"baptists?|lutheran\w*|methodists?|pentecostal\w*|evangelical\w*|orthodox|mormons?|sunnis?|"
    r"shias?|sufis?|vaishnav\w*|jehovah\w*|shabbat|shabbos|worship\w*|bible|quran|gurbani|satsang|"
    r"kirtan|priests?|pastors?|imams?|christmas|muharram|karva chauth|"
    r"scheduled (?:caste|tribe)|navratri|easter|lent|monastery|ashram|spiritual\w*|halal|kosher"
)
_OTHER: Final = (
    r"passed away|died|dying|deaths?|funeral|griev\w+|grief|bereave\w+|lost my|breakup|"
    r"broke up|trans|queer|lgbt\w*|non-?binary|gay|lesbian|bisexual|transgender|court case|police|lawsuit|loans?|debts?|"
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


# Where a reason starts, whatever it turns out to be: no list of words can hold them all.
_WORKY: Final = (
    r"(?:(?:next|new|current|present|own|first|last) )?(?:jobs?|roles?|work|works|career|level|"
    r"team|teams|skills?|skillset|experience|profile|background|field|position|side|part|money|pay|"
    r"salary|ctc|move|search|next|current|needs?|preferences?|commute|office|company|employer|"
    r"manager|laptop|time|own|notice)\b"
)
_NOT_A_STATE: Final = (
    r"(?:in|on|at|to|from|a part|part|fully|full|remote|hybrid|on-?site|office|able|asked|told|"
    r"forced|paid|sent|moved|said|honest|there|here|close|near|open|flexible|the|picky|based|"
    r"called|made|away|stuck|only|so|too|very|clear|specific|realistic|fussy|an? (?:\w+ )?"
    r"(?:engineer|developer|manager|analyst|designer|scientist|lead|fresher|contractor|intern))\b"
)
# "Only Pune as I live there" and "as I said" explain nothing private.
_PLAIN_REASON: Final = (
    r"(?:(?:already|also|really|just|still|now|only|do|don['’]t|do not|can|can['’]t|cannot|would|"
    r"['’]d|will|['’]ll|won['’]t|may|might) )*"
    r"(?:said|say|mentioned|told|wrote|think|believe|know|understand|see|live|stay|work|worked|earn|"
    r"make|get paid|want|wish|prefer|like|love|enjoy|hope|plan|expect|need|moved|move|relocate|"
    r"commute|travel|drive|own|rent|speak|studied|study|graduated|joined|started|finished|build|built|"
    r"code|manage|lead|led|learn|switch\w*|chang\w+|could|can|applied|looked|find|found|"
    r"began|begin|start|grow|grew|run|ran|handle\w*|spen[dt]|held|took|take|set|ship\w*|sold|sell|"
    r"report\w*|train\w*|focus\w*|speciali[sz]\w*|teach|taught|write|test|design\w*|develop\w*|"
    r"have (?:\d|\w+ (?:years|months)|experience|worked|a (?:job|house|home|flat|car)))\b"
)
_OPENERS: Final = (
    rf"due to|because of|owing to|on account of|(?:for|with) my(?! {_WORKY})|"
    rf"because (?:my(?! {_WORKY})|our|i['’]m|i['’]ve|i (?:am|have|had|got|suffer|was)|i['’]ve got)"
    rf"(?! (?:only|just|not|looking|open|willing|happy)\b)|being (?!{_NOT_A_STATE})"
)
_FIRST_PERSON: Final = (
    rf"(?<!far )(?<!well )(?<!long )(?<!soon )(?<!much )(?:as|since|because) i"
    rf"(?:['’]m (?!{_NOT_A_STATE}|(?:currently|already|now|moving|looking|willing|happy|not)\b)|"
    rf"['’]ve (?!(?:\w+ )?(?:worked|been|moved|lived|\d))|"
    rf" (?!{_PLAIN_REASON}|(?:am|was) (?:{_NOT_A_STATE}|(?:currently|already|now|moving|looking)\b)))"
)
_ENDS: Final = r"[^,;:.!?\n]*?(?=[,;:.!?\n]|$|\s(?:(?:and|but|so)\s)?(?:i|i['’](?:d|m|ll|ve)|only|please|we)\s)"
_REASON: Final = re.compile(rf"(?<!\w)(?:{_OPENERS})(?!\w)?{_ENDS}", re.I)
_TYPED_REASON: Final = re.compile(rf"(?<!\w)(?:{_OPENERS}|{_FIRST_PERSON})(?!\w)?{_ENDS}", re.I)
"""Also "as I ...", "since I ...". It came after the invented people were frozen, and what was
read from their conversations does not change, so it holds for typed messages only."""


def reasons(text: str, *, typed: bool = True) -> list[tuple[int, int]]:
    """Stretches that explain a limit: "due to ...", "with my ...", "being ...".

    `typed` is false for a turn of a frozen conversation.
    """
    return [m.span() for m in (_TYPED_REASON if typed else _REASON).finditer(text)]


def parts(text: str, *, typed: bool = True) -> list[tuple[int, int, bool]]:
    """A text cut at every joint, each part with whether it must not be kept."""
    hidden = reasons(text, typed=typed)
    cuts = {0, len(text), *(cut for piece in pieces(text) for cut in piece)}
    cuts |= {cut for span in hidden for cut in span}
    return [
        (a, b, is_private(text[a:b]) or any(start <= a and b <= end for start, end in hidden))
        for a, b in pairwise(sorted(cuts))
    ]


def is_private(text: str) -> bool:
    """Whether a text touches health, family, belief or another private matter."""
    return bool(_PRIVATE.search(text))


def has_reason(text: str, *, typed: bool = True) -> bool:
    """Whether anything in a text must not be kept."""
    return is_private(text) or bool(reasons(text, typed=typed))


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


def limit_quote(
    text: str, core: str | None = None, *, typed: bool = True
) -> tuple[str | None, bool]:
    """The shortest part of `text` that states the work limit, and whether a reason was dropped.

    `core` is the phrase that must stay, such as the city. The result is always an exact part
    of `text`, or None when nothing can be kept without the reason.
    """
    cut = parts(text, typed=typed)
    dropped = has_reason(text, typed=typed)
    kept = [trim(text)]
    if dropped:
        runs: list[tuple[int, int]] = []
        for start, end, private in cut:
            if private:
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
