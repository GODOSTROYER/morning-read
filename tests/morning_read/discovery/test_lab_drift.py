from morning_read.web.labs import drift


def _values(**overrides: str) -> dict[str, str]:
    return {field.name: field.default for field in drift.FIELDS} | overrides


def test_swap_hides_a_commute_and_refill_does_not_erase_the_loss() -> None:
    result = drift.run(_values())
    assert "unchanged" in result.heading
    assert "2 remote" in result.heading
    assert "1 hybrid" in result.heading
    assert "Lost Editor before refill." in result.summary
    assert "Tags alone pick Producer despite required office days." in result.summary
    assert "Final pick is Writer" in result.summary
    assert result.rows == (
        ("Editor", "remote to hybrid", "Fully remote. No office visits required.", "Review"),
        ("Producer", "hybrid to remote", "Two office days required each week.", "Review"),
        ("Writer", "remote", "Fully remote. No office visits required.", "Refill"),
    )
    assert "unchanged wording" in result.note


def test_no_remote_backup_leaves_slot_open() -> None:
    result = drift.run(_values(backup="none"))
    assert "1 remote" in result.heading
    assert "empty" in result.summary
    assert "Writer" not in str(result)


def test_matching_policy_changes_allow_the_new_remote_role() -> None:
    result = drift.run(_values(change="policy"))
    assert "unchanged" in result.heading
    assert result.rows[1][-1] == "Selected"
    assert result.rows[1][2].startswith("Fully remote")
    assert "Review" not in str(result.rows)
    assert "Final pick is Producer" in result.summary


def test_renamed_field_prevents_refill() -> None:
    result = drift.run(_values(change="rename"))
    assert "3 missing" in result.heading
    assert "empty" in result.summary
    assert all(row[-1] == "Review" for row in result.rows)


def test_flexible_search_keeps_first_choice_but_still_flags_disputes() -> None:
    result = drift.run(_values(mode="flexible"))
    assert "Final pick is Editor" in result.summary
    assert result.rows[0][-1] == "Selected, review"
    assert result.rows[1][-1] == "Review"
    assert "Lost" not in result.summary
