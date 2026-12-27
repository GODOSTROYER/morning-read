"""Check the separate fresh-card stress test on tiny, invented examples."""

from collections import Counter

import numpy as np
import pytest

from evals import dev_profiles as fresh
from morning_read.config import load_settings
from morning_read.hashing import number


def examples():
    before = np.array(
        [
            [[0, 1, 2], [-1, -1, -1]],
            [[0, 1, -1], [0, -1, 1]],
            [[0, 1, 2], [0, 1, 2]],
        ]
    )
    after = before.copy()
    after[0, 0] = [1, 0, 2]
    after[1, 0] = [1, 0, -1]
    after[2, 0] = [1, 2, 0]
    bad = np.array([[True, False, True], [False, True, False], [True, False, True]])
    hard = np.zeros_like(bad)
    hard[0, 0] = True
    return before, after, bad, hard, ["a", "a", "b"]


def test_first_choices_include_empty_mornings_and_directions_by_person():
    row = fresh.summarize(*examples())
    assert row["mornings"] == 6 and row["empty"] == 1
    assert row["changed"] == 3 and row["gained"] == 2 and row["lost"] == 1
    assert row["good"] == [2, 3] and row["plain"] == [1, 0]
    assert row["all_good"] == 5
    change = row["change"]
    assert change["difference"] == pytest.approx(1 / 6)
    assert (change["better"], change["worse"], change["tied"]) == (2, 1, 0)
    assert row["bands"]["a"] == {"mornings": 4, "good": [2, 2]}
    assert row["bands"]["b"] == {"mornings": 2, "good": [0, 1]}
    assert change["lower"] < 0 < change["upper"]
    text = fresh.render(row)
    assert "Inconclusive" in text and "2/6" in text and "3/6" in text
    assert "code" in text and "human" in text


def test_same_morning_gain_and_loss_in_a_week_cancel():
    a = np.array([[[0, 1, -1], [2, 3, -1]]])
    b = a[:, :, [1, 0, 2]]
    bad = np.array([[True, False, False, True]])
    row = fresh.summarize(a, b, bad, np.zeros_like(bad), ["a"])
    assert row["gained"] == row["lost"] == row["change"]["tied"] == 1
    assert row["change"]["better"] == row["change"]["worse"] == 0


@pytest.mark.parametrize(
    "mutation", ["replace", "move_empty", "duplicate", "out_of_bounds", "wrong_bands"]
)
def test_must_preserve_each_morning_and_keep_axes_aligned(mutation):
    a, b, bad, hard, bands = examples()
    if mutation == "replace":
        b[1, 0, 0] = 2
    elif mutation == "move_empty":
        b[1, 0] = [-1, 0, 1]
    elif mutation == "duplicate":
        a[0, 0] = b[0, 0] = [0, 0, 1]
    elif mutation == "out_of_bounds":
        a[0, 0, 2] = b[0, 0, 2] = 3
    else:
        bands.pop()
    with pytest.raises(ValueError):
        fresh.summarize(a, b, bad, hard, bands)


def test_draw_is_reproducible_balanced_and_namespaced_away_from_the_release():
    s = load_settings({})
    assert fresh.SIZE == 1000
    assert number("fresh-profiles", "ee26a26e3d7e20103c7ac375f000850012c9e83a") == fresh.SEED
    cards, bands = fresh.draw(s, 20, 43)
    assert (cards, bands) == fresh.draw(s, 20, 43)
    assert cards != fresh.draw(s, 20, 44)[0]
    assert len({c.person_id for c in cards}) == 20
    assert all(c.person_id.startswith("w") and c.split is None for c in cards)
    assert Counter(bands) == {"0-2": 5, "3-6": 5, "7-12": 5, "13+": 5}
    assert Counter(c.role_family for c in cards) == {
        "software": 8,
        "product": 4,
        "gtm": 4,
        "data_ml": 4,
    }


def test_bootstrap_preserves_the_design_cells_and_resamples_weeks():
    # Opposite changes in equally sized groups cannot produce a gain by changing the mix.
    delta = np.array([1, -1, 1, -1])
    groups = [("data", "0-2"), ("gtm", "0-2"), ("data", "0-2"), ("gtm", "0-2")]
    fixed = fresh.paired(delta, 5, groups)
    assert fixed["lower"] == fixed["upper"] == fixed["difference"] == 0
    mixed = fresh.paired(delta, 5, [("data", "0-2")] * len(delta))
    assert mixed["lower"] < 0 < mixed["upper"]
    assert mixed == fresh.paired(delta, 5, [("data", "0-2")] * len(delta))
    with pytest.raises(ValueError):
        fresh.paired(delta, 5, groups[:-1])


def test_report_explains_what_the_code_flags_and_keeps_small_changes_visible():
    row = fresh.summarize(*examples())
    row["change"].update(difference=0.0004, lower=0.0002, upper=0.0006)
    text = fresh.render(row)
    assert "+0.04 pp [+0.02, +0.06]" in text
    assert "more than a year" in text and "experience band" in text
    assert "Fewer useful" not in text
    row["change"].update(difference=-0.0004, lower=-0.0006, upper=-0.0002)
    assert "Fewer useful" in fresh.render(row)


def test_a_cap_that_couples_different_people_is_rejected():
    base = fresh.dev_rank.load_policy(load_settings({}).policies / "base.yaml")
    fresh.independent(base)
    limited = base.exposure.model_copy(update={"panel_cap_per_opening": 12})
    with pytest.raises(ValueError, match="cap"):
        fresh.independent(base.model_copy(update={"exposure": limited}))
