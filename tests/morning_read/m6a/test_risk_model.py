"""The feature allowlist and the logistic model (docs/ARCHITECTURE.md section 7)."""

from __future__ import annotations

import re

import numpy as np
import pytest

from morning_read import risk

from ._engine_world import ROOT

# SPEC R8, with other words for the same things. A feature name is split into whole words.
PROTECTED = {
    "name", "names", "pronoun", "pronouns", "college", "colleges", "university", "school",
    "gender", "sex", "religion", "caste", "nationality", "marital", "married", "parental",
    "children", "ethnicity", "race", "disability", "health", "birth", "dob", "language",
    "photo", "surname", "gap", "society",
}  # fmt: skip
ABOUT_THE_JOB = {
    "posting_age_days": {"age"},  # days since the posting was published
    "family_is_first_choice": {"family"},  # the kind of role
}


def recorded_features() -> set[str]:
    """The allowlist as docs/ARCHITECTURE.md states it, with what a decision record added."""
    text = (ROOT / "docs" / "ARCHITECTURE.md").read_text("utf-8")
    listed = text.split("Allowed features:")[1].split("`risk.FEATURES` is the allowlist")[0]
    found = set(re.findall(r"`([a-z0-9_]+)`", listed))
    for path in (ROOT / "docs" / "decisions").glob("*.md"):
        found |= set(re.findall(r"^New risk feature: `([a-z0-9_]+)`", path.read_text(), re.M))
    return found


def test_features_are_exactly_the_recorded_allowlist() -> None:
    """A feature added in code alone fails here until a decision record names it."""
    assert set(risk.FEATURES) == recorded_features()
    assert len(risk.FEATURES) == len(set(risk.FEATURES)) == 11


def test_no_feature_is_a_protected_attribute_or_listed_proxy() -> None:
    for name in risk.FEATURES:
        words = set(name.split("_")) - ABOUT_THE_JOB.get(name, set())
        assert not words & (PROTECTED | {"age", "family"}), name


def sample(n: int = 400) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(4)
    x = rng.normal(size=(n, len(risk.FEATURES))) * 3 + 1
    x[:, 3] = 0.0  # a feature that never varies
    z = 0.8 * (x[:, 0] - 1) - 0.5 * (x[:, 6] - 1)
    return x, rng.random(n) < 1 / (1 + np.exp(-z))


def test_the_fit_is_the_penalised_optimum() -> None:
    x, y = sample()
    model = risk.fit(x, y)
    scaled = (x - model.mean) / model.scale
    error = model.risk_of(x) - y
    assert abs(error.sum()) < 1e-6  # the intercept carries no penalty
    assert np.allclose(scaled.T @ error + 1.0 * np.array(model.weights), 0, atol=1e-6)
    assert model.weights[0] > 0 > model.weights[6] and model.weights[3] == 0
    assert risk.fit(x, y) == model


def test_scores_are_probabilities_and_columns_agree_with_rows() -> None:
    x, y = sample()
    model = risk.fit(x, y)
    rows = model.risk_of(x)
    assert ((rows >= 0) & (rows <= 1)).all()
    columns = {name: x[:, n] for n, name in enumerate(risk.FEATURES)}
    assert np.array_equal(model.score(columns), rows)
    with pytest.raises(ValueError, match="features"):
        model.score({"exp_shortfall_years": x[:, 0]})


def test_a_perfect_split_still_fits_and_one_class_is_refused() -> None:
    x, _ = sample(50)
    assert np.isfinite(risk.fit(x, x[:, 0] > 1).weights).all()
    with pytest.raises(ValueError, match="both good and bad"):
        risk.fit(x, np.zeros(50, dtype=bool))


def test_the_model_file_round_trips() -> None:
    model = risk.fit(*sample())
    text = model.to_json()
    assert risk.RiskModel.from_json(text) == model and text == model.to_json()
    with pytest.raises(ValueError, match="features"):
        risk.RiskModel.from_json(text.replace("skill_overlap", "surname_length"))


def test_bad_training_data_is_refused() -> None:
    x, y = sample(20)
    with pytest.raises(ValueError):
        risk.fit(x[:, :4], y)
    with pytest.raises(ValueError):
        risk.fit(np.where(x > 2, np.nan, x), y)
    with pytest.raises(ValueError):
        risk.fit(x[:0], y[:0])
