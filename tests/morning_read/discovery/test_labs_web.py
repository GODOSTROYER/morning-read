"""Exercise the seven stateless experiments through their public HTML routes."""

import re
from html import unescape

import pytest
from fastapi.testclient import TestClient

from morning_read.web.app import create_app
from morning_read.web.labs import drift, hinglish, history, priority, question, scope, supply
from tests.morning_read.m8 import _world

CASES = [
    ("priority", priority, {"budget": "2", "analyst": "rejected"}),
    ("history", history, {"path": "sibling"}),
    ("supply", supply, {"wednesday": "new", "friday": "open"}),
    ("question", question, {"scenario": "blocked"}),
    ("drift", drift, {"change": "rename", "backup": "none"}),
    ("hinglish", hinglish, {"phrase": "Hybrid possible hai"}),
    ("scope", scope, {"scope": "future", "action": "confirm"}),
]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MR_ROOT", str(tmp_path))
    with TestClient(create_app(_world.demo())) as c:
        yield c


def test_discover_links_to_every_lab(client):
    page = client.get("/discover")
    assert page.status_code == 200
    for slug, _, _ in CASES:
        assert f'href="/discover/{slug}"' in page.text


def _check_page(response, lab, values):
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers
    html = response.text
    assert "<script" not in html.lower()
    assert 'method="post"' in html.lower()
    assert lab.TITLE in unescape(html)
    labels = re.findall(r"<label\b[^>]*>(.*?)</label>", html, re.S)
    for field in lab.FIELDS:
        assert f'name="{field.name}"' in html
        assert any(field.label in unescape(label) for label in labels)

    expected = lab.run(values)
    assert expected.heading in unescape(html)
    assert "<table" in html
    rows = re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, re.S)
    cells = [
        tuple(
            unescape(re.sub("<[^>]*>", "", cell)).strip()
            for cell in re.findall(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", row, re.S)
        )
        for row in rows
    ]
    assert cells == [expected.columns, *expected.rows]


@pytest.mark.parametrize(("slug", "lab", "changes"), CASES)
def test_lab_renders_defaults_and_recomputes_table(client, slug, lab, changes):
    path = f"/discover/{slug}"
    defaults = {field.name: field.default for field in lab.FIELDS}
    edited = {**defaults, **changes}
    _check_page(client.get(path), lab, defaults)
    _check_page(client.post(path, data=edited), lab, edited)


def test_free_text_is_escaped_and_forgotten(client, tmp_path, caplog):
    path = "/discover/hinglish"
    phrase = '"><script>inventedMarker()</script>'
    page = client.post(path, data={"phrase": phrase, "previous": "yes", "answer": "skip"})
    assert page.status_code == 200
    assert "<script" not in page.text.lower()
    assert "&lt;script&gt;inventedMarker()&lt;/script&gt;" in page.text
    assert "inventedMarker" not in str(page.url)
    assert "inventedMarker" not in client.get(path).text
    assert "inventedMarker" not in caplog.text
    assert not any(p.is_file() for p in tmp_path.rglob("*"))


@pytest.mark.parametrize(
    "change",
    [
        {"previous": "invalid"},
        {"answer": ["yes", "no"]},
        {"phrase": ["first", "second"]},
        {"extra": "unexpected"},
        {"phrase": "   "},
        {"phrase": "x" * 121},
    ],
)
def test_invalid_form_has_an_alert_and_no_result(client, change):
    form = {"phrase": "Hybrid possible hai", "previous": "yes", "answer": "skip", **change}
    page = client.post("/discover/hinglish", data=form)
    assert page.status_code == 422
    assert page.headers["cache-control"] == "no-store"
    assert 'role="alert"' in page.text
    assert "<table" not in page.text
    assert "Show both jobs" not in page.text


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_unknown_lab_is_not_found(client, method):
    assert client.request(method, "/discover/unlisted").status_code == 404
