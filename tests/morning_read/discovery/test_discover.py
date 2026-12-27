"""The discovery surface must be usable also on a clean, disconnected installation."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from morning_read.discovery.build import verify
from morning_read.web.app import create_app
from tests.morning_read.m8 import _world


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MR_ROOT", str(tmp_path))
    with TestClient(create_app(_world.demo())) as c:
        yield c


def test_no_index_needed_for_calendar_and_rules(client):
    assert 'href="/discover"' in client.get("/try").text
    page = client.get("/discover")
    assert page.status_code == 200
    assert "Platform Engineer" in page.text and "2027-01-01" in page.text
    assert "Invented" in page.text and "index" in page.text
    assert "does not" in page.text.lower()
    assert "<script" not in page.text
    assert "Nothing is saved" in page.text


def test_recovery_requires_both_hours_and_the_shared_clause(client):
    def run(**changes):
        r = client.post("/discover", data={"task": "streaming pipelines", **changes})
        assert r.headers["cache-control"] == "no-store"
        assert r.status_code == 200
        return r.text

    assert 'id="verdict" data-status="fail"' in run(end="17:00")
    assert 'id="verdict" data-status="pass"' in run(
        end="17:30", years="1", migrations="1", lead="1"
    )
    assert 'id="verdict" data-status="fail"' in run(end="17:30", years="9", lead="0")
    assert 'id="verdict" data-status="unknown"' in run(end="17:30", lead="")
    assert 'id="verdict" data-status="unknown"' in run(end="18:00", requirement="Seasoned lead")
    assert 'id="verdict" data-status="unknown"' in run(end="18:00", team="")
    assert 'id="verdict" data-status="fail"' in run(end="18:00", mode="onsite")


def test_task_and_whole_post_search_are_distinct_and_no_script_runs(client):
    form = {"task": "zzzzqxy", "posting": "Build streaming pipelines <script>bad()</script>"}
    result = client.post("/discover", data=form)
    assert "Platform Engineer" not in result.text
    full = client.post("/discover", data={**form, "search_by": "whole"})
    assert "Platform Engineer" in full.text
    assert "<script>" not in full.text and "&lt;script&gt;" in full.text
    assert "zzzzqxy" not in client.get("/discover").text
    assert "zzzzqxy" not in str(full.url)


@pytest.mark.parametrize(
    "change",
    [
        {"start": "21:00"},
        {"task": " "},
        {"task": "x" * 601},
        {"method": "remote-api"},
        {"lead": "-2"},
        {"year": "1"},
        {"team": "../../tmp"},
        {"years": "nan"},
        {"mode": "mystery"},
        {"search_by": "other"},
        {"migrations": "2.5"},
    ],
)
def test_invalid_search_fails_closed(client, change):
    result = client.post("/discover", data={"task": "SQL", **change})
    assert result.status_code == 422
    assert 'role="alert"' in result.text
    assert 'id="verdict"' not in result.text


def test_preparation_rejects_unpinned_input(tmp_path: Path):
    bad = tmp_path / "input"
    bad.write_bytes(b"untrusted")
    with pytest.raises(ValueError, match="input"):
        verify(bad, "0" * 64)
