import pytest

from morning_read.discovery.experience import check_experience


def test_leading_completing_and_time_leading_need_distinct_evidence() -> None:
    rule = "Four years of experience OR led one migration."
    assert check_experience(rule, 2, 1, 0, 2).status == "unknown"
    result = check_experience(rule, 2, 1, 0, 2, migrations_led=1)
    assert result.status == "pass"
    assert "Four years of experience" in result.explanation
    assert "led one migration" in result.explanation
    assert (
        check_experience(rule.replace("OR", "AND"), 2, 1, 0, 2, migrations_led=1).status == "fail"
    )

    duration = rule.replace("led one migration", "one year leading migrations")
    missing = check_experience(duration, 2, 1, 0, 2, migrations_led=1)
    assert missing.status == "unknown"
    assert "months" in missing.explanation and "?" in missing.explanation
    assert check_experience(duration, 2, 1, 0, 2, migration_lead_months=11).status == "fail"
    assert check_experience(duration, 2, 1, 0, 2, migration_lead_months=12).status == "pass"


@pytest.mark.parametrize(
    ("rule", "expected"),
    [
        ("led two product launches", "pass"),
        ("led two migrations", "fail"),
        ("18 months leading launches", "pass"),
        ("1.5 years leading product launches", "pass"),
        ("19 months leading launches", "fail"),
        ("18 months leading migrations", "unknown"),
        ("18 months of leadership experience", "fail"),
        ("18 months of experience", "pass"),
        ("One year leading migrations OR (led 2 launches AND 2 years)", "pass"),
        ("One year leading migrations AND (led 2 launches OR 2 years)", "unknown"),
    ],
)
def test_counts_and_durations_stay_with_their_activity(rule: str, expected: str) -> None:
    result = check_experience(
        rule, 2, 3, 2, 1, migrations_led=1, launches_led=2, launch_lead_months=18
    )
    assert result.status == expected


@pytest.mark.parametrize(
    ("shared", "expected"),
    [(0, "fail"), (None, "unknown"), (1, "pass")],
)
def test_heading_does_not_swallow_a_shared_condition(shared: int | None, expected: str) -> None:
    options = "One of:\n- Four years of experience\n- one completed migration"
    required = "All of:\n- one launch\n- one year leading"
    for sections in [(options, required), (required, options)]:
        result = check_experience("\n".join(sections), 2, 1, shared, 1)
        assert result.status == expected
        assert "AND" in result.explanation and "OR" in result.explanation
    assert check_experience(options.replace("One of", "All of"), 2, 1, shared, 1).status == "fail"


@pytest.mark.parametrize(
    "rule",
    [
        "One of:\n- 2 years\n- one launch\n  - one migration",
        "One of:\n- 1 launch\n1 year leading",
        "One of:\n- 1 year\n- 2 launches preferred",
        "One of:\n- 1 year\n- 2 launches\nAll of:",
        "- 3 years\n- one migration",
        "1 launch OR led one migration AND one year leading",
        "1 launch OR (1 year leading migrations AND)",
        "1 launch OR one year leading migrations in retail",
        "1 launch OR led one year",
        "1 launch OR completed completed one migration",
        "completed one completed migration",
        "led one leadership year",
        "1 launch OR (one migration preferred)",
        "1 launch OR 1.2 completed migrations",
        "1 launch OR (one migration; one year)",
        "1 launch OR " + "(" * 250 + "one year" + ")" * 250,
        "(" * 510,
    ],
)
def test_do_not_salvage_a_known_branch_of_bad_syntax(rule: str) -> None:
    assert check_experience(rule, 5, 4, 2, 1).status == "unknown"


@pytest.mark.parametrize(
    "bad", [True, 1.5, -1, float("inf"), float("nan"), pytest.param(10**5000, id="huge")]
)
def test_invalid_counts_do_not_pass_or_crash(bad: object) -> None:
    assert check_experience("1 migration", 3, bad, None, None).status == "unknown"
    assert check_experience("1 migration OR 3 years", 3, bad, None, None).status == "pass"


def test_only_ask_for_evidence_that_can_change_the_decision() -> None:
    qualified = check_experience("2 years OR one migration", 2, None, None, None)
    blocked = check_experience("3 years AND one migration", 2, None, None, None)
    assert qualified.status == "pass" and "?" not in qualified.explanation
    assert blocked.status == "fail" and "?" not in blocked.explanation
    pending = check_experience("(2 years OR one migration) AND one launch", 2, None, None, None)
    assert pending.status == "unknown"
    assert pending.explanation.count("?") == 1
    assert "launch" in pending.explanation.split("How many")[-1]


def test_nested_heading_is_not_a_new_shared_group() -> None:
    rule = "One of:\n- 1 year\n  All of:\n  - 2 migrations\n  - one launch"
    assert check_experience(rule, 3, 4, 1, 1).status == "unknown"
