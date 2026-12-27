"""One decision flows through both search orders. Unconfirmed eligibility never enters either."""

import re

import pytest
from fastapi.testclient import TestClient

from morning_read.web.app import create_app
from tests.morning_read.m8 import _world


@pytest.fixture
def client():
    with TestClient(create_app(_world.demo())) as page:
        yield page


def shortlisted(html: str) -> list[str]:
    return re.findall('data-shortlist="([^"]+)"', html)


def test_no_capture_claim_on_invented_examples(client):
    for path in ("/discover", "/discover/priority", "/discover/scope"):
        page = client.get(path)
        assert "Postings captured on" not in page.text
        assert "Real public postings" not in page.text
        assert "Invented" in page.text


def test_no_stale_hours_hint_or_hidden_explanation(client):
    page = client.post("/discover", data={"task": "billing", "overlap": "60"})
    assert "three hours together" not in page.text
    assert "payment team" in page.text.lower()
    assert "60 minutes" in page.text


def test_a_visitor_sees_the_alternative_and_can_open_the_breakdown(client):
    html = client.get("/discover").text
    assert "A completed migration can replace four years of experience." in html
    assert "Show how the requirements were checked" in html
    changed = client.post(
        "/discover", data={"task": "streaming pipelines", "requirement": "Lead a creative team"}
    )
    assert "A completed migration can replace" not in changed.text
    assert "Needs confirmation" in changed.text


def test_conflicting_experience_is_not_an_eligible_fact(client):
    for contradiction in (
        {"lead": "1", "years": "0"},
        {"lead": "0", "migration_lead_months": "12"},
    ):
        page = client.post(
            "/discover", data={"task": "streaming pipelines", "end": "17:30", **contradiction}
        )
        assert page.status_code == 422
        assert "leadership" in page.text.lower()
        assert not shortlisted(page.text)


def test_adjusting_end_time_only_releases_a_qualified_role(client):
    initial = client.get("/discover")
    assert initial.headers["cache-control"] == "no-store"
    assert "Platform Engineer" not in shortlisted(initial.text)
    for mode in ("whole", "duty"):
        form = {"task": "Build streaming pipelines and replay failed events.", "search_by": mode}
        for invalid in (
            {"end": "17:29"},
            {"end": "17:30", "team": ""},
            {"lead": "0", "end": "17:30"},
        ):
            html = client.post("/discover", data={**form, **invalid}).text
            assert "Platform Engineer" not in shortlisted(html)
        result = client.post("/discover", data={**form, "end": "17:30"})
        names = shortlisted(result.text)
        assert names[0 if mode == "duty" else 2] == "Platform Engineer"
        assert not set(names).intersection(
            {"Data Engineer", "Cloud Data Engineer", "Event Operations Lead", "Streaming Engineer"}
        )
        assert "Analytics Engineer" in result.text
        if mode == "duty":
            assert "video playback" in result.text
            assert "Replay failed events and monitor streaming pipelines" in result.text


def test_duty_shortcuts_keep_the_visitors_constraints(client):
    for sample, title in (("billing", "Revenue Analyst"), ("warehouse", "Database Specialist")):
        page = client.post("/discover", data={"sample": sample, "end": "17:30", "lead": "0"})
        assert shortlisted(page.text)[0] == title
        assert 'id="verdict" data-status="fail"' in page.text
    assert client.post("/discover", data={"sample": "other"}).status_code == 422


def test_two_good_seasons_can_miss_a_bad_month(client):
    html = client.post(
        "/discover",
        data={
            "task": "streaming pipelines",
            "zone": "Europe/London",
            "start": "15:00",
            "end": "20:00",
            "team": "America/New_York",
            "team_end": "13:00",
        },
    ).text
    assert 'id="verdict" data-status="fail"' in html
    assert "15 of 261 weekdays" in html and "2027-03-15" in html


def test_no_shared_lead_when_the_term_is_uncertain(client):
    res = client.post("/discover", data={"task": "streaming pipelines", "end": "17:30", "lead": ""})
    assert "Platform Engineer" not in shortlisted(res.text)
    assert 'id="verdict" data-status="unknown"' in res.text
    assert "leadership" in res.text.lower()


def test_no_unrequested_state_on_empty_or_malformed_forms(client):
    for body in [
        {"data": {"task": ["pipelines", "billing"]}},
        {"json": {"task": "pipelines"}},
        {"content": "task=billing"},
        {"data": {"extra": "field"}},
        {"data": {"task": ""}},
        {"data": {"task": "streaming", "team_start": "25:42"}},
    ]:
        page = client.post("/discover", **body)
        assert page.status_code == 422
        assert 'role="alert"' in page.text
        assert 'id="verdict"' not in page.text and not shortlisted(page.text)
