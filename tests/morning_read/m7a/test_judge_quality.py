"""What the judge's mistakes on known pairs allow, and every sentence the pages may print."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import pytest

from evals import judge_quality as jq
from morning_read.schemas import PlantedPair


@dataclass(frozen=True)
class Answer:
    grade: int | None
    cannot_tell: bool = False


UNSURE = Answer(None, True)
SUFFIX = (
    ", while sending 42.0% of slots and keeping 61.5% of good slate jobs. Same postings and same "
    "five mornings; new postings or new days are not covered."
)
MEASURED = (
    "On 120 invented pairs with known answers, the model judge passed {} of 60 good jobs and "
    "caught {} of 60 bad ones. "
)


def pairs(good: int, bad: int, set_: str = "clear") -> list[PlantedPair]:
    return [
        PlantedPair.model_validate(
            {
                "pair_id": f"{set_[0]}{n:03d}", "set": set_, "answer": "good" if n < good else "bad",
                "person_text": "a", "posting_text": "b", "why_known": "c", "synthetic": True,
            }
        )
        for n in range(good + bad)
    ]  # fmt: skip


def answers(good: Sequence[Answer | None], bad: Sequence[Answer | None]) -> dict[str, Any]:
    return {f"c{n:03d}": answer for n, answer in enumerate([*good, *bad])}


def test_grades_map_to_calls() -> None:
    assert [jq.call(Answer(grade)) for grade in range(4)] == ["bad", "bad", "good", "good"]
    assert (jq.call(UNSURE), jq.call(None)) == ("cannot_tell", "missing")


def test_clear_set_counts_cannot_tell_and_missing_as_wrong() -> None:
    good: list[Answer | None] = [Answer(3)] * 30 + [Answer(2)] * 28 + [UNSURE, Answer(1)]
    bad: list[Answer | None] = (
        [Answer(0)] * 40 + [Answer(1)] * 15 + [UNSURE] * 3 + [None, Answer(2)]
    )
    result = jq.clear_set_quality(pairs(60, 60), answers(good, bad))
    assert (result["specificity"]["right"], result["sensitivity"]["right"]) == (58, 55)
    assert result["specificity"]["value"] == 58 / 60
    assert result["specificity"]["low"] < 58 / 60 < result["specificity"]["high"]
    assert result["calls"] == {
        "good": {"good": 58, "bad": 1, "cannot_tell": 1, "missing": 0},
        "bad": {"good": 1, "bad": 55, "cannot_tell": 3, "missing": 1},
    }
    assert result["row"] == "allowed"


def test_the_clear_set_must_be_whole() -> None:
    with pytest.raises(ValueError, match="59 clear bad pairs"):
        jq.clear_set_quality(pairs(60, 59), {})


# --- the table of EVAL_PLAN section 2.3 ---


@pytest.mark.parametrize("counts", [(57, 51), (60, 60), (57, 60), (60, 51)])
def test_row_allowed(counts: tuple[int, int]) -> None:
    result = jq.consequence(*counts)
    assert result["row"] == "allowed" and result["full_label_verdict"] is True
    assert (result["number_3"], result["number_4"]) == ("published", "full")
    assert result["text"] == (
        MEASURED.format(*counts) + "That is enough to use its grades for a verdict."
    )


@pytest.mark.parametrize("counts", [(56, 51), (51, 60)])
def test_row_dominated_by_judge_error(counts: tuple[int, int]) -> None:
    result = jq.consequence(*counts)
    assert result["row"] == "judge_error" and result["full_label_verdict"] is False
    assert (result["number_3"], result["number_4"]) == ("dominated by judge error", "code")
    assert result["text"] == MEASURED.format(*counts) + (
        "Its grades are not good enough for a verdict. The bad-morning rate is dominated by "
        "judge error, so it is not called supported or unsupported. The effect of the rule "
        "change is shown as scored by code."
    )


@pytest.mark.parametrize("counts", [(50, 60), (60, 50), (0, 0), (52, 50)])
def test_row_withheld(counts: tuple[int, int]) -> None:
    result = jq.consequence(*counts)
    assert result["row"] == "withheld" and result["full_label_verdict"] is False
    assert (result["number_3"], result["number_4"]) == ("withheld", "code")
    assert result["text"] == MEASURED.format(*counts) + (
        "That is too many mistakes, so every result that rests on its grades is withheld. "
        "This page shows results scored by code."
    )


def test_counts_outside_the_set_are_refused() -> None:
    with pytest.raises(ValueError, match="not a count out of 60"):
        jq.quality_row(61, 60)


# --- the table of EVAL_PLAN section 4 ---


def wording(**changes: Any) -> dict[str, str]:
    base: dict[str, Any] = {
        "found_threshold": True, "coverage": 0.42, "observed": 0.08, "low": 0.052, "high": 0.113,
        "gate_good_sends": 500, "cutoff_good_sends": 400, "good_kept": 0.615, "quality": (60, 60),
    }  # fmt: skip
    return jq.stated_risk_wording(**{**base, **changes})


def test_wording_held() -> None:
    assert wording() == {
        "row": "held",
        "text": "Held: stated 10%, observed 8.0% [5.2% to 11.3%]" + SUFFIX,
    }
    assert wording(observed=0.1)["row"] == "held"
    assert wording(observed=0.1 + 1e-17)["row"] == "held"
    assert wording(gate_good_sends=400)["row"] == "held"  # a tie is not "fewer"
    assert wording(quality=None)["row"] == "held"


def test_wording_when_the_cut_off_kept_more() -> None:
    assert wording(cutoff_good_sends=501) == {
        "row": "cutoff_kept_more",
        "text": "Stated 10%. Observed 8.0% [5.2% to 11.3%]. A simple similarity cut-off kept more "
        "good jobs" + SUFFIX,
    }


def test_wording_above_the_target() -> None:
    assert wording(observed=0.12, low=0.09, high=0.15, cutoff_good_sends=501) == {
        "row": "above",
        "text": "Stated 10%. Observed 12.0% [9.0% to 15.0%]. Above the target, but within sampling "
        "error" + SUFFIX,
    }
    assert wording(observed=0.12, low=0.1, high=0.15)["row"] == "above"


def test_wording_not_supported() -> None:
    assert wording(observed=0.15, low=0.12, high=0.18) == {
        "row": "not_supported",
        "text": "Stated risk not supported. Stated 10%. Observed 15.0% [12.0% to 18.0%]" + SUFFIX,
    }


def test_wording_dominated_by_judge_error() -> None:
    for quality in ((51, 51), (56, 60)):
        assert wording(quality=quality, observed=0.15, low=0.12, high=0.18) == {
            "row": "judge_error",
            "text": "Observed 15.0% [12.0% to 18.0%], dominated by judge error. Sending 42.0% of "
            "slots and keeping 61.5% of good slate jobs. Same postings and same five mornings; new "
            "postings or new days are not covered.",
        }


@pytest.mark.parametrize("changes", [{"coverage": 0.149}, {"found_threshold": False}])
def test_wording_not_a_meaningful_test(changes: dict[str, Any]) -> None:
    result = wording(**changes, quality=(52, 60))
    assert result["row"] == "not_meaningful"
    assert result["text"].startswith("Not a meaningful test: almost nothing was sent. Sending ")
    assert result["text"].endswith(SUFFIX.partition(". ")[2])
    assert wording(coverage=0.15)["row"] == "held"


def test_wording_withheld_shows_no_rate() -> None:
    result = wording(quality=(50, 60))
    assert result == {"row": "withheld", "text": jq.consequence(50, 60)["text"]}
    assert "8.0%" not in result["text"]


# --- beside the headline ---


def test_borderline_errors_are_reported_alone() -> None:
    close = pairs(3, 2, "borderline")
    made = {
        "b000": Answer(3),
        "b001": Answer(1),
        "b002": UNSURE,
        "b003": Answer(1),
        "b004": Answer(2),
    }
    kinds = {"b000": "x", "b001": "x", "b002": "y", "b003": "y", "b004": "y"}
    result = jq.borderline_errors([*pairs(1, 1), *close], made, kinds)
    assert (result["all"]["wrong"], result["all"]["n"]) == (3, 5)
    assert result["by_answer"]["good"]["wrong"] == 2 and result["by_answer"]["bad"]["wrong"] == 1
    assert {k: v["wrong"] for k, v in result["by_kind"].items()} == {"x": 1, "y": 2}
    assert result["gates"] is False


def test_kappa_on_repeats() -> None:
    same = [(Answer(n % 4), Answer(n % 4)) for n in range(20)]
    result = jq.repeat_agreement([*same, (UNSURE, Answer(1)), (Answer(1), None)])
    assert result == {"n": 20, "left_out": 2, "same_grade": 20, "kappa": 1.0, "reason": None}
    turned = [(Answer(0), Answer(3)), (Answer(3), Answer(0))]
    assert jq.repeat_agreement(turned)["kappa"] == pytest.approx(-1)
    for rows in ([], [(Answer(2), Answer(2))] * 3):
        result = jq.repeat_agreement(rows)
        assert result["kappa"] is None and result["reason"]


def test_confusion_against_code_labels() -> None:
    rows = [(Answer(3), False), (Answer(1), False), (Answer(0), True), (UNSURE, True), (None, True)]
    assert jq.confusion(rows) == {
        "good": {"good": 1, "bad": 1, "cannot_tell": 0, "missing": 0},
        "bad": {"good": 0, "bad": 1, "cannot_tell": 1, "missing": 1},
    }


def test_cannot_tell_is_split_by_change() -> None:
    result = jq.cannot_tell_rates(
        {"added": [UNSURE, Answer(1), None], "removed": [], "unchanged": [Answer(2)] * 4}
    )
    assert (result["added"]["cannot_tell"], result["added"]["n"]) == (1, 2)
    assert result["added"]["missing"] == 1
    assert result["removed"]["value"] is None
    assert result["unchanged"]["value"] == 0 and result["unchanged"]["high"] > 0
