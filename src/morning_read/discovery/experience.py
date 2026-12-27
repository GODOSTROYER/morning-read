"""Match short, explicit experience minima. Leave free-form job prose for review."""

import math
import re
import sys
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

type Status = Literal["pass", "fail", "unknown"]


@dataclass(frozen=True)
class ExperienceResult:
    status: Status
    explanation: str


@dataclass(frozen=True)
class _Clause:
    status: Status
    explanation: str
    missing: str = ""


_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
_LAUNCH = r"(?:product )?launch(?:es)?"
_MINIMUM = re.compile(
    r"(?P<verb>completed |led )?(?:at least |minimum of )?"
    rf"(?P<number>[0-9]+(?:\.[0-9]+)?|{'|'.join(_WORDS)})\+? "
    r"(?:(?P<leadership>leadership )?(?P<unit>years?|months?)"
    r"(?P<scope> leading(?: a team| teams| migrations| (?:product )?launches)?"
    r"| (?:of |in )?leadership(?: experience)?| (?:of )?experience)?"
    rf"|(?P<completed>completed )?(?P<project>migrations?|{_LAUNCH}))"
)
_PREFERENCE = r"(?:optional|preferred|nice\s+to\s+have)"
_HEADINGS = {"one of:": "or", "all of:": "and"}


def _known(value: float | None, *, whole: bool) -> bool:
    if type(value) is int:
        return 0 <= value < 10**sys.float_info.dig
    return not whole and type(value) is float and math.isfinite(value) and value >= 0


def _combine(parts: list[_Clause], op: str) -> _Clause:
    if not parts:
        raise ValueError
    if len(parts) == 1:
        return parts[0]
    # One met alternative suffices. One unmet mandatory minimum rules out a conjunction.
    order: tuple[Status, ...] = (
        ("pass", "unknown", "fail") if op == "or" else ("fail", "unknown", "pass")
    )
    status = next(s for s in order if any(p.status == s for p in parts))
    detail = f" {op.upper()} ".join(p.explanation for p in parts)
    # Only an unresolved group can still benefit from a question.
    missing = next(p.missing for p in parts if p.missing) if status == "unknown" else ""
    return _Clause(status, f"({detail})", missing)


def check_experience(
    requirement: str | None,
    years: float | None,
    migrations: int | None,
    launches: int | None,
    leadership_years: float | None,
    *,
    migrations_led: int | None = None,
    launches_led: int | None = None,
    migration_lead_months: int | None = None,
    launch_lead_months: int | None = None,
) -> ExperienceResult:
    """Use AND or OR per group, e.g. '(1 migration OR 3 years) AND 1 year leading'.

    Semicolons join independent requirements. Mark individual preferences separately,
    e.g. '3 years required; 2 launches preferred'. Unsupported syntax anywhere makes
    the entire rule unknown. Missing evidence affects only the relevant minimum.
    A multiline list needs an explicit "One of:" or "All of:" heading per group.
    Leading a project, time leading it and completing it need separate evidence.
    """
    if not requirement:
        return ExperienceResult("unknown", "No experience requirement supplied.")
    if len(requirement) > 512:
        return ExperienceResult("unknown", "Experience rule too long for automatic review.")
    if not requirement.strip():
        return ExperienceResult("unknown", "No experience requirement supplied.")

    def minimum(quote: str, *, optional: bool = False) -> _Clause:
        text = " ".join(quote.lower().split())
        if not optional:
            text = re.sub(r"^(?:must have |required: )| required$", "", text)
        match = _MINIMUM.fullmatch(text)
        if not match:
            raise ValueError
        raw = match["number"]
        # Excess precision can round a fractional count down to a whole number.
        if len(raw.replace(".", "")) > sys.float_info.dig:
            raise ValueError
        amount = Fraction(_WORDS.index(raw) if raw in _WORDS else raw)
        whole = True
        value: float | None
        if project := match["project"]:
            if amount.denominator != 1 or (match["verb"] and match["completed"]):
                raise ValueError
            led = match["verb"] == "led "
            if project.startswith("migration"):
                label, value = (
                    ("migrations led", migrations_led) if led else ("migrations", migrations)
                )
            else:
                label, value = ("launches led", launches_led) if led else ("launches", launches)
        else:
            scope = match["scope"] or ""
            if match["verb"] or (match["leadership"] and scope):
                raise ValueError
            if match["unit"].startswith("year"):
                amount *= 12
            if scope.endswith("migrations"):
                label, value = "months leading migrations", migration_lead_months
            elif scope.endswith("launches"):
                label, value = "months leading launches", launch_lead_months
            else:
                whole = False
                amount /= 12
                if match["leadership"] or "lead" in scope:
                    label, value = "leadership years", leadership_years
                else:
                    label, value = "years", years

        source = f"“{quote}”"
        if optional:
            return _Clause("pass", f"{source} optional")
        if value is None or not _known(value, whole=whole):
            return _Clause("unknown", f"{source} unknown", label)
        met = value >= (amount if whole else float(amount))
        detail = f"{source} {'met' if met else 'unmet'} ({label} {value})"
        return _Clause("pass" if met else "fail", detail)

    def expression(clause: str) -> _Clause:
        bare = re.sub(rf"^{_PREFERENCE}:\s+|\s+{_PREFERENCE}$", "", clause, flags=re.I)
        if bare != clause:
            return minimum(bare, optional=True)
        pieces = re.split(r"(\band\b|\bor\b|[()])", clause, flags=re.I)
        tokens = [s.strip() for s in pieces if s.strip()]
        tokens.reverse()

        def group() -> _Clause:
            parts: list[_Clause] = []
            op = ""
            while True:
                if not tokens:
                    raise ValueError
                token = tokens.pop()
                if token == "(":
                    parts.append(group())
                    if not tokens or tokens.pop() != ")":
                        raise ValueError
                else:
                    parts.append(minimum(token))
                if not tokens or tokens[-1] == ")":
                    return _combine(parts, op)
                connector = tokens.pop().lower()
                if connector not in ("and", "or") or (op and op != connector):
                    raise ValueError
                op = connector

        result = group()
        if tokens:
            raise ValueError
        return result

    def bullets(lines: list[str]) -> _Clause:
        groups: list[_Clause] = []
        items: list[_Clause] = []
        op = ""
        indent = ""
        margin = lines[0][: len(lines[0]) - len(lines[0].lstrip())]
        for line in lines:
            if not line.startswith(margin):
                raise ValueError
            line = line.removeprefix(margin)
            heading = line.strip().lower()
            if heading in _HEADINGS:
                if line != line.lstrip():
                    raise ValueError
                if op:
                    groups.append(_combine(items, op))
                op = _HEADINGS[heading]
                items = []
                continue
            bullet = re.fullmatch(r"([ \t]*)[-*•]\s+(.+)", line)
            if not op or not bullet or (items and indent != bullet[1]):
                raise ValueError
            indent = bullet[1]
            items.append(minimum(bullet[2].strip().removesuffix(".")))
        groups.append(_combine(items, op))
        return _combine(groups, "and")

    try:
        lines = [line for line in requirement.splitlines() if line.strip()]
        if lines[0].strip().lower() in _HEADINGS:
            result = bullets(lines)
        else:
            clauses = requirement.strip().removesuffix(".").split(";")
            result = _combine([expression(s.strip()) for s in clauses], "and")
    except ValueError:
        return ExperienceResult("unknown", "Unsupported or ambiguous experience requirement.")
    question = f". How many {result.missing}?" if result.missing else ""
    return ExperienceResult(result.status, result.explanation + question)
