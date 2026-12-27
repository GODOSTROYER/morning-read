from morning_read.web.labs.question import FIELDS, run


def test_skip_compares_answers_without_assuming_a_city() -> None:
    result = run({field.name: field.default for field in FIELDS})
    assert result.heading == "Which city are you in?"
    assert "No jobs" in result.summary
    assert ("City", "1", "1") in result.rows
    assert ("Contract work", "0", "3") in result.rows


def test_each_city_clears_its_own_job() -> None:
    pune = run({"scenario": "pune"})
    mumbai = run({"scenario": "mumbai"})
    assert "Database Engineer" in pune.heading
    assert "Reliability Engineer" in mumbai.heading
    assert "Pune" in pune.summary
    assert "Mumbai" in mumbai.summary


def test_office_visits_rule_out_every_answer() -> None:
    result = run({"scenario": "blocked"})
    assert result.heading == "Ask nothing"
    assert "office" in result.summary
    assert result.rows
    assert all(row[1:] == ("0", "0") for row in result.rows)
