"""How far the judge can be trusted, and the exact words that follow from it.

Pure functions. They take grades and known answers and return plain dictionaries for the report.
Rules: docs/EVAL_PLAN.md section 2.3 (judge quality) and section 4 (wording of the stated risk).

A job graded 2 or 3 is one the judge would send; 0 or 1, one it would not. An answer of
`cannot_tell`, or none at all, counts as wrong whatever the truth is.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Final, Literal, Protocol

from morning_read.schemas import PlantedPair
from morning_read.stats import quadratic_kappa, wilson

Row = Literal["allowed", "judge_error", "withheld"]
Call = Literal["good", "bad", "cannot_tell", "missing"]
CALLS: Final[tuple[Call, ...]] = ("good", "bad", "cannot_tell", "missing")

PER_ANSWER: Final = 60
SPECIFIC_ENOUGH: Final = 57
LOWEST: Final = 51
ALPHA: Final = 0.10
LEAST_COVERAGE: Final = 0.15
EPS: Final = 1e-9


class Graded(Protocol):
    @property
    def grade(self) -> int | None: ...
    @property
    def cannot_tell(self) -> bool: ...


def call(answer: Graded | None) -> Call:
    if answer is None:
        return "missing"
    if answer.grade is None:
        return "cannot_tell"
    return "good" if answer.grade >= 2 else "bad"


# --------------------------------------------------------------------------------------
# Planted pairs
# --------------------------------------------------------------------------------------


def _rate(right: int, n: int) -> dict[str, Any]:
    low, high = wilson(right, n)
    return {"right": right, "n": n, "value": right / n, "low": low, "high": high}


def clear_set_quality(
    pairs: Iterable[PlantedPair], answers: Mapping[str, Graded | None]
) -> dict[str, Any]:
    """Specificity (good jobs passed) and sensitivity (bad jobs caught) on the 120 clear pairs."""
    calls: dict[str, list[Call]] = {"good": [], "bad": []}
    for pair in pairs:
        if pair.set == "clear":
            calls[pair.answer].append(call(answers.get(pair.pair_id)))
    for answer, made in calls.items():
        if len(made) != PER_ANSWER:
            raise ValueError(f"{len(made)} clear {answer} pairs, expected {PER_ANSWER}")
    specificity = calls["good"].count("good")
    sensitivity = calls["bad"].count("bad")
    result = consequence(specificity, sensitivity)
    good, bad = (calls[answer].count("missing") for answer in ("good", "bad"))
    if good or bad:
        result["text"] += (
            f" {good} of the {PER_ANSWER} good and {bad} of the {PER_ANSWER} bad planted pairs"
            " have no answer from the judge and count as mistakes."
        )
    return {
        "specificity": _rate(specificity, PER_ANSWER),
        "sensitivity": _rate(sensitivity, PER_ANSWER),
        "calls": {answer: {c: made.count(c) for c in CALLS} for answer, made in calls.items()},
        **result,
    }


def quality_row(specificity: int, sensitivity: int) -> Row:
    """Which row of the table in section 2.3 applies, from counts out of 60."""
    for count in (specificity, sensitivity):
        if not 0 <= count <= PER_ANSWER:
            raise ValueError(f"{count} is not a count out of {PER_ANSWER}")
    if specificity < LOWEST or sensitivity < LOWEST:
        return "withheld"
    return "allowed" if specificity >= SPECIFIC_ENOUGH else "judge_error"


def consequence(specificity: int, sensitivity: int) -> dict[str, Any]:
    """What the row means for the pages, with its text."""
    row = quality_row(specificity, sensitivity)
    measured = (
        f"On 120 invented pairs with known answers, the model judge passed {specificity} of 60 "
        f"good jobs and caught {sensitivity} of 60 bad ones."
    )
    then = {
        "allowed": "That is enough to use its grades for a verdict.",
        "judge_error": (
            "Its grades are not good enough for a verdict. The bad-morning rate is dominated by "
            "judge error, so it is not called supported or unsupported. The effect of the rule "
            "change is shown as scored by code."
        ),
        "withheld": (
            "That is too many mistakes, so every result that rests on its grades is withheld. "
            "This page shows results scored by code."
        ),
    }[row]
    return {
        "row": row,
        "full_label_verdict": row == "allowed",
        "number_3": {
            "allowed": "published",
            "judge_error": "dominated by judge error",
            "withheld": "withheld",
        }[row],
        "number_4": "full" if row == "allowed" else "code",
        "text": f"{measured} {then}",
    }


def borderline_errors(
    pairs: Iterable[PlantedPair],
    answers: Mapping[str, Graded | None],
    kinds: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Error rates on the close calls. They are reported alone and decide nothing.

    `kinds` may name the sort of close call per pair id (`evals.planted.design`).
    """
    close = [pair for pair in pairs if pair.set == "borderline"]
    wrong = {pair.pair_id: call(answers.get(pair.pair_id)) != pair.answer for pair in close}

    def errors(ids: Sequence[str]) -> dict[str, Any]:
        count = sum(wrong[pair_id] for pair_id in ids)
        low, high = wilson(count, len(ids))
        return {"wrong": count, "n": len(ids), "value": count / len(ids), "low": low, "high": high}

    split: dict[str, dict[str, list[str]]] = {"by_answer": {}, "by_kind": {}}
    for pair in close:
        split["by_answer"].setdefault(pair.answer, []).append(pair.pair_id)
        if kinds is not None:
            split["by_kind"].setdefault(kinds[pair.pair_id], []).append(pair.pair_id)
    return {
        "all": errors([pair.pair_id for pair in close]) if close else None,
        **{
            name: {part: errors(ids) for part, ids in sorted(parts.items())}
            for name, parts in split.items()
        },
        "gates": False,
    }


# --------------------------------------------------------------------------------------
# Repeats, code labels and "cannot tell"
# --------------------------------------------------------------------------------------


def repeat_agreement(repeats: Iterable[tuple[Graded | None, Graded | None]]) -> dict[str, Any]:
    """Quadratic-weighted kappa over pairs judged twice. A pair without two grades is counted
    and left out, because `cannot_tell` has no place on the scale."""
    both, left_out, same = [], 0, 0
    for first, second in repeats:
        if first is None or second is None or first.grade is None or second.grade is None:
            left_out += 1
            continue
        both.append((first.grade, second.grade))
        same += first.grade == second.grade
    result: dict[str, Any] = {"n": len(both), "left_out": left_out, "same_grade": same}
    if not both:
        return {**result, "kappa": None, "reason": "no pair has two grades"}
    kappa = quadratic_kappa([a for a, _ in both], [b for _, b in both])
    if math.isnan(kappa):
        return {**result, "kappa": None, "reason": "every grade was the same"}
    return {**result, "kappa": kappa, "reason": None}


def confusion(rows: Iterable[tuple[Graded | None, bool]]) -> dict[str, dict[str, int]]:
    """Judge against code labels: `table[code label][judge's call]`. Each row is an answer and
    whether the code label is bad."""
    table: dict[str, dict[str, int]] = {
        label: {made: 0 for made in CALLS} for label in ("good", "bad")
    }
    for answer, code_bad in rows:
        table["bad" if code_bad else "good"][call(answer)] += 1
    return table


def cannot_tell_rates(
    changes: Mapping[Literal["added", "removed", "unchanged"], Iterable[Graded | None]],
) -> dict[str, dict[str, Any]]:
    """How often the judge could not tell, separately for jobs a rule change added, removed and
    left alone. Pairs with no answer are counted beside the rate, not in it."""
    out = {}
    for name in ("added", "removed", "unchanged"):
        made = [call(answer) for answer in changes[name]]
        n, count = len(made) - made.count("missing"), made.count("cannot_tell")
        low, high = wilson(count, n) if n else (None, None)
        out[name] = {
            "cannot_tell": count,
            "n": n,
            "value": count / n if n else None,
            "low": low,
            "high": high,
            "missing": made.count("missing"),
        }
    return out


# --------------------------------------------------------------------------------------
# Wording of the stated risk
# --------------------------------------------------------------------------------------


def percent(share: float) -> str:
    return f"{100 * share:.1f}%"


PROMISE: Final = (
    "On average over repeated draws of the 80 calibration people and over new people drawn from "
    "the same generator, on these same postings and these same five mornings, for this label "
    "source, not counting closed jobs."
)
"""What the stated risk promises, in the words of SPEC section 5."""
ONE_DRAW: Final = (
    "The published threshold comes from one draw of the 80, and in simulation some thresholds "
    "have a true rate above 10%."
)
"""Stands beside the promise wherever it is printed, with the simulated share."""


def suffix(coverage: float, good_kept: float) -> str:
    return (
        f", while sending {percent(coverage)} of slots and keeping {percent(good_kept)} of good "
        "slate jobs. Same postings and same five mornings; new postings or new days are not "
        "covered."
    )


def stated_risk_wording(
    *,
    found_threshold: bool,
    coverage: float,
    observed: float,
    low: float,
    high: float,
    gate_good_sends: int,
    cutoff_good_sends: int,
    good_kept: float,
    quality: tuple[int, int] | None,
) -> dict[str, str]:
    """The sentence for number 3: the first row of the table in section 4 that applies.

    `quality` is (specificity, sensitivity) as counts out of 60, or None when no model judged.
    `coverage` and `good_kept` are shares. The interval is the 95% interval of `observed`.
    """
    row, text = _risk_row(
        found_threshold, coverage, observed, low, high, gate_good_sends < cutoff_good_sends, quality
    )
    if row == "withheld":
        return {"row": row, "text": text}
    tail = suffix(coverage, good_kept)
    if text.endswith("."):  # a sentence of its own, so the table's words stay as they are
        tail = " S" + tail.removeprefix(", while s")
    return {"row": row, "text": text + tail}


def _risk_row(
    found_threshold: bool,
    coverage: float,
    observed: float,
    low: float,
    high: float,
    cutoff_kept_more: bool,
    quality: tuple[int, int] | None,
) -> tuple[str, str]:
    judge = None if quality is None else quality_row(*quality)
    if judge == "withheld" and quality is not None:
        return "withheld", str(consequence(*quality)["text"])
    if not found_threshold or coverage < LEAST_COVERAGE - EPS:
        return "not_meaningful", "Not a meaningful test: almost nothing was sent."
    stated = percent(ALPHA).replace(".0%", "%")
    seen = f"{percent(observed)} [{percent(low)} to {percent(high)}]"
    if judge == "judge_error":
        return "judge_error", f"Observed {seen}, dominated by judge error."
    if low > ALPHA + EPS:
        return "not_supported", (f"Stated risk not supported. Stated {stated}. Observed {seen}")
    if observed > ALPHA + EPS:
        return "above", (
            f"Stated {stated}. Observed {seen}. Above the target, but within sampling error"
        )
    if cutoff_kept_more:
        return "cutoff_kept_more", (
            f"Stated {stated}. Observed {seen}. A simple similarity cut-off kept more good jobs"
        )
    return "held", f"Held: stated {stated}, observed {seen}"
