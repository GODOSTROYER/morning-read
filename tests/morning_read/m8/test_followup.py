"""What the review of the second audit's repairs found. Each test failed before its repair."""

from __future__ import annotations

import threading
import time
from typing import Any

import pytest

from morning_read.web import changes, editing, words
from morning_read.web.app import create_app
from morning_read.web.demo import NEW, Demo
from morning_read.web.report import Report
from tests.morning_read.r1 import _world as first
from tests.morning_read.r1._page import read

from . import _world
from .conftest import MANY, app_client, form, visits

SENTENCE = "stated risk not supported by human labels"
DRAWN = "Invented: 93 mornings drawn, 90 returned, 3 lost."
SHARE = "share of mornings"
PAGES = ("/", "/changes", "/limits")


def with_rows(*rows: dict[str, Any]) -> tuple[Demo, list[dict[str, Any]]]:
    world = _world.demo()
    made = _world.report(world)
    replaced = {(row["id"], row["label_source"]) for row in rows}
    made["metrics"] = [
        r for r in made["metrics"] if (r["id"], r["label_source"]) not in replaced
    ] + list(rows)
    world.report = Report.model_validate(made)
    return world, made["metrics"]


def morning_rate(source: str, low: float, high: float) -> dict[str, Any]:
    value = round((low + high) / 2, 3)
    return first.row(
        "bad_morning_rate", value, SHARE, source,
        low=low, high=high, interval_method="bootstrap_person", reason=DRAWN,
    )  # fmt: skip


def effect(name: str, source: str, value: float) -> dict[str, Any]:
    return first.row(
        f"{name}:{NEW}", value, "jobs per person-week", source,
        low=value - 0.2, high=value + 0.2, interval_method="bootstrap_person", reason=DRAWN,
    )  # fmt: skip


def item(html: str, number: int) -> str:
    return html[html.index(f'<li id="number-{number}">') :].split("</li>")[0]


# --- EVAL_PLAN 2.4: when the combined range lies above 10% ---


def test_a_combined_range_above_one_in_ten_says_the_stated_risk_is_not_supported() -> None:
    world, _ = with_rows(morning_rate("human", 0.10, 0.21), morning_rate("combined", 0.11, 0.20))
    client = app_client(world)
    for path in PAGES:
        answer = client.get(path)
        assert answer.status_code == 200, path
        assert SENTENCE in read(answer.text).words, path


def test_no_conflict_is_said_while_the_combined_range_reaches_one_in_ten() -> None:
    """The rule names the combined range. People's grades alone do not decide it."""
    for rows in (
        (morning_rate("combined", 0.09, 0.20),),
        (morning_rate("combined", 0.10, 0.20),),
        (morning_rate("human", 0.12, 0.30), morning_rate("combined", 0.08, 0.15)),
        (),
    ):
        world, _ = with_rows(*rows)
        client = app_client(world)
        for path in PAGES:
            assert SENTENCE not in client.get(path).text, (path, rows)


# --- EVAL_PLAN 2.4: three rows each, with drawn, returned and lost beside them ---


def test_people_s_grades_reach_number_three_with_their_counts_beside_them() -> None:
    world, rows = with_rows(morning_rate("human", 0.04, 0.12), morning_rate("combined", 0.05, 0.10))
    third = changes.four_numbers(world.report)[2]
    assert third.source != changes.TO_COME
    pointers = {figure.pointer for _, figure in third.figures}
    for source in ("human", "combined"):
        wanted = ("bad_morning_rate", source)
        place = next(n for n, r in enumerate(rows) if (r["id"], r["label_source"]) == wanted)
        assert f"/metrics/{place}" in pointers, source
    for path in ("/", "/changes"):
        shown = item(app_client(world).get(path).text, 3)
        assert DRAWN in read("<ol>" + shown + "</li></ol>").words, path
        assert "Graded by people" in shown, path


def test_people_s_grades_reach_number_four_without_the_judge() -> None:
    rows_given = [effect(name, source, value) for source in ("human", "combined")
                  for name, value in (("d_bad", 0.05), ("d_good", -0.1))]  # fmt: skip
    world, rows = with_rows(*rows_given)
    assert changes.find_comparison(world.report, NEW, "full") is None
    fourth = changes.four_numbers(world.report)[3]
    assert fourth.source != changes.TO_COME and fourth.reason is None
    pointers = {figure.pointer for _, figure in fourth.figures}
    for place, row in enumerate(rows):
        if row["label_source"] in ("human", "combined") and row["id"].endswith(f":{NEW}"):
            assert f"/metrics/{place}" in pointers, row["id"]
    shown = item(app_client(world).get("/changes").text, 4)
    assert DRAWN in read("<ol>" + shown + "</li></ol>").words
    assert changes.TO_COME not in shown


def test_the_judge_alone_still_reads_as_before() -> None:
    world = _world.demo()
    made = _world.report(world)
    judged = first.row("bad_morning_rate", 0.08, SHARE, "full")
    made["metrics"] = [
        judged if (r["id"], r["label_source"]) == ("bad_morning_rate", "full") else r
        for r in made["metrics"]
    ]
    world.report = Report.model_validate(made)
    third = changes.four_numbers(world.report)[2]
    assert [title for title, _ in third.figures] == ["Mornings with a bad job"]
    assert third.source == "Judged by a model, not by a person"


# --- A reload, and tokens that were spent or never given out ---


def test_a_token_seen_by_a_reload_never_brings_the_edits_back(invented_demo: Demo) -> None:
    client = app_client(invented_demo, posts_a_minute=MANY)
    note = words.CLEAN_START
    (token,) = visits(form(client, "/api/morning/p0001/edit", {"message": "remote only"}).text)
    first_visit = client.get(f"/morning/p0001?day=2&visit={token}").text
    assert note not in read(first_visit).words and client.app.state.sessions.kept
    assert note in read(client.get(f"/morning/p0001?day=2&visit={token}").text).words
    for day in (3, 1):
        page = client.get(f"/morning/p0001?day={day}&visit={token}").text
        assert note in read(page).words, day
        assert not visits(page), day
    (newer,) = visits(first_visit)
    assert note not in read(client.get(f"/morning/p0001?day=4&visit={newer}").text).words


def test_a_token_that_was_never_given_out_is_a_clean_start(invented_demo: Demo) -> None:
    client = app_client(invented_demo, posts_a_minute=MANY)
    note = words.CLEAN_START
    (token,) = visits(form(client, "/api/morning/p0001/edit", {"message": "remote only"}).text)
    key = token.rpartition(".")[0]
    for made in (f"{key}.999", f"{key}.x", f"{key}.0", key, f"{key}.\u00b2"):
        page = client.get(f"/morning/p0001?day=2&visit={made}").text
        assert note in read(page).words, made
    assert note not in read(client.get(f"/morning/p0001?day=2&visit={token}").text).words


# --- One visitor's edit holds up nobody else ---


def test_an_edit_in_progress_does_not_hold_up_other_requests(
    invented_demo: Demo, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    app = create_app(invented_demo, posts_a_minute=MANY)
    started, release = threading.Event(), threading.Event()
    real = editing.current

    def slow(demo: Demo, session: Any) -> Any:
        started.set()
        release.wait(10)
        return real(demo, session)

    monkeypatch.setattr(editing, "current", slow)

    def post() -> None:
        TestClient(app).post("/api/morning/p0001/edit", json={"message": "remote only"})

    worker = threading.Thread(target=post, daemon=True)
    worker.start()
    try:
        assert started.wait(10)
        began = time.monotonic()
        assert TestClient(app).get("/healthz").status_code == 200
        assert TestClient(app).get("/static/style.css").status_code == 200
        assert time.monotonic() - began < 5
    finally:
        release.set()
        worker.join(15)


# --- What answers a visitor is never kept by a cache ---


def test_every_answer_to_a_post_is_not_stored(invented_demo: Demo) -> None:
    client = app_client(invented_demo, posts_a_minute=MANY)
    edited = client.post("/api/morning/p0001/edit", json={"message": "remote only"})
    refused = client.post("/api/try", json={"text": ""})
    assert edited.status_code == 200 and refused.status_code == 422
    for answer in (edited, refused):
        assert answer.headers.get("cache-control") == "no-store"


@pytest.mark.parametrize("low,unsupported", [(0.1, False), (0.11, True)])
def test_model_interval_alone_can_miss_the_stated_risk(low: float, unsupported: bool) -> None:
    world, _ = with_rows(morning_rate("full", low, 0.2))
    for path in PAGES:
        words_on_page = read(app_client(world).get(path).text).words
        assert ("stated risk not supported" in words_on_page) == unsupported
        assert SENTENCE not in words_on_page
