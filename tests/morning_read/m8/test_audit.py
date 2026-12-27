"""What the second audit found in the pages. Each test failed before its repair."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import time
from collections import Counter
from typing import Any

import pytest

from evals import report as writer
from morning_read.config import Settings
from morning_read.web import changes, editing, evidence, limits, morning, names, visitors
from morning_read.web.app import create_app
from morning_read.web.demo import NEW, OLD, Demo
from morning_read.web.report import Report
from morning_read.web.words import day as day_in_words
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


def test_every_row_of_the_committed_report_has_a_plain_name(committed: Site) -> None:
    rows = json.loads((ROOT / "reports" / "report.json").read_text("utf-8"))["metrics"]
    assert {r["id"]: names.unnamed(r["id"]) for r in rows if names.unnamed(r["id"])} == {}
    seen = [(names.metric_title(row["id"]), row["label_source"]) for row in rows]
    assert [title for title, count in Counter(seen).items() if count > 1] == []
    shown = read(committed.get("/limits").text).words
    for row in rows:
        if row["status"] == "missed":
            assert names.metric_title(row["id"]) in shown, row["id"]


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


def test_each_way_of_grading_has_the_run_of_its_own_limit() -> None:
    """107: a run kept for one label source must not serve another."""
    world = judged_world(threshold=None)
    assert world.report is not None
    made = world.report.model_dump(mode="json", by_alias=True)
    made["metrics"].append(first.row(f"{OLD}.threshold", 1.0, "risk", "human"))
    world.report = Report.model_validate(made)
    assert world.run_for(NEW, "full") is None, "no judged limit, so this copy cannot tell"
    assert world.run_for(NEW, "human") is not None
    assert world.run_for(NEW, "full") is None


def test_the_ranges_without_one_company_or_morning_stand_beside_the_effect() -> None:
    html = app_client(judged_world()).get("/changes?source=full").text
    effect = html[html.index('class="effect"') :].split('<div class="effect"')[0]
    words = read("<p>" + re.sub(r"<[^>]+>", " ", effect) + "</p>").words
    assert "Without any one company" in words and "Without any one morning" in words
    for value in ("0.02", "0.13", "0.01", "0.17"):
        assert value in words


def test_a_posting_removed_after_scoring_is_said_on_the_comparison() -> None:
    world = judged_world()
    assert "removed after scoring" not in app_client(world).get("/changes").text
    assert world.report is not None
    made = world.report.model_dump(mode="json", by_alias=True)
    said = "a posting was removed after scoring, and the risk limit is the one that was scored"
    made["metrics"].append(first.row("removed_after_scoring", 2, "postings", "none", reason=said))
    world.report = Report.model_validate(made)
    page = read(app_client(world).get("/changes").text)
    assert said in page.words


def test_the_limits_say_what_the_private_reason_rules_miss(committed: Site) -> None:
    """Findings 129 and 137, from the build log."""
    words = read(committed.get("/limits").text).words
    for said in ("A private reason can be missed", "“since I”", "Initials, nicknames and misspelt"):
        assert said in words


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
    """The message leaves two maybes, the city and moving at all, so there may be two questions,
    on two mornings. Once both were asked, the page says when, and still takes the answer."""
    client = app_client(invented_demo, posts_a_minute=MANY)
    for person_id in sorted(invented_demo.people)[:30]:
        if invented_demo.week(person_id).state.pending:
            continue  # An older maybe has a question of its own.
        page = form(client, f"/api/morning/{person_id}/edit", {"message": MOVE}).text
        if not any("Pune" in q for q in questions(page)):
            continue
        for day in (2, 3, 4):
            token = max(visits(page), key=lambda t: int(t.rpartition(".")[2]))
            page = client.get(f"/morning/{person_id}?day={day}&visit={token}").text
            assert not any("Pune" in q for q in questions(page))
        assert 'id="question"' not in page and "I asked about this on" in read(page).words
        assert 'name="answer" value="yes"' in page
        return
    raise AssertionError("nobody was asked")


def test_saying_the_same_maybe_again_does_not_ask_again(invented_demo: Demo) -> None:
    """It is a new message with a new id, and still the same change."""
    client = app_client(invented_demo, posts_a_minute=MANY)
    for person_id in sorted(invented_demo.people)[:30]:
        if invented_demo.week(person_id).state.pending:
            continue
        path = f"/api/morning/{person_id}/edit"
        page = form(client, path, {"message": MOVE}).text
        if not any("Pune" in q for q in questions(page)):
            continue
        token = max(visits(page), key=lambda t: int(t.rpartition(".")[2]))
        again = form(client, path, {"message": MOVE, "visit": token, "day": "2"}).text
        assert not any("Pune" in q for q in questions(again))
        return
    raise AssertionError("nobody was asked")


def test_a_question_asked_on_a_later_morning_is_not_said_to_be_past(invented_demo: Demo) -> None:
    """113: a visitor asked on one morning who then looks at an earlier one."""
    client = app_client(invented_demo, posts_a_minute=MANY)
    found = 0
    for person_id in sorted(invented_demo.people)[:30]:
        if invented_demo.week(person_id).state.pending:
            continue
        for day in (2, 3, 4, 5):
            path = f"/api/morning/{person_id}/edit"
            page = form(client, path, {"message": MOVE, "day": str(day)}).text
            if not any("Pune" in q for q in questions(page)):
                continue
            token = max(visits(page), key=lambda t: int(t.rpartition(".")[2]))
            earlier = client.get(f"/morning/{person_id}?day={day - 1}&visit={token}").text
            said = read(earlier).words
            later = day_in_words(invented_demo.corpus.dates[day - 1])
            assert f"I asked about this on {later}" not in said, (person_id, day)
            if f"I asked about this when you looked at {later}" in said:
                assert 'name="answer" value="yes"' in earlier
                found += 1
    assert found, "nobody was asked on a later morning"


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
                assert any(
                    ASIDE in card.outcome.reason
                    or "a change you have not confirmed" in card.outcome.reason
                    for card in cards
                )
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


def test_the_timer_stops_once_nothing_is_kept() -> None:
    """Under a test's clock the timer would otherwise sleep a real hour."""
    clock = Clock()
    sessions = visitors.Sessions(clock)
    sessions.start("p0001", ())
    alarm = sessions._alarm
    assert alarm is not None and alarm.is_alive()
    clock.now += visitors.HOUR
    sessions.forget()
    alarm.join(timeout=5)
    assert not alarm.is_alive() and sessions._alarm is None


def test_the_timer_ends_with_the_app(invented_demo: Demo) -> None:
    from fastapi.testclient import TestClient

    app = create_app(invented_demo, posts_a_minute=MANY)
    with TestClient(app) as client:
        form(client, "/api/morning/p0001/edit", {"message": "remote only"})
        alarm = app.state.sessions._alarm
        assert alarm is not None and alarm.is_alive()
    alarm.join(timeout=5)
    assert not alarm.is_alive()
    assert not app.state.sessions.kept, "what was typed is dropped when the app stops"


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
        "<table>" + table[table.index('<tr id="empty">') :].split("</tr>")[0] + "</tr></table>"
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


def test_the_note_on_the_third_condition_claims_no_more_than_it_knows(invented: Site) -> None:
    """148: shipping needs the third condition among others, so alone it is met at least as often."""
    html = invented.get("/limits").text
    row = html[html.index('<tr id="empty">') :].split("</tr>")[0]
    said = read("<table>" + row + "</tr></table>").words
    assert "at least as high" in said and "would be higher" not in said


def test_number_two_says_it_assumes_correct_grades(invented: Site) -> None:
    html = invented.get("/").text
    second = read(
        "<ol>" + html[html.index('<li id="number-2">') :].split("</li>")[0] + "</li></ol>"
    ).words
    assert "assume that every grade is correct" in second


def test_every_measured_row_is_in_the_committed_files() -> None:
    found = evidence.measurements(evidence.load(ROOT / "reports"))
    # The next run of the simulation adds this one. Until then its line says "not yet measured".
    late = {"empty_alone"}
    assert {key for key, item in found.items() if item.value is None} <= late


GATES = "/assumptions/gates"


def simulated_targets(html: str) -> str:
    return html[html.index('<section id="targets"') :].split("</section>")[0]


def test_the_simulated_targets_stand_under_both_kinds_of_variances(committed: Site) -> None:
    part = read(simulated_targets(committed.get("/limits").text) + "</section>").words
    for file, label in (("sim.json", "assumed variances"), ("power.json", "measured variances")):
        assumed = json.loads((ROOT / "reports" / file).read_text("utf-8"))["assumptions"]
        assert label in part
        for state in assumed["gates"].values():
            assert {"met": "Met", "missed": "MISSED", "not reachable": "Not shown"}[state] in part


def test_a_target_that_could_not_be_tested_never_reads_as_met(invented_demo: Demo) -> None:
    found = limits.simulated(
        {"power.json": {"assumptions": {
            "gates": {"false_block": "not reachable", "false_ship": "missed"},
            "not_reachable": [{"id": "good_at_margin", "changed_per_week": 1.2, "reason": "x"}],
        }}}
    )  # fmt: skip
    said = {(one.file, one.gate): one for one in found}
    assert said["power.json", "false_block"].state.startswith("Not shown")
    assert said["power.json", "false_ship"].state == "MISSED"
    assert said["sim.json", "false_ship"].state == "not yet measured"
    assert not [one for one in found if "met" in one.state.lower().split()]
    assert any("1.2" in case for one in found for case in one.not_built)


# --- 164: a failure on a system without the wrapper's tools is still a failure ---


def wrapper() -> Any:
    path = ROOT / "tests" / "morning_read" / "r1" / "offline.py"
    spec = importlib.util.spec_from_file_location("offline_under_test", path)
    assert spec and spec.loader
    offline = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(offline)
    return offline


def test_the_offline_wrapper_on_windows_never_reaches_for_linux_tools(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A leftover `MR_OFFLINE=1` must not lead to `fcntl` or to `exec`, which Windows lacks."""
    offline = wrapper()

    def linux_only(*_: object) -> None:
        raise AssertionError("reached a step that works on Linux alone")

    monkeypatch.setattr(offline, "WINDOWS", True)
    monkeypatch.setattr(offline, "raise_loopback", linux_only)
    monkeypatch.setattr(offline.os, "execvp", linux_only)
    monkeypatch.setattr(offline.shutil, "which", lambda _: None)
    monkeypatch.setenv("MR_OFFLINE", "1")
    monkeypatch.delenv("MR_R1_URL", raising=False)
    assert offline.main([sys.executable, "-c", "raise SystemExit(4)"]) == 4


def test_the_offline_wrapper_passes_on_the_exit_code_on_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    offline = wrapper()

    def ends_at_once(*_: object) -> None:
        raise SystemExit(0)

    monkeypatch.setattr(offline, "WINDOWS", True)
    monkeypatch.setattr(offline.os, "execvp", ends_at_once)
    monkeypatch.setattr(offline.shutil, "which", lambda _: None)
    monkeypatch.delenv("MR_OFFLINE", raising=False)
    monkeypatch.delenv("MR_R1_URL", raising=False)
    assert offline.main([sys.executable, "-c", "raise SystemExit(3)"]) == 3


def test_limits_lists_h2_misses_from_both_files_with_their_variance_source(
    pending: dict[str, Any],
) -> None:
    world = _world.demo()
    world.report = Report.model_validate(pending)
    html = app_client(world).get("/limits").text
    listed = read("<ul>" + html[html.index('class="missed"') :].split("</ul>")[0] + "</ul>").words
    for file, suffix, label in (
        ("power.json", ".measured_variances", "measured variances"),
        ("sim.json", "", "assumed variances"),
    ):
        source = json.loads((ROOT / "reports" / file).read_text("utf-8"))
        coverage = source["assumptions"]["human_label_coverage"]
        for case in ("harmless", "bad_at_margin"):
            for who, status in coverage[f"h2_{case}_employers_vary"]["result"].items():
                title = names.metric_title(f"h2_interval_coverage.{case}.{who}{suffix}")
                assert label in title
                if status == "MISSED":
                    assert title in listed
