"""Every record has one valid example that parses and one invalid example that does not."""

import json
import math
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from morning_read import stats
from morning_read.schemas import (
    CANARIES,
    CANARY_PATTERN,
    RECORDS,
    ComparisonVersion,
    DecisionEvent,
    Experience,
    PersonEventAnswer,
    Record,
)

EXAMPLES = Path(__file__).parent / "examples"


def load(name: str, kind: str) -> Any:
    return json.loads((EXAMPLES / f"{name}.{kind}.json").read_text(encoding="utf-8"))


def test_every_record_has_exactly_two_examples() -> None:
    expected = {f"{name}.{kind}.json" for name in RECORDS for kind in ("valid", "invalid")}
    assert {path.name for path in EXAMPLES.iterdir()} == expected


@pytest.mark.parametrize("name", sorted(RECORDS))
def test_valid_example_parses_and_writes_back_unchanged(name: str) -> None:
    example = load(name, "valid")
    assert RECORDS[name].model_validate(example).row() == example


@pytest.mark.parametrize("name", sorted(RECORDS))
def test_invalid_example_is_rejected_for_its_stated_reason(name: str) -> None:
    example = load(name, "invalid")
    with pytest.raises(ValidationError) as caught:
        RECORDS[name].model_validate(example["record"])
    details = " ".join(
        f"{'.'.join(map(str, error['loc']))} {error['type']} {error['msg']}"
        for error in caught.value.errors()
    )
    assert example["expect"] in details


@pytest.mark.parametrize("name", sorted(RECORDS))
def test_unknown_and_missing_keys_are_rejected(name: str) -> None:
    model: type[Record] = RECORDS[name]
    example = load(name, "valid")
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        model.model_validate({**example, "surprise": 1})
    for key in example:
        with pytest.raises(ValidationError, match="Field required"):
            model.model_validate({k: v for k, v in example.items() if k != key})


def test_types_are_strict() -> None:
    example = load("MetricRow", "valid")
    with pytest.raises(ValidationError):
        RECORDS["MetricRow"].model_validate({**example, "n": "120"})


@pytest.mark.parametrize("person_id", ["p0000", "p0241", "w2001", "x0001"])
def test_person_ids_outside_the_two_panels_are_rejected(person_id: str) -> None:
    grade = load("HumanGrade", "valid")
    with pytest.raises(ValidationError, match="person_id"):
        RECORDS["HumanGrade"].model_validate({**grade, "person_id": person_id})


@pytest.mark.parametrize(
    ("field", "op", "value", "ok"),
    [
        ("work_modes_ok", "set", ["hybrid"], True),
        ("work_modes_ok", "set", ["hybrid", "anywhere"], False),
        ("excluded_companies", "add", "Paytm", True),
        ("excluded_companies", "set", "Paytm", False),
        ("home_city", "add", "Pune", False),
        ("pay_floor_lpa", "remove", None, True),
        ("pay_floor_lpa", "set", None, False),
        ("pay_floor_lpa", "set", "28", False),
        ("stretch_ok", "set", True, True),
    ],
)
def test_preference_values_match_their_field(field: str, op: str, value: Any, ok: bool) -> None:
    row = {"field": field, "op": op, "value": value, "strength": "never", "quote": "q", "turn": 1}
    if ok:
        assert PersonEventAnswer.model_validate(row).row() == row
    else:
        with pytest.raises(ValidationError):
            PersonEventAnswer.model_validate(row)


def test_one_fixed_canary_per_record_kind_and_one_pattern_that_finds_them() -> None:
    assert sorted(CANARIES) == ["card", "decision", "field", "risk"]
    assert len(set(CANARIES.values())) == 4
    for token in CANARIES.values():
        assert CANARY_PATTERN.fullmatch(token)
    assert load("SealedCard", "valid")["canary"] == CANARIES["card"]
    assert load("MergedField", "valid")["canary"] == CANARIES["field"]
    assert load("RiskScore", "valid")["canary"] == CANARIES["risk"]
    assert load("DecisionEvent", "valid")["canary"] == CANARIES["decision"]


def test_records_are_read_only() -> None:
    record = RECORDS["Removal"].model_validate(load("Removal", "valid"))
    with pytest.raises(ValidationError, match="frozen"):
        record.removed_at = "2027-01-11"  # type: ignore[attr-defined]


@pytest.mark.parametrize(("source", "coverage"), [("code", 1.0), ("full", 1.0), ("full", 0.96)])
def test_every_coding_the_verdict_needs_can_be_reported(source: str, coverage: float) -> None:
    rule_file = Path(__file__).resolve().parents[3] / "evals" / "verdict_rule.yaml"
    rule = yaml.safe_load(rule_file.read_text("utf-8"))
    needed = stats.required_versions(rule, source, coverage)
    assert needed
    for cannot_tell, unlabelled in needed:
        row = {"cannot_tell": cannot_tell, "unlabelled": unlabelled, "result": "SHIP"}
        assert ComparisonVersion.model_validate(row).row() == row


def test_a_case_for_missing_labels_needs_a_coding() -> None:
    with pytest.raises(ValidationError, match="unlabelled"):
        ComparisonVersion.model_validate(
            {"cannot_tell": None, "unlabelled": "worst", "result": "SHIP"}
        )


def test_experience_has_at_most_four_alternatives() -> None:
    one = {"min": 5, "max": None, "condition": None}
    Experience.model_validate({"alternatives": [one] * 4, "scope": "overall"})
    with pytest.raises(ValidationError, match="at most 4"):
        Experience.model_validate({"alternatives": [one] * 5, "scope": "overall"})


@pytest.mark.parametrize(
    ("changes", "ok"),
    [
        ({}, True),
        ({"value": None}, False),
        ({"low": None, "high": None, "interval_method": None}, False),
        ({"low": None, "high": None, "interval_method": "none: exact count"}, True),
        ({"low": None, "high": None, "interval_method": None, "reason": "exact count"}, True),
        ({"low": None}, False),
        ({"low": 0.3, "high": 0.2}, False),
        ({"interval_method": None}, False),
    ],
)
def test_a_published_result_has_a_value_and_an_interval_or_a_reason(
    changes: dict[str, Any], ok: bool
) -> None:
    row = {**load("WidePanel", "valid")["changes"][0]["d_bad"], **changes}
    if ok:
        RECORDS["MetricRow"].model_validate(row)
    else:
        with pytest.raises(ValidationError):
            RECORDS["MetricRow"].model_validate(row)


@pytest.mark.parametrize(
    ("changes", "ok"),
    [
        ({"lambda": None}, True),
        ({"lambda": 1.0}, True),
        ({"lambda": 1.5}, False),
        ({"lambda": -0.1}, False),
        ({"person_id": "p0001-career_gap"}, True),
        ({"person_id": "p0999"}, False),
        ({"person_id": "p0001-other_cue"}, False),
        ({"stage": "sent", "action": None}, False),
        ({"stage": "sent", "action": "HOLD"}, False),
        ({"stage": "sent", "action": "SEND"}, True),
        ({"stage": "gate_hold", "action": "SEND"}, False),
    ],
)
def test_decision_events_are_consistent(changes: dict[str, Any], ok: bool) -> None:
    row = {**load("DecisionEvent", "valid"), **changes}
    if ok:
        assert DecisionEvent.model_validate(row).row() == row
    else:
        with pytest.raises(ValidationError):
            DecisionEvent.model_validate(row)


def test_lambda_can_be_set_by_its_python_name() -> None:
    row = load("DecisionEvent", "valid")
    value = row.pop("lambda")
    assert DecisionEvent.model_validate({**row, "lambda_": value}).row()["lambda"] == value


@pytest.mark.parametrize("status", ["withheld", "not_run"])
def test_a_result_that_is_not_shown_has_no_range_either(status: str) -> None:
    row = {**load("WidePanel", "valid")["changes"][0]["d_bad"], "status": status}
    row |= {"value": None, "reason": "the judge failed its test"}
    with pytest.raises(ValidationError, match="low or high"):
        RECORDS["MetricRow"].model_validate(row)
    RECORDS["MetricRow"].model_validate({**row, "low": None, "high": None})


@pytest.mark.parametrize("number", [math.nan, math.inf, -math.inf])
@pytest.mark.parametrize("name", ["value", "low", "high"])
def test_no_record_holds_a_number_that_is_none(name: str, number: float) -> None:
    row = {**load("WidePanel", "valid")["changes"][0]["d_bad"], name: number}
    with pytest.raises(ValidationError, match="finite"):
        RECORDS["MetricRow"].model_validate(row)
