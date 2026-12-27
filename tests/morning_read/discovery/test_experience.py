import pytest

from morning_read.discovery.experience import check_experience


@pytest.mark.parametrize(
    ("years", "migrations", "leadership", "expected"),
    [
        (2, 1, 1, "pass"),
        (3, 0, 1, "pass"),
        (3, None, 1, "pass"),
        (2, 0, 1, "fail"),
        (2, None, 1, "unknown"),
        (8, 2, None, "unknown"),
        (8, 2, 0.5, "fail"),
        (None, None, 0, "fail"),
    ],
)
def test_shared_leadership_minimum(
    years: float | None, migrations: int | None, leadership: float | None, expected: str
) -> None:
    rule = "(1 migration OR 3 years) AND 1 year leading"
    result = check_experience(rule, years, migrations, None, leadership)
    assert result.status == expected
    assert "leadership" in result.explanation.lower()
    assert "OR" in result.explanation and "AND" in result.explanation


@pytest.mark.parametrize(
    ("rule", "expected"),
    [
        ("At least 2.5 years of experience required.", "pass"),
        ("3+ years", "fail"),
        ("Must have completed one migration", "pass"),
        ("2 completed migrations or 3 product launches", "fail"),
        ("Two launches AND 1 completed migration", "pass"),
        ("1 year of leadership experience", "fail"),
        ("1 launch OR (3 years AND 1 leadership year)", "pass"),
        ("2 years required; 3 launches preferred", "pass"),
        ("2 years preferred; 3 launches required", "fail"),
        ("Optional: 4 years", "pass"),
    ],
)
def test_minima_and_preferences(rule: str, expected: str) -> None:
    result = check_experience(rule, 2.5, 1, 2, 0)
    assert result.status == expected
    assert result.explanation


@pytest.mark.parametrize(
    "rule",
    [
        None,
        "",
        "3-5 years",
        "1 year in healthcare",
        "1 launch AND must be certified",
        "1 launch OR 2 years; must lead a team",
        "1 launch OR 3 years AND 1 year leading",
        "1 launch and 1 year preferred",
        "Must have 1 year preferred",
        "1 launch OR",
        "(1 launch",
        "1 migration (2 launches)",
        "1.5 migrations",
        "9" * 350 + " years",
        "1.000000000000000001 migrations",
        "no more than 3 years",
    ],
)
def test_unsupported_or_ambiguous_text_never_passes(rule: str | None) -> None:
    result = check_experience(rule, 10, 5, 6, 2)
    assert result.status == "unknown"
    assert result.explanation


@pytest.mark.parametrize("years", [None, -1, float("nan"), float("inf")])
def test_missing_or_invalid_evidence_is_not_zero(years: float | None) -> None:
    result = check_experience("1 year", years, None, None, None)
    assert result.status == "unknown"
    assert "years" in result.explanation


def test_launch_evidence_is_separate_from_migration_evidence() -> None:
    assert check_experience("1 launch", 3, 5, None, None).status == "unknown"
    assert check_experience("1 launch", 3, 5, 0, None).status == "fail"
    assert check_experience("1 launch", 3, 0, 1, None).status == "pass"
