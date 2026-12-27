import pytest

from morning_read.web.labs.scope import FIELDS, run


def _defaults() -> dict[str, str]:
    return {field.name: field.default for field in FIELDS}


def test_pending_keeps_remote_only_even_after_adding_jaipur() -> None:
    result = run(_defaults())
    assert "Pending" in result.heading
    assert "Pune" in result.summary
    assert "Kochi" in result.note and "hypothetical" in result.note
    assert result.rows == (
        ("Pune", "No", "No", "Yes"),
        ("Kochi", "No", "No", "Yes"),
        ("Jaipur", "Not selected", "No", "Yes"),
    )
    for scope in ("current", "future"):
        pending = run(dict(_defaults(), scope=scope))
        assert pending.rows == result.rows
        assert pending.summary != result.summary


@pytest.mark.parametrize(
    ("scope", "kochi", "jaipur"),
    [("local", "No", "No"), ("current", "Yes", "No"), ("future", "Yes", "Yes")],
)
def test_confirm_distinguishes_current_and_later_cities(
    scope: str, kochi: str, jaipur: str
) -> None:
    result = run(dict(_defaults(), scope=scope, action="confirm"))
    assert "Confirmed" in result.heading
    assert result.columns == ("City", "Hybrid today", "Hybrid tomorrow", "Remote tomorrow")
    assert result.rows == (
        ("Pune", "Yes", "Yes", "Yes"),
        ("Kochi", kochi, kochi, "Yes"),
        ("Jaipur", "Not selected", jaipur, "Yes"),
    )
    assert run(_defaults()).rows[0][1] == "No"


def test_undo_reverses_the_exception_but_keeps_the_new_city() -> None:
    result = run(dict(_defaults(), scope="future", action="undo"))
    assert "Undone" in result.heading
    assert result.rows == (
        ("Pune", "Yes", "No", "Yes"),
        ("Kochi", "Yes", "No", "Yes"),
        ("Jaipur", "Not selected", "No", "Yes"),
    )
