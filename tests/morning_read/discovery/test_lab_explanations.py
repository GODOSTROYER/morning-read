"""Keep the conclusions consistent with the choices displayed in each example."""

from morning_read.web.labs import drift, hinglish, history, priority, question, scope, supply


def test_distance_is_unchecked_even_when_the_previous_choice_shows_hybrid() -> None:
    values = {"phrase": "Hybrid possible hai if nearby", "previous": "yes", "answer": "skip"}
    skipped = hinglish.run(values)
    assert "previous choice" in skipped.summary
    assert "visible" in skipped.summary
    assert "hidden" in hinglish.run(dict(values, previous="no")).summary
    for answer in ("skip", "yes", "no"):
        assert "distance" in hinglish.run(dict(values, answer=answer)).summary


def test_city_minimum_excludes_skips() -> None:
    result = question.run({"scenario": "skip"})
    assert "excludes skips" in result.note
    assert "permanent job" in result.summary


def test_second_check_explains_who_loses_a_lead_only_if_tester_is_checked() -> None:
    result = priority.run({"budget": "2", "analyst": "confirmed"})
    assert "4 gain" in result.heading and "1 loses" in result.heading
    assert "Designer" in result.summary and "E loses" in result.summary
    changed = priority.run({"budget": "2", "analyst": "rejected"})
    assert "Designer" in changed.summary and "E loses" not in changed.summary
    rejected = priority.run({"budget": "1", "analyst": "rejected"})
    assert "original city" in rejected.summary
    assert "no one gained" in rejected.summary


def test_friday_distinguishes_replacement_from_a_lost_morning() -> None:
    values = {"wednesday": "repeat", "friday": "closed"}
    assert "closed job" in supply.run(values).summary
    assert "both jobs are open" in supply.run(dict(values, friday="open")).summary


def test_pending_and_confirmed_explain_tomorrows_scope() -> None:
    assert "Nothing changes" in scope.run({"scope": "future", "action": "pending"}).summary
    current = scope.run({"scope": "current", "action": "confirm"})
    future = scope.run({"scope": "future", "action": "confirm"})
    assert "Jaipur stays remote only" in current.summary
    assert "includes hybrid jobs in Jaipur" in future.summary


def test_remote_only_explains_why_the_backup_wins() -> None:
    values = {field.name: field.default for field in drift.FIELDS}
    assert "backup" in drift.run(values).summary
    assert "backup" not in drift.run(dict(values, backup="none")).summary


def test_feed_outage_leaves_dismissal_in_place_when_terms_match() -> None:
    values = {"original": "remote", "path": "outage", "latest": "remote"}
    assert "outage" in history.run(values).summary
    assert "outage" not in history.run(dict(values, path="mirror")).summary
