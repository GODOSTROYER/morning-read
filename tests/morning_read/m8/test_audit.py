"""What the second audit found in the pages. Each test failed before its repair."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import time
from typing import Any

import pytest

from evals import report as writer
from morning_read.config import Settings
from morning_read.web import changes, editing, evidence, morning, names, visitors
from morning_read.web.demo import NEW, OLD, Demo
from morning_read.web.report import Report
from tests.morning_read.r1 import _world as first
from tests.morning_read.r1._page import look_up, read, says
from tests.morning_read.r1.conftest import ROOT, Site

from . import _world
from .conftest import MANY, Clock, app_client, form, visits

MOVE = "I may move to Pune"
ASIDE = "I have another question for you first."


def judged_world(threshold: float | None = 0.05) -> Demo:
    """The invented demo once the model judge has graded: every row also with `full` labels."""
    world = _world.demo()
    made = _world.report(world)
    compared = next(row for row in made["comparisons"] if row["new"] == NEW)
    made["comparisons"].append(json.loads(json.dumps(compared).replace('"code"', '"full"')))
    made["metrics"] += [
        first.row(
            f"{OLD}.threshold",
            threshold,
            "risk",
            "full",
            status="not_run" if threshold is None else "ok",
        ),
        first.row("empty_mornings", 0.31, "share of mornings", "full"),
        first.row(
            f"d_bad.without_one_company:{NEW}",
            0.08,
            "jobs",
            "full",
            low=-0.02,
            high=0.13,
            interval_method="leave_one_company_out",
        ),
        first.row(
            f"d_bad.without_one_morning:{NEW}",
            0.08,
            "jobs",
            "full",
            low=0.01,
            high=0.17,
            interval_method="leave_one_morning_out",
        ),
    ]
    world.report = Report.model_validate(made)
    return world


# --- 103, 146, 147: the report's rows ---


def test_without_a_report_nothing_is_said_about_the_targets() -> None:
    page = read(app_client(_world.demo(with_report=False)).get("/limits").text).words
    assert "There is no report in this copy, so missed targets cannot be listed here." in page
    assert "no target has been checked" not in page


@pytest.fixture(scope="module")
def pending() -> dict[str, Any]:
    """The report that the committed files give today, before any scored run."""
    return writer.as_data(writer.rebuild(Settings(ROOT)))


def test_every_missed_target_of_the_real_files_is_listed_by_a_plain_name(
    pending: dict[str, Any],
) -> None:
    world = _world.demo()
    world.report = Report.model_validate(pending)
    html = app_client(world).get("/limits").text
    listed = read("<ul>" + html[html.index('class="missed"') :].split("</ul>")[0] + "</ul>").words
    missed = [row["id"] for row in pending["metrics"] if row["status"] == "missed"]
    assert missed
    for metric in missed:
        assert names.metric_title(metric) in listed, metric


def test_every_part_of_every_id_has_a_plain_name(pending: dict[str, Any]) -> None:
    ids = {row["id"] for row in pending["metrics"]}
    ids |= {row["id"] for row in _world.report(_world.demo())["metrics"]}
    assert {part: metric for metric in sorted(ids) for part in names.unnamed(metric)} == {}
    assert names.unnamed("power.new_case.1.2.block:other") == ("new_case", "other")


def test_no_two_rows_share_a_title(pending: dict[str, Any]) -> None:
    seen: dict[tuple[str, str], str] = {}
    for row in pending["metrics"]:
        key = names.metric_title(row["id"]), row["label_source"]
        assert seen.setdefault(key, row["id"]) == row["id"], (key, row["id"], seen[key])
    title = names.metric_title("power.bad_at_margin.1.2.block")
    assert "harmless" not in title.lower() and "blocked" in title


# --- 107, 145, 149: a judged comparison ---


def test_judged_rows_are_marked_by_the_runs_they_come_from() -> None:
    """With the judge's limit nothing is sent, so the marks of the code's runs would be wrong."""
    world = judged_world(threshold=None)
    view = changes.result(world, "size", NEW, "full")
    assert view is not None
    marks = [job.added for g in view.groups for p in (*g.first, *g.rest) for job in p.jobs]
    assert marks and set(marks) == {None}
    same = changes.result(judged_world(threshold=1.0), "size", NEW, "full")
    code = changes.result(world, "size", NEW, "code")
    assert same is not None and code is not None
    page = app_client(world).get("/changes").text
    assert "use the risk limit set by code" in read(page).words
    other = app_client(world).get("/changes?source=code").text
    assert "use the risk limit set by code" not in read(other).words


def test_a_judged_figure_never_leads_to_rows_scored_by_code() -> None:
    world = judged_world()
    client = app_client(world)
    for figure in changes.all_figures(world.report):
        if figure.row.label_source != "code":
            assert not figure.href.startswith("/changes/mornings"), figure.row.id
    judged = client.get("/changes?source=full").text
    main = judged[judged.index("<main") :].split('id="secondary"')[0]
    assert "/changes/mornings" not in main


def test_the_ranges_without_one_company_or_morning_stand_beside_the_effect() -> None:
    html = app_client(judged_world()).get("/changes?source=full").text
    effect = html[html.index('class="effect"') :].split('<div class="effect"')[0]
    words = read("<p>" + re.sub(r"<[^>]+>", " ", effect) + "</p>").words
    assert "Without any one company" in words and "Without any one morning" in words
    for value in ("0.02", "0.13", "0.01", "0.17"):
        assert value in words


# --- 113, 122: one question a morning, and not the same one again within a week ---


def questions(html: str) -> list[str]:
    return re.findall(r"<p[^>]*>([^<]*\?[^<]*)</p>", html[html.index("<main") :])


def test_one_question_a_morning_and_none_twice_in_a_week(invented_demo: Demo) -> None:
    client = app_client(invented_demo, posts_a_minute=MANY)
    asked_at_all = 0
    for person_id in sorted(invented_demo.people)[:12]:
        page = form(client, f"/api/morning/{person_id}/edit", {"message": MOVE}).text
        seen: list[str] = []
        for day in range(1, 6):
            if day > 1:
                token = max(visits(page), key=lambda t: int(t.rpartition(".")[2]))
                page = client.get(f"/morning/{person_id}?day={day}&visit={token}").text
            found = questions(page)
            assert len(found) <= 1, (person_id, day, found)
            seen += [q for q in found if "Pune" in q]
        assert len(seen) <= 1, (person_id, seen)
        asked_at_all += len(seen)
    assert asked_at_all


def test_a_question_asked_before_can_still_be_answered(invented_demo: Demo) -> None:
    client = app_client(invented_demo, posts_a_minute=MANY)
    for person_id in sorted(invented_demo.people)[:30]:
        page = form(client, f"/api/morning/{person_id}/edit", {"message": MOVE}).text
        if 'id="question"' not in page:
            continue
        token = max(visits(page), key=lambda t: int(t.rpartition(".")[2]))
        later = client.get(f"/morning/{person_id}?day=2&visit={token}").text
        assert 'id="question"' not in later and "I asked about this on" in read(later).words
        assert 'name="answer" value="yes"' in later
        return
    raise AssertionError("nobody was asked")


def test_the_question_that_waits_its_turn_is_said_to_wait(invented_demo: Demo) -> None:
    """A job that needs an answer of its own, on a morning with a question about a change."""
    found = 0
    for person_id in sorted(invented_demo.people):
        week = invented_demo.week(person_id)
        reading = editing.parse_message(MOVE, person_id, invented_demo.capture_date, invented_demo.reader.cities)  # fmt: skip
        events, _ = editing.record(week.prefs.values(), reading.events, person_id, invented_demo.capture_date)  # type: ignore[arg-type]  # fmt: skip
        after = invented_demo.week_from(person_id, tuple(events))
        for number in range(1, 6):
            view = morning.build(after, OLD, number)
            run = after.ruled[OLD].run
            assert run is not None
            both = bool(view.ask and view.ask.aloud) and run.ask_row[after.row, number - 1] >= 0
            if both:
                found += 1
                assert view.asked is None
                cards = [*view.unsettled, *view.held, *([view.closest] if view.closest else [])]
                assert any(ASIDE in card.outcome.reason for card in cards)
                assert not [card for card in cards if card.outcome.question]
    assert found


# --- 130: an hour is an hour ---


def test_a_session_ends_an_hour_after_it_began(invented_demo: Demo) -> None:
    clock = Clock()
    client = app_client(invented_demo, clock=clock)
    page = form(client, "/api/morning/p0001/edit", {"message": "remote only"}).text
    for _ in range(5):
        clock.now += 1000
        page = client.get(f"/morning/p0001?day=2&visit={max(visits(page) or {'x.0'}, key=len)}").text  # fmt: skip
    assert not client.app.state.sessions.kept, "using it does not make it live longer"


def test_any_request_clears_what_is_over(invented_demo: Demo) -> None:
    clock = Clock()
    client = app_client(invented_demo, clock=clock)
    form(client, "/api/morning/p0001/edit", {"message": "remote only"})
    clock.now += 3601
    client.get("/healthz")
    assert not client.app.state.sessions.kept


def test_it_is_forgotten_even_if_nobody_comes_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(visitors, "HOUR", 0.1)
    sessions = visitors.Sessions(time.monotonic)
    sessions.start("p0001", ())
    sessions.start("p0002", ())
    assert len(sessions.kept) == 2
    end = time.monotonic() + 10
    while sessions.kept and time.monotonic() < end:
        time.sleep(0.02)
    assert not sessions.kept


# --- 141, 142, 143, 148, 150, 151: what /limits says ---


def test_the_simulation_is_said_to_rest_on_assumptions(committed: Site) -> None:
    html = committed.get("/limits").text
    page = read(html).words
    table = html[html.index('id="measured"') :].split("</section>")[0]
    for key in ("employers_vary_combined", "employers_vary_harm_combined", "few_labels",
                "few_labels_combined", "judge_errs", "grades_right", "listing_against_text"):  # fmt: skip
        assert f'<tr id="{key}">' in table, key
    assert "with assumed variances" in table
    for part in ("last two", "second line", "which nobody can check"):
        assert part not in page
    empty = read(
        "<table><tr>" + table[table.index('<tr id="empty">') :].split("</tr>")[0] + "</tr></table>"
    ).words
    assert "also lose good jobs" in empty
    for part in ("closed or changed", "more jobs", "does not sort jobs into kinds", "correct grades"):  # fmt: skip
        assert part in page, part


def test_both_shares_stand_beside_the_promise(committed: Site) -> None:
    """The owner's choice: with assumed variances and with measured ones, each labelled."""
    share = "/assumptions/threshold_promise/share_above_alpha"
    for path in ("/", "/changes", "/limits"):
        html = committed.get(path).text
        beside = html[html.index("On average over repeated draws") :][:1200]
        page = read(html)
        shown = dict(zip([(f, p) for f, (p, _) in zip(page.files, page.numbers, strict=True)], [t for _, t in page.numbers], strict=True))  # fmt: skip
        for file, label in (("sim.json", "with assumed variances"), ("power.json", "with measured variances")):  # fmt: skip
            assert label in beside and f'data-figure="{share}" data-file="{file}"' in beside, path
            value = json.loads((ROOT / "reports" / file).read_text("utf-8"))
            assert says(shown[file, share], look_up(value, share)), (path, file)


def test_number_two_says_it_assumes_correct_grades(invented: Site) -> None:
    html = invented.get("/").text
    second = read(
        "<ol>" + html[html.index('<li id="number-2">') :].split("</li>")[0] + "</li></ol>"
    ).words
    assert "assume that every grade is correct" in second


def test_every_measured_row_is_in_the_committed_files() -> None:
    found = evidence.measurements(evidence.load(ROOT / "reports"))
    assert [key for key, item in found.items() if item.value is None] == []


# --- 164: a failure on a system without the wrapper's tools is still a failure ---


def test_the_offline_wrapper_passes_on_the_exit_code_on_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = ROOT / "tests" / "morning_read" / "r1" / "offline.py"
    spec = importlib.util.spec_from_file_location("offline_under_test", path)
    assert spec and spec.loader
    offline = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(offline)

    def ends_at_once(*_: object) -> None:
        raise SystemExit(0)

    monkeypatch.setattr(offline, "WINDOWS", True)
    monkeypatch.setattr(offline.os, "execvp", ends_at_once)
    monkeypatch.setattr(offline.shutil, "which", lambda _: None)
    monkeypatch.delenv("MR_OFFLINE", raising=False)
    monkeypatch.delenv("MR_R1_URL", raising=False)
    assert offline.main([sys.executable, "-c", "raise SystemExit(3)"]) == 3
