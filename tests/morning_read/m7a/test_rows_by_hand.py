"""Rows of the report worked out on paper, on the small invented world of `_hand.py`."""

# Letters are jobs. With the judge's grades, `base` (threshold 0.3) sends
#
#     P0  a good (day 1), b bad (day 1), c good (day 2)
#     P1  f bad (day 1), o bad (day 3)
#     P2  q good (day 1), h good (day 5)
#     P3  nothing
#     P4  l good (day 1), m good and n uncertain (day 2)
#
# and the new rule drops c, f and h and adds d and e (bad), g, i and j (good) and k (uncertain).
# By code o is good, and l, n and k are bad.

from __future__ import annotations

from collections.abc import Mapping
from functools import cache
from typing import Any

import numpy as np
import pytest

from evals import judged, run
from evals.run import Contents
from evals.scored import NEW
from morning_read import stats
from morning_read.schemas import MetricRow
from tests.morning_read.m7a import _hand as hand
from tests.morning_read.m7a._hand import MORNINGS, PLACES, Asked, Place, person

ASKED = (
    Asked("d", 0.5, 0), Asked("e", 0.5, 3), Asked("f", 0.5, 1), Asked("g", 0.8, "cannot tell"),
    Asked("i", 0.8, 2), Asked("h", 0.5, "lost", rater="r3"),
)  # fmt: skip
"""People disagree with the judge on "e", which they find good, and on "g", which they cannot tell."""


@cache
def contents() -> Contents:
    drawn, grades = hand.graded(ASKED)
    return run.build(
        hand.world(), "evaluate", corpus_kind="public", judge=hand.judge(), human=grades,
        drawn=drawn, draws=hand.DRAWS,
    )  # fmt: skip


def row(name: str, source: str = "full", made: Contents | None = None) -> MetricRow:
    rows = (made or contents()).metrics
    [found] = [r for r in rows if (r.id, r.label_source) == (name, source)]
    return found


def check(expected: Mapping[str, float], source: str) -> None:
    found = {name: row(name, source).value for name in expected}
    assert found == pytest.approx(dict(expected))


def test_the_world_is_made_up_and_marked() -> None:
    assert contents().synthetic
    assert row("base.threshold", "code").value == row("base.threshold").value == 0.3


# --------------------------------------------------------------------------------------
# Number 4
# --------------------------------------------------------------------------------------


def test_who_gains_and_who_loses() -> None:
    [found] = [c for c in contents().comparisons if (c.role, c.label_source) == ("primary", "full")]
    jobs = {hand.pair(job)[1]: job for job in hand.OWNER}
    listed = [
        (p.person_id, p.d_bad, p.d_good, "".join(sorted(jobs[o] for o in p.changed)))
        for p in found.people
    ]
    assert listed == [
        (person(0), 2, -1, "cde"),  # d and e bad added, c good dropped
        (person(1), -1, 1, "fg"),  # f bad dropped, g good added
        (person(2), 0, -1, "h"),  # h good dropped
        (person(3), 1, 2, "ijk"),  # k uncertain, so bad, and i and j good, all added
    ]
    # base sends 4 bad jobs (b, f, o, n) and 6 good ones (a, c, q, h, l, m) to 5 people.
    assert found.margin_share_of_base.bad == pytest.approx(0.25 / (4 / 5))
    assert found.margin_share_of_base.good == pytest.approx(0.50 / (6 / 5))


def test_the_effects_and_how_they_hold_up() -> None:
    check(
        {
            f"d_bad:{NEW}": (2 - 1 + 0 + 1 + 0) / 5,
            f"d_good:{NEW}": (-1 + 1 - 1 + 2 + 0) / 5,
            # Three empty days in a row: P0, P2, P3 and P4 before, P2 and P4 after.
            f"d_empty3:{NEW}": (2 - 4) / 5,
            f"bad_morning_old:{NEW}": 4 / MORNINGS,  # b, f, o, n
            f"bad_morning_new:{NEW}": 6 / MORNINGS,  # b, o, n, d, e, k
            "base.bad_sends_per_week": 4 / 5,
            "base.good_sends_per_week": 6 / 5,
            f"by_appetite.stated_stretch.d_bad:{NEW}": 2,  # P0
            f"by_appetite.stated_stretch.d_good:{NEW}": -1,
            f"by_appetite.stated_steady.d_bad:{NEW}": (-1 + 0) / 2,  # P1 and P2
            f"by_appetite.stated_steady.d_good:{NEW}": (1 - 1) / 2,
            f"by_appetite.not_stated.d_bad:{NEW}": (1 + 0) / 2,  # P3 and P4
            f"by_appetite.not_stated.d_good:{NEW}": (2 + 0) / 2,
        },
        "full",
    )


@pytest.mark.parametrize(
    ("name", "low", "high"),
    [
        # Bad: +2 in all. Without the employer of d and e 0, without that of f 3.
        ("d_bad.without_one_company", 0 / 5, 3 / 5),
        # d on day 3, e on 4, k on 5, less f on 1. Without day 1 3 are left, without day 3 1.
        ("d_bad.without_one_morning", 1 / 5 * 5 / 4, 3 / 5 * 5 / 4),
        # Good: +1 in all. Without the employer of i and j -1, without that of c or h 2.
        ("d_good.without_one_company", -1 / 5, 2 / 5),
        # g and c on day 2 cancel; i on 3, j on 4, less h on 5. Without day 3 0, without day 5 2.
        ("d_good.without_one_morning", 0 / 5 * 5 / 4, 2 / 5 * 5 / 4),
    ],
)
def test_the_range_without_one_employer_or_one_morning(name: str, low: float, high: float) -> None:
    found = row(f"{name}:{NEW}")
    assert (found.low, found.high) == pytest.approx((low, high))


# --------------------------------------------------------------------------------------
# People's grades of the changed jobs (H2)
# --------------------------------------------------------------------------------------

# A grade stands for 1 / chance jobs: d, e, f and h for 2, g and i for 1.25. The six drawn stand
# for 10.5. The grade of h is lost, so the other five, 8.5, are weighted up by 10.5 / 8.5.
UP = 10.5 / 8.5
BY_PEOPLE = {
    # d bad added, f bad dropped, g uncertain added
    "d_bad": (2 - 2 + 1.25) * UP / 5,
    # e and i good added. Had the lost h been taken as good and dropped, this would be lower.
    "d_good": (2 + 1.25) * UP / 5,
}


@pytest.mark.parametrize("name", ["d_bad", "d_good"])
def test_what_people_say_about_number_4(name: str) -> None:
    found = row(f"{name}:{NEW}", "human")
    assert found.value == pytest.approx(BY_PEOPLE[name])
    assert "6 changed jobs drawn, 5 returned, 1 lost" in str(found.reason)
    assert found.n == 5


# For each person: what the judge says of all their changed jobs, the judge again on the jobs that
# people graded, and the people, both weighted.
W, V = 2 * UP, 1.25 * UP
TERMS = {
    "d_bad": [(2, 2 * W, W), (-1, -W, -W + V), (0, 0, 0), (1, 0, 0), (0, 0, 0)],
    "d_good": [(-1, 0, W), (1, V, 0), (-1, 0, 0), (2, V, V), (0, 0, 0)],
}


@pytest.mark.parametrize("name", ["d_bad", "d_good"])
def test_people_and_the_judge_together_on_number_4(name: str) -> None:
    """Power-tuned PPI: the people's estimate, plus a share of what the judge's sample missed."""
    judge, sampled, people = np.array(TERMS[name], dtype=np.float64).T
    missed = judge - sampled
    assert people.sum() / 5 == pytest.approx(BY_PEOPLE[name])
    share = -np.cov(missed, people, bias=True)[0, 1] / missed.var()
    expected = people.mean() + np.clip(share, 0, 1) * missed.mean()
    assert expected != pytest.approx(BY_PEOPLE[name])
    assert row(f"{name}:{NEW}", "combined").value == pytest.approx(expected)


@pytest.mark.parametrize(
    ("grade", "bad"), [(0, True), (1, True), (2, False), (3, False), ("cannot tell", True)]
)
def test_which_human_grades_count_as_bad(grade: int | str, bad: bool) -> None:
    """2 is "worth a look", so good; "cannot tell" counts as bad, as it does for the judge."""
    drawn, grades = hand.graded([Asked("d", 1.0, grade)])
    counts = judged.Counts("changed jobs", raters=frozenset({"r1"}))
    assert counts.read(drawn.slots, {g.slot_id: g for g in grades}) is bad
    assert (counts.drawn, counts.used) == (1, 1)


def test_one_bad_grade_makes_a_unit_bad_and_a_lost_one_makes_it_unknown() -> None:
    drawn, grades = hand.graded([Asked("d", 1.0, 2), Asked("e", 1.0, 1)])
    by_slot = {g.slot_id: g for g in grades}
    counts = judged.Counts("mornings", raters=frozenset({"r1"}))
    assert counts.read(drawn.slots, by_slot) is True
    del by_slot[drawn.slots[0].slot_id]
    assert counts.read(drawn.slots, by_slot) is None and counts.lost == 1


# --------------------------------------------------------------------------------------
# Morning quality: the gate, the simple ways, the curve and the stress test (by code)
# --------------------------------------------------------------------------------------

SLATE_GOOD = 8  # a c o q h m s v
QUALITY = {
    # bad mornings, bad jobs, good jobs, jobs sent, mornings with a job
    "": (4, 4, 6, 10, 8),  # bad: b f l n
    "send_all.": (10, 10, 8, 18, 15),  # bad: b f y x u t w l n r
    # Similarity above 0.7, the loosest value that is no worse than the gate on the other people:
    # a c o q s are good, and u l n bad.
    "similarity_cutoff.": (3, 3, 5, 8, 8),
    "one_a_day.": (8, 8, 7, 15, 15),  # all but b, n and v, which come second
}


@pytest.mark.parametrize("system", QUALITY)
def test_the_gate_and_the_simple_ways_of_sending(system: str) -> None:
    bad_days, bad, good, jobs, days = QUALITY[system]
    check(
        {
            f"{system}bad_morning_rate": bad_days / MORNINGS,
            f"{system}bad_share_sent": bad / jobs,
            f"{system}good_sends_kept": good / SLATE_GOOD,
            f"{system}coverage": jobs / PLACES,
            f"{system}empty_mornings": 1 - days / MORNINGS,
        },
        "code",
    )


CURVE = {
    # bad mornings, bad jobs, jobs sent, mornings with a job
    "05": (2, 2, 4, 3),  # threshold 0.2: a b q l
    "10": (4, 4, 10, 8),  # 0.3: and c f o h m n
    "15": (8, 8, 15, 13),  # 0.4: and y x w r, bad, and v
    "20": (8, 8, 16, 13),  # 0.5: and s, on the morning of v
    "30": (9, 9, 17, 14),  # 0.6: and t, bad
}


@pytest.mark.parametrize("risk", CURVE)
def test_the_curve_has_the_threshold_of_each_stated_risk(risk: str) -> None:
    bad_days, bad, jobs, days = CURVE[risk]
    check(
        {
            f"risk_curve.{risk}.bad_morning_rate": bad_days / MORNINGS,
            f"risk_curve.{risk}.bad_share_sent": bad / jobs,
            f"risk_curve.{risk}.coverage": jobs / PLACES,
            f"risk_curve.{risk}.empty_mornings": 1 - days / MORNINGS,
        },
        "code",
    )


def test_the_stress_test_uses_days_and_employers_it_had_not_seen() -> None:
    """The threshold from days 1 to 3 and the first half of the employers is 0.4. On days 4 and 5
    the second half has h (good, 0.25), v (good, 0.35), w (bad, 0.35) and s (0.45, held).

    The first half has y and x there, both bad. With today's threshold, 0.3, only h is sent."""
    check({"stress.bad_morning_rate": 1 / 10, "stress.empty_mornings": 7 / 10}, "code")


def test_violations_are_counted_among_the_jobs_sent() -> None:
    """b, e and u are plain violations. u is on both slates and held by both rules."""
    check({"violations_sent": 1 / 10, f"violations_sent:{NEW}": 2 / 13}, "code")


def test_mornings_with_nothing_although_a_good_job_was_open() -> None:
    # Every job is open all week. A good job that was sent before is not missed any more.
    #
    # Sending all: P1 has an empty day 2 with o still to come, P2 days 2 and 4 with h to come, and
    # P3 days 2 to 4 with i and j, which are never offered. P0 is empty on days 3 to 5 and P4 on
    # day 5, after everything good for them was sent: that is no miss.
    # The gate: P1 days 2, 4 and 5, P2 days 2 to 4, P3 all five, P4 days 3 to 5. Only on day 4 of
    # P4 were good jobs, s and v, on the slate and held.
    check(
        {
            "send_all.false_silence": 6 / MORNINGS,
            "send_all.false_silence.by_gate": 0,
            "send_all.false_silence.by_filter": 6 / MORNINGS,
            "false_silence": 14 / MORNINGS,
            "false_silence.by_gate": 1 / MORNINGS,
            "false_silence.by_filter": 13 / MORNINGS,
        },
        "code",
    )


def test_each_group_has_its_own_numbers() -> None:
    """Mornings with a bad job, by the judge: P0 1, P1 2, P4 1. Jobs sent: 3, 2, 2, 0 and 3.

    P1 has exactly 3 years and P4 exactly 7, the lowest of their bands."""
    who = {
        "by_role_family.software": (1, 3, 1), "by_role_family.data_ml": (2, 2, 1),
        "by_role_family.product": (0, 2, 1), "by_role_family.gtm": (1, 3, 2),
        "by_experience.0-2": (1, 3, 1), "by_experience.3-6": (2, 2, 1),
        "by_experience.7-12": (1, 5, 2), "by_experience.13+": (0, 0, 1),
    }  # fmt: skip
    for name, (bad_days, jobs, people) in who.items():
        check(
            {
                f"{name}.bad_morning_rate": bad_days / (5 * people),
                f"{name}.coverage": jobs / (15 * people),
            },
            "full",
        )


# --------------------------------------------------------------------------------------
# The judge's errors
# --------------------------------------------------------------------------------------


def test_the_two_rates_of_the_judge_are_not_swapped() -> None:
    check({"judge.specificity": 58 / 60, "judge.sensitivity": 51 / 60}, "full")


def test_the_range_if_the_judge_errs_uses_each_rate_in_its_place() -> None:
    # (person, day from 0, called bad, plainly bad) of the ten jobs that base sends
    sent = [
        (0, 0, False, False), (0, 0, True, True), (0, 1, False, False),  # a b c
        (1, 0, True, False), (1, 2, True, False),  # f o
        (2, 0, False, False), (2, 4, False, False),  # q h
        (4, 0, False, False), (4, 1, False, False), (4, 1, True, False),  # l m n
    ]  # fmt: skip
    draws = hand.DRAWS.rates, hand.DRAWS.seed

    def between(bad_caught: int, good_passed: int) -> Any:
        columns = zip(*sent, strict=True)
        return stats.corrected_range(*columns, 5, (bad_caught, 60), (good_passed, 60), *draws)

    expected, swapped = between(51, 58), between(58, 51)
    found = row("bad_morning_rate.if_judge_errs")
    assert found.value == pytest.approx(4 / MORNINGS)
    assert (found.low, found.high) == pytest.approx((expected.low, expected.high))
    assert (found.low, found.high) != pytest.approx((swapped.low, swapped.high))


def test_how_the_answers_of_the_judge_fell() -> None:
    """The slates of base hold 18 jobs. b and u are plainly bad, so 16 were judged: 8 good by code
    (a c h m o q s v) and 8 bad (f l n r t w x y)."""
    by_code = {
        "good": {"good": 6, "bad": 1, "cannot_tell": 0, "missing": 1},  # o bad, v missing
        "bad": {"good": 1, "bad": 5, "cannot_tell": 1, "missing": 1},  # l good, n unsure, t missing
    }
    check(
        {
            f"judge.confusion.code_{label}.judge_{said}": n
            for label, by_answer in by_code.items()
            for said, n in by_answer.items()
        }
        | {
            "labels.slate_jobs.cannot_tell": 1 / 16,
            "labels.slate_jobs.missing": 2 / 16,
            # One job for each of the 39, and one more that the judge was not asked about.
            "labels.calibration_jobs.missing": 1 / 40,
            "judge.cannot_tell.added": 1 / 5,  # k of d g i j k; e is plainly bad
            "judge.cannot_tell.removed": 0,  # c f h
            "judge.cannot_tell.unchanged": 1 / 6,  # n of a l m n o q; b is plainly bad
        },
        "full",
    )


@pytest.mark.parametrize(
    ("alike", "sentence"),
    [
        ("", "Held: stated 10%, observed 4.0% ["),
        ("fhm", "A simple similarity cut-off kept more good jobs"),
    ],
)
def test_the_sentence_counts_the_good_jobs_of_each_way(alike: str, sentence: str) -> None:
    """Here the judge finds all that base sends good but b, and P3 gets two good jobs more. The
    gate then sends 11 good jobs of the 12 on the slates, all but s. The cut-off at 0.7 sends 9,
    without f, h and m. If the search liked those three as well, it would send 12."""
    spare = (Place(3, 2, "p1", 0.25, 0.9), Place(3, 3, "p2", 0.25, 0.9))
    base = [p._replace(similar=0.9) if p.job in alike else p for p in (*hand.BASE, *spare)]
    made = run.build(
        hand.world(base, base), "evaluate", corpus_kind="public",
        judge=hand.judge(dict.fromkeys("folmn", 3)), draws=hand.DRAWS,
    )  # fmt: skip
    found = row("bad_morning_rate", made=made)
    assert found.value == pytest.approx(1 / MORNINGS) and found.status == "ok"
    assert row("good_sends_kept", made=made).value == pytest.approx(11 / 12)
    cut = row("similarity_cutoff.good_sends_kept", made=made)
    assert cut.value == pytest.approx((9 + len(alike)) / 12)
    assert sentence in str(found.reason)
    # 12 of 75 places
    assert "while sending 16.0% of slots and keeping 91.7% of good slate jobs" in str(found.reason)
