"""Pay stated in a text, by rules. A helper of the rules reader.

An amount counts as pay only if it is in a pay unit ("LPA") or stands near words such as salary,
CTC or stipend, and not near words such as funding, insurance or bonus. Amounts are stored in
whole units of their currency: "18-24 LPA" is 1,800,000 to 2,400,000 INR a year.
"""

# Dashes are matched here on purpose.
# ruff: noqa: RUF001

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final, Literal, cast

from morning_read.fields.passages import Span, quote_around, sentences
from morning_read.schemas import Pay

Period = Literal["year", "month", "week", "day", "hour"]
LAKH: Final = 100_000.0
PER_YEAR: Final[Mapping[str, float]] = {
    "year": 1, "month": 12, "week": 52, "day": 260, "hour": 2080,
}  # fmt: skip
MOST: Final = 1e10

_CODES: Final = (
    "INR|USD|EUR|GBP|SGD|AED|AUD|CAD|JPY|CHF|PLN|SEK|NOK|DKK|CZK|NZD|HKD|ILS|BRL|MXN|ZAR"
)
_SIGNS: Final[Mapping[str, str]] = {
    "₹": "INR", "rs": "INR", "rupees": "INR", "us$": "USD", "$": "USD", "€": "EUR", "£": "GBP",
    "s$": "SGD", "a$": "AUD", "c$": "CAD", "ca$": "CAD", "zł": "PLN",
}  # fmt: skip
_CURRENCY: Final = rf"(?:₹|\bRs\b\.?|US\$|CA\$|[SAC]\$|\$|€|£|zł|\b(?:{_CODES})\b)"
# "80.000" with groups of three is a European way to write 80,000.
_AMOUNT: Final = (
    r"\d{1,3}(?:\.\d{3}){1,2}(?![\d.])|\d{1,3}(?:,\d{2,3}){1,4}(?:\.\d{1,2})?|\d{1,9}(?:\.\d{1,2})?"
)
_SCALE: Final = r"(?:LPA|L\.P\.A\.?|lakhs?|lacs?|crores?|cr|mn|million|k|L)(?![a-z])"
_PER: Final = (
    r"(?:\s?(?:/|per|an?|p\.?)\s?(?P<period>annum|year|yr|month|mo|week|wk|day|hour|hr|a|m)(?![a-z])\.?"
    r"|\s(?P<adverb>annually|yearly|annual|monthly|hourly|weekly|daily))"
)
# "30L+" is thirty or more. "30L + ESOPs", "30L+ESOPs" and "30L + 10% bonus" are thirty and an extra.
_EXTRA: Final = (
    r"(?:esops?|equity|stocks?|shares|rsus?|options|bonus(?:es)?|variable|incentives?|commissions?|"
    r"benefits|perks|performance|joining|retention|pf|gratuity|insurance|medical|health|meals|"
    r"allowances?)\b"
)
_AND_MORE: Final = (
    rf"\+(?!\s?(?:{_EXTRA}|\d))|\s\+(?!\s?(?:\d|(?!(?:per|p\.?a|{_CODES}|rupees)\b)[^\W\d]))"
)
_PAY: Final = re.compile(
    rf"(?P<cap>\b(?:up\s?to|upto|max(?:imum)?(?:\sof)?|under)\s)?"
    rf"(?P<c1>{_CURRENCY})?\s?(?<![\w.,])(?P<a>{_AMOUNT})\s?(?P<s1>{_SCALE})?"
    rf"(?:\s?(?:/|per\s)\s?(?:annum|year|yr|month|hour)(?=\s?(?:-|–|—|to\b|and\b)))?"
    rf"(?:\s?(?:-|–|—|−|\bto\b|\band\b)\s?(?P<c2>{_CURRENCY})?\s?(?P<b>{_AMOUNT})\s?(?P<s2>{_SCALE})?)?"
    rf"(?P<plus>{_AND_MORE})?(?:\s(?P<c3>{_CODES}|rupees)\b)?{_PER}?(?![\w%])",
    re.I,
)
_SCALES: Final[Mapping[str, float]] = {
    "l": LAKH, "lpa": LAKH, "lakh": LAKH, "lac": LAKH, "cr": 1e7, "crore": 1e7, "k": 1e3,
    "mn": 1e6, "million": 1e6,
}  # fmt: skip
_PERIODS: Final[Mapping[str, Period]] = {
    "annum": "year", "year": "year", "yr": "year", "a": "year", "annually": "year",
    "yearly": "year", "annual": "year", "month": "month", "mo": "month", "m": "month",
    "monthly": "month", "week": "week", "wk": "week", "weekly": "week", "day": "day",
    "daily": "day", "hour": "hour", "hr": "hour", "hourly": "hour",
}  # fmt: skip
_ABOUT_PAY: Final = re.compile(
    r"\b(?:salary|salaries|compensation|pay|pays|paid|ctc|package|stipend|remuneration|wages?|base|"
    r"ote|on[- ]target earnings|earn|fixed|budget for (?:the|this) role|offer(?:ing|s)?)\b",
    re.I,
)
_NOT_PAY: Final = re.compile(
    r"\b(?:rais(?:ed|ing)|fund(?:ing|ed|s)|revenues?|valuation|valued|arr|gmv|insurance|insured|cover|"
    r"coverage|allowance|reimburse\w*|referral|quota|aum|assets|transactions?|payments? (?:of|worth)|"
    r"process(?:ed|ing|es)|investors?|series [a-f]|customers?|users?|merchants|deals?|deal size|"
    r"portfolio|learning|wellness|gym|budgets? of|managing budgets?|joining bonus|"
    r"acv|in sales|(?:sales|revenue|annual|monthly|quarterly) targets?|accident|life|\d(?:\.\d)?x|sign[- ]?(?:on|ing) bonus|bonus of|donat\w*|savings?|market|turnover|loans?|relocation)\b",
    re.I,
)
_TARGET: Final = re.compile(r"\b(?<!on[- ])targets?\b", re.I)
_ANNUAL: Final = re.compile(r"\b(?:annual|annually|yearly|ctc|per year|p\.a)\b", re.I)
_MONTHLY: Final = re.compile(r"\b(?:monthly|per month|stipend)\b", re.I)
_FLOOR: Final = re.compile(
    r"\b(?:from|starting (?:at|from)|at least|minimum(?: of)?|min\.?|above)\W{0,2}$", re.I
)


@dataclass(frozen=True)
class StatedPay:
    value: Pay
    quote: str


def _amount(text: str, scale: str | None) -> float:
    word = (scale or "").lower().replace(".", "")
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", text):
        text = text.replace(".", "")
    return round(float(text.replace(",", "")) * _SCALES.get(word.removesuffix("s") or word, 1.0), 2)


def _currency(match: re.Match[str]) -> str | None:
    code = (match["c3"] or "").upper()
    if len(code) == 3:  # "$100,000 CAD": the code says which dollar it is
        return code
    for name in ("c1", "c2", "c3"):
        sign = (match[name] or "").strip().rstrip(".")
        if sign:
            return _SIGNS.get(sign.lower(), sign.upper())
    scale = (match["s2"] or match["s1"] or "").lower().replace(".", "")
    return "INR" if scale.startswith(("lpa", "lakh", "lac", "crore")) else None


def _stands_alone(match: re.Match[str], sentence: str) -> bool:
    """Nothing else is said about the amount, as in "Pune | Full-time | ₹12 lakhs per year"."""
    before = re.split(r"[|•·;\n]", sentence[: match.start()])[-1]
    after = re.split(r"[|•·;\n]", sentence[match.end() :])[0]
    return not re.search(r"\w", before + after)


def _read(match: re.Match[str], sentence: str, heading: str) -> Pay | None:
    """The amount as pay, or None. `heading` is the line above an amount that stands alone."""
    currency = _currency(match)
    if currency is None:
        return None
    first, second = match["s1"] or match["s2"], match["s2"] or match["s1"]
    is_lpa = any((s or "").lower().replace(".", "") == "lpa" for s in (first, second))
    near = sentence[max(0, match.start() - 90) : match.end() + 60]
    if _NOT_PAY.search(near) or _NOT_PAY.search(heading):
        return None
    before = sentence[: match.start()]
    target = list(_TARGET.finditer(before))
    if target and not _ABOUT_PAY.search(before[target[-1].end() :]):
        return None  # "a target of ₹2 crore" is what the job brings in
    about_pay = _ABOUT_PAY.search(f"{heading} {sentence}")
    if not (is_lpa or about_pay or (match["period"] and _stands_alone(match, sentence))):
        return None
    low = _amount(match["a"], first)
    high = _amount(match["b"], second) if match["b"] else low
    if max(low, high) > MOST or high < low or high == 0:
        return None

    word = (match["period"] or match["adverb"] or "").lower()
    period: Period | None = "year" if is_lpa else _PERIODS.get(word)
    if period is None:
        if _MONTHLY.search(near):
            period = "month"
        elif _ANNUAL.search(near) or low >= (2 * LAKH if currency == "INR" else 20_000):
            period = "year"
        else:
            return None  # an amount with no period cannot be compared with anything
    capped = bool(match["cap"]) and not match["b"]
    open_ended = bool(match["plus"]) or (
        not match["b"] and bool(_FLOOR.search(sentence[: match.start()]))
    )
    return Pay(
        min=None if capped else low,
        max=None if open_ended and not capped else high,
        currency=currency,
        period=period,
    )


def read_pay(text: str) -> list[StatedPay]:
    """Every different pay stated in the text, in order. Usually none or one."""
    found: list[StatedPay] = []
    above = ""
    for start, end in sentences(text):
        sentence = text[start:end]
        for match in _PAY.finditer(sentence):
            alone = not re.search(r"\w", sentence[: match.start()] + sentence[match.end() :])
            pay = _read(match, sentence, above if alone else "")
            if pay is None or any(same_pay(pay, other.value) for other in found):
                continue
            core: Span = (start + match.start(), start + match.end())
            quote = quote_around(text, core, (start, end))
            if quote:
                found.append(StatedPay(pay, quote))
        above = sentence
    return found


# --------------------------------------------------------------------------------------
# Comparing
# --------------------------------------------------------------------------------------


def lakh_per_year(pay: Pay) -> tuple[float | None, float | None] | None:
    """Pay as INR lakh a year, or None for another currency."""
    if pay.currency != "INR":
        return None
    return _yearly(pay.min, pay.period, LAKH), _yearly(pay.max, pay.period, LAKH)


def _yearly(amount: float | None, period: str, unit: float = 1.0) -> float | None:
    return None if amount is None else round(amount * PER_YEAR[period] / unit, 4)


def same_pay(one: Pay, other: Pay) -> bool:
    """The same currency and, within 1%, the same yearly amounts."""
    if one.currency != other.currency:
        return False
    pairs = (
        (_yearly(one.min, one.period), _yearly(other.min, other.period)),
        (_yearly(one.max, one.period), _yearly(other.max, other.period)),
    )
    return all(
        a == b or (a is not None and b is not None and abs(a - b) <= 0.01 * max(a, b))
        for a, b in pairs
    )


# --------------------------------------------------------------------------------------
# Structured fields
# --------------------------------------------------------------------------------------


def _structured(low: Any, high: Any, currency: Any, interval: Any) -> Pay | None:
    word = re.search(r"year|annum|annual|month|week|day|hour", str(interval or "").lower())
    if word is None or not isinstance(currency, str):
        return None
    period = _PERIODS.get(word.group())
    amounts = [
        float(n) if isinstance(n, int | float) and not isinstance(n, bool) and n > 0 else None
        for n in (low, high)
    ]
    try:
        return Pay(
            min=amounts[0], max=amounts[1], currency=currency.upper(), period=cast(Period, period)
        )
    except ValueError:
        return None


def lever_pay(salary_range: Any) -> Pay | None:
    """`salaryRange`: min, max, currency, and an interval such as "per-year-salary"."""
    if not isinstance(salary_range, dict):
        return None
    return _structured(*(salary_range.get(k) for k in ("min", "max", "currency", "interval")))


def _list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, list) else []


def ashby_pay(compensation: Any) -> Pay | None:
    """The salary part of `compensation`. Several different salaries give no single answer."""
    if not isinstance(compensation, dict):
        return None
    parts = _list(compensation.get("summaryComponents"))
    if not parts:
        for tier in _list(compensation.get("compensationTiers")):
            parts += _list(tier.get("components")) if isinstance(tier, dict) else []
    found: list[Pay] = []
    for part in parts:
        if isinstance(part, dict) and part.get("compensationType") == "Salary":
            pay = _structured(
                *(part.get(k) for k in ("minValue", "maxValue", "currencyCode", "interval"))
            )
            if pay and not any(same_pay(pay, other) for other in found):
                found.append(pay)
    return found[0] if len(found) == 1 else None
