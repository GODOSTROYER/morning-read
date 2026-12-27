import pytest

from morning_read.discovery.experience import check_experience


@pytest.mark.parametrize(("months", "expected"), [(None, "unknown"), (11, "fail"), (12, "pass")])
def test_same_activity_must_supply_both_facts(months: int | None, expected: str) -> None:
    paired = (
        "(led one launch AND 1 year leading launches) OR "
        "(led one migration AND 1 year leading migrations)"
    )
    independent = (
        "(led one launch OR led one migration) AND "
        "(1 year leading launches OR 1 year leading migrations)"
    )

    def decision(rule: str) -> str:
        return check_experience(
            rule,
            5,
            1,
            1,
            3,
            launches_led=1,
            migrations_led=0,
            launch_lead_months=months,
            migration_lead_months=12,
        ).status

    assert decision(paired) == expected
    assert decision(independent) == "pass"
    assert decision("1 migration OR 6 years; 1 year leading launches") == expected


def test_duration_minimum_is_not_rounded_to_whole_months() -> None:
    for years, expected in [("1.5", "pass"), ("1.50000000000001", "fail")]:
        result = check_experience(
            f"{years} years leading launches", 5, 0, 1, 3, launch_lead_months=18
        )
        assert result.status == expected


@pytest.mark.parametrize(
    "alternative",
    [
        "led 2 months of launches",
        "one year months leading launches",
        "led 1.00000000000000001 launches",
        "one year leading launches unless waived",
    ],
)
def test_unreadable_alternative_prevents_a_pass(alternative: str) -> None:
    assert check_experience(f"1 migration OR {alternative}", 5, 1, 1, 3).status == "unknown"


def test_indented_heading_cannot_block_the_first_alternative() -> None:
    routes = "One of:\n- 1 launch\n- one migration\n"
    shared = "All of:\n- 3 years\n- 1 year leading"
    nested = "  All of:\n  - 3 years\n  - 1 year leading"
    assert check_experience(routes + shared, 2, 0, 1, 1).status == "fail"
    assert check_experience(routes + nested, 2, 0, 1, 1).status == "unknown"
