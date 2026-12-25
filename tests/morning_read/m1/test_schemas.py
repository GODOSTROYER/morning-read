"""Every record has one valid example that parses and one invalid example that does not."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from morning_read.schemas import CANARIES, CANARY_PATTERN, RECORDS, PersonEventAnswer, Record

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
