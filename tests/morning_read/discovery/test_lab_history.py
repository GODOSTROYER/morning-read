from itertools import product

from morning_read.web.labs.history import FIELDS, run


def test_remote_change_survives_a_feed_gap_but_the_gap_alone_isnt_a_reopening() -> None:
    values = {field.name: field.default for field in FIELDS}
    result = run(values)
    assert result.heading == "Show this job again"
    assert len(result.rows) == 3
    assert "office" in result.rows[0][2].lower()
    assert "outage" in result.rows[1][2].lower()
    assert "remote" in result.rows[2][2].lower()
    assert "remote" in result.summary.lower()
    for path in ("outage", "mirror"):
        same = run(dict(values, path=path, original="remote"))
        assert same.heading == "Keep this job hidden"
        assert same.rows[0][2] == same.rows[2][2]


def test_reopening_still_needs_a_current_pass_and_a_sibling_is_separate() -> None:
    values = {field.name: field.default for field in FIELDS}
    reopened = dict(values, original="remote", path="reopen")
    result = run(reopened)
    assert "reopen" in result.summary.lower()
    assert result.heading == "Show this job again"
    for latest in ("office", "unknown"):
        hidden = run(dict(reopened, latest=latest))
        assert hidden.heading == "Keep this job hidden"
        assert "reopened" in hidden.rows[2][2].lower()
    other = run(dict(reopened, path="sibling"))
    assert other.heading == "Show the separate opening"
    assert other.rows[0][1] != other.rows[2][1]


def test_all_menu_combinations_produce_distinct_histories() -> None:
    histories = set()
    for choices in product(*(field.options for field in FIELDS)):
        result = run({field.name: item[0] for field, item in zip(FIELDS, choices, strict=True)})
        assert len(result.columns) <= 4
        assert all(len(row) == len(result.columns) for row in result.rows)
        assert result.rows not in histories
        histories.add(result.rows)
