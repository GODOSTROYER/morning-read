"""A small or inconsistent development change must not be presented as a win."""

import pytest

from evals import dev_results as results


def test_primary_summary_does_not_hide_ties_or_uncertainty():
    def text(d, a, b):
        return results.interpret({"difference": d, "lower": a, "upper": b})

    assert text(0.02, -0.03, 0.08) == "Inconclusive"
    assert text(0.02, 0, 0.08) == "Inconclusive"
    assert text(-0.02, -0.04, 0) == "Inconclusive"
    assert text(0, -0.05, 0.05) == "Tie on the observed mornings"
    assert text(0.03, 0.01, 0.06) == "More useful first choices on this development sample"
    assert text(-0.03, -0.06, -0.01) == "Fewer useful first choices on this development sample"


def test_report_checks_every_morning_and_the_same_locked_rankings():
    change = dict(gained=3, lost=2, both_good=1, both_not_good=4)
    a = dict(good_first=3, good_later_only=2, no_good_choice=4, empty=1, mornings=10)
    b = dict(good_first=4, good_later_only=1, no_good_choice=4, empty=1, mornings=10)
    main = {
        "locked": "key",
        "mornings": 10,
        "first_transitions": change,
        "full": {"first": {"baseline": {"good": 3}, "challenger": {"good": 4}}},
    }
    diag = {"locked": "key", "existing_slates": {"baseline": a, "challenger": b}}
    results.check(main, diag)
    with pytest.raises(ValueError):
        results.check(main, diag | {"locked": "different"})
    for edit in ({"good_first": 3, "good_later_only": 2}, {"no_good_choice": 5}, {"mornings": 11}):
        with pytest.raises(ValueError):
            results.check(main, diag | {"existing_slates": {"baseline": a, "challenger": b | edit}})
    with pytest.raises(ValueError):
        results.check(main | {"first_transitions": change | {"gained": 1, "lost": 4}}, diag)


def test_pairs_with_missing_grades_do_not_enter_agreement_rate():
    raw = {
        "both_good": 4,
        "both_bad": 1,
        "code_good_only": 3,
        "judge_good_only": 2,
        "compared": 10,
        "plain": 5,
        "uncertain": 2,
    }
    line = results.agreement_row("fit", raw)
    assert "5/10" in line and "50.0%" in line and "5/17" not in line
    assert "unavailable" in results.agreement_row("none", dict.fromkeys(raw, 0))
