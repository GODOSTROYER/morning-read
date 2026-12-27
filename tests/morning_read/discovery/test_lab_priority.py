from morning_read.web.labs.priority import FIELDS, run


def _values(**changes: str) -> dict[str, str]:
    return {field.name: field.default for field in FIELDS} | changes


def test_one_review_compares_people_with_repeat_mornings() -> None:
    output = run(_values())
    assert output.rows == (
        ("Most first leads", "Analyst", "3 (A, B, C)", "0"),
        ("Most changes", "Designer", "2 (A, B)", "0"),
        ("Random", "Tester", "1 (D)", "1 (E)"),
    )
    assert "5 mornings" in output.summary


def test_second_review_skips_overlap_but_can_cost_someone_a_lead() -> None:
    output = run(_values(budget="2"))
    assert output.rows[0][1:] == ("Analyst then Tester", "4 (A, B, C, D)", "1 (E)")
    assert output.rows[1][1:] == ("Designer then Analyst", "3 (A, B, C)", "0")


def test_rejection_costs_a_review_and_changes_the_next_choice() -> None:
    one = run(_values(analyst="rejected"))
    assert one.rows[0][1:] == ("Analyst (rejected)", "0", "0")
    two = run(_values(budget="2", analyst="rejected"))
    assert two.rows[0][1:] == ("Analyst (rejected) then Designer", "2 (A, B)", "0")


def test_reviewing_every_posting_gives_the_same_week_in_any_order() -> None:
    output = run(_values(budget="3"))
    assert {row[2:] for row in output.rows} == {("4 (A, B, C, D)", "1 (E)")}
    rejected = run(_values(budget="3", analyst="rejected"))
    assert {row[2:] for row in rejected.rows} == {("3 (A, B, D)", "1 (E)")}
