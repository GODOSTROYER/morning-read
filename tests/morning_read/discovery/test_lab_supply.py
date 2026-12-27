from morning_read.web.labs.supply import FIELDS, run


def test_repeat_and_late_arrival_keep_their_actual_days() -> None:
    result = run({field.name: field.default for field in FIELDS})
    assert result.rows == (
        ("Mon", "Cedar 1", "Cedar 1", "Same"),
        ("Tue", "Empty", "Birch 1", "Filled"),
        ("Wed", "Empty", "Empty", "Birch 1 repeated"),
        ("Thu", "Empty", "Larch 1", "Filled, posted Mon"),
        ("Fri", "Cedar 2", "Birch 3 (closed)", "Lost"),
    )
    assert "2 to 3 of 5" in result.heading
    assert "2 gained, 1 lost" in result.summary
    assert "Without Birch" in result.summary
    assert "+1" in result.summary


def test_a_distinct_opening_fills_wednesday_and_friday_can_swap_without_loss() -> None:
    values = {field.name: field.default for field in FIELDS}
    distinct = run({**values, "wednesday": "new"})
    assert distinct.rows[2] == ("Wed", "Empty", "Birch 2", "Filled")
    assert "2 to 4 of 5" in distinct.heading
    assert "3 gained, 1 lost" in distinct.summary
    assert "+1" in distinct.summary

    active = run({**values, "friday": "open"})
    assert active.rows[:4] == run(values).rows[:4]
    assert active.rows[4] == ("Fri", "Cedar 2", "Birch 3", "Replaced")
    assert "2 to 4 of 5" in active.heading
    assert "2 gained, 0 lost" in active.summary
    both = run({"wednesday": "new", "friday": "open"})
    assert "2 to 5 of 5" in both.heading
    assert "3 gained, 0 lost" in both.summary
