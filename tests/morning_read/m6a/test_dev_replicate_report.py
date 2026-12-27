"""Any claim about ordering must use the second pool's results and limitations."""

from copy import deepcopy

from evals import dev_results as results


def test_optimistic_scenario_does_not_replace_primary_numbers():
    row = {
        "slots": 50,
        "baseline": {"good": 15, "uncertain": 4, "plain": 2},
        "challenger": {"good": 17, "uncertain": 1, "plain": 4},
    }
    original = deepcopy(row)
    note = results.uncertainty_note(row)
    assert "19/50" in note and "18/50" in note and "\N{MINUS SIGN}2.0 pp" in note
    assert "scenario" in note and row == original


def test_replication_does_not_pool_results_or_call_a_tie_an_improvement():
    extra = {
        "people": 2,
        "coverage": {
            "drawn": 8,
            "graded": 6,
            "plain": 1,
            "unavailable": 1,
            "cannot_tell": 0,
            "exhausted": 0,
        },
        "first": {
            "slots": 10,
            "baseline": {"good": 2, "empty": 3},
            "challenger": {"good": 2, "empty": 3},
            "good_share_change": {
                "difference": 0,
                "lower": -0.2,
                "upper": 0.2,
                "better": 1,
                "worse": 1,
                "tied": 0,
            },
        },
        "sensitivity": {"switched": 2, "lower": -1, "upper": 1, "unsupported": 1},
        "transitions": {"gained": 1, "lost": 1},
    }
    text = results.replication(extra)
    assert "Tie on the observed mornings" in text
    assert "2/10" in text and "first choices" in text and "3 empty" in text
    assert "fitting profiles" in text and "different jobs" in text and "\N{MINUS SIGN}1" in text
