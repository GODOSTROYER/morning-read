"""Invented mornings for the optional clarification."""

import pytest

from morning_read.discovery.question import Role, choose_question, example


def test_prefer_city_to_three_contracts_or_none() -> None:
    plan = example()
    assert plan.chosen is not None
    assert plan.chosen.prompt == "Which city are you in?"
    assert (plan.chosen.minimum, plan.chosen.maximum) == (1, 1)
    upside = max(plan.options, key=lambda option: option.maximum)
    assert len(upside.outcomes["Yes"]) == 3
    assert upside.outcomes["No"] == ()
    assert len(plan.resolve("Pune")) == len(plan.resolve("Mumbai")) == 1
    assert plan.resolve("Pune") != plan.resolve("Mumbai")
    assert plan.resolve(None) == ()
    with pytest.raises(ValueError):
        plan.resolve("Yes")


def test_silence_when_firm_rule_blocks_everything_or_a_role_already_passes() -> None:
    blocked = example(blocked=True)
    assert blocked.chosen is None
    assert blocked.resolve(None) == ()
    with pytest.raises(ValueError):
        blocked.resolve("Pune")

    plan = choose_question(
        [Role("Open", True, {}), Role("Local", True, {"city": "A"})],
        [{"city": "A"}, {"city": "B"}],
    )
    assert plan.chosen is None
    assert plan.resolve(None) == ("Open",)


def test_other_uncertainties_and_failed_checks_still_block() -> None:
    scenarios = [{"city": c, "shift": s} for c in ("A", "B") for s in ("am", "pm")]
    roles = [
        Role("Onsite", False, {"city": "A"}),
        Role("Morning", True, {"city": "A", "shift": "am"}),
    ]
    assert choose_question(roles, scenarios).chosen is None
    roles.append(Role("Flexible", True, {"city": "A"}))
    plan = choose_question(roles, scenarios)
    assert plan.resolve("A") == ("Flexible",)
    assert plan.resolve("B") == plan.resolve(None) == ()


def test_best_case_breaks_tie_then_first_question_in_input_order() -> None:
    scenarios = [{"z": z, "a": a} for z in ("y", "n") for a in ("y", "n")]
    roles = [Role("One", True, {"z": "y"}), Role("Two", True, {"a": "y"})]
    tied = choose_question(roles, scenarios)
    assert tied.chosen is not None and tied.chosen.prompt == "z"
    roles.append(Role("Three", True, {"a": "y"}))
    plan = choose_question(roles, scenarios)
    assert plan.chosen is not None and plan.chosen.prompt == "a"
    assert plan.resolve("y") == ("Two", "Three")
    assert plan.resolve("n") == ()


def test_only_consistent_combinations_count() -> None:
    scenarios = [
        {"city": "A", "shift": "am"},
        {"city": "B", "shift": "am"},
        {"city": "B", "shift": "pm"},
    ]
    plan = choose_question([Role("Early", True, {"city": "A", "shift": "am"})], scenarios)
    assert plan.resolve("A") == ("Early",)
    assert plan.resolve("B") == ()
    assert plan.options[1].maximum == 0


@pytest.mark.parametrize(
    "roles, scenarios",
    [
        ([], []),
        ([], [{"city": "A"}, {}]),
        ([], [{"city": " "}]),
        ([], [{"": "A"}]),
        ([Role(" ", True, {})], [{}]),
        ([Role("X", True, {}), Role("X", False, {})], [{}]),
        ([Role("X", True, {"shift": "am"})], [{"city": "A"}]),
    ],
)
def test_invalid_inputs_raise(roles: list[Role], scenarios: list[dict[str, str]]) -> None:
    with pytest.raises(ValueError):
        choose_question(roles, scenarios)
