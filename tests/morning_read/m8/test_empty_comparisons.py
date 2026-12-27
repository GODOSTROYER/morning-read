"""Links and wording for invented comparisons where no job changes hands."""

from __future__ import annotations

import re
from typing import Any

import pytest

from evals import judge_quality
from morning_read.web.demo import NEW, OLD, SECONDARY, Demo
from morning_read.web.report import Report
from tests.morning_read.r1 import _world as first
from tests.morning_read.r1._page import read

from . import _world
from .conftest import app_client

OTHER = SECONDARY[0]


def empty_report(monkeypatch: pytest.MonkeyPatch, source: str, *, sent: bool) -> Demo:
    monkeypatch.setattr(first, "recorded", dict)
    world = first.demo(with_report=False)
    if not sent and source == "code":
        world.limit = None
    made = first.report(world)
    metrics: list[dict[str, Any]] = []
    made["comparisons"].append(_world.secondary(world, OTHER, _world.RESULTS[1]))
    for comparison in made["comparisons"]:
        policy = comparison["new"]
        comparison.update(people=[], label_source=source, label_coverage=1.0)
        if policy == NEW:
            comparison.update(result="NO CHANGE", versions=[])
        if not sent:
            comparison["margin_share_of_base"] = {"bad": None, "good": None}
        for group, prefix in (("fixed", ""), ("recalibrated", "recalibrated.")):
            for name, row in comparison[group].items():
                row.update(id=f"{prefix}{name}:{policy}", label_source=source, value=0.0)
                if row["low"] is not None:
                    row.update(low=0.0, high=0.0)
                metrics.append(row)
        metrics.append(
            first.row(f"label_coverage:{policy}", 1, "share of changed jobs", source, n=0)
        )
    for kind in ("bad", "good"):
        metrics.append(
            first.row(f"base.{kind}_sends_per_week", int(sent), "jobs per person-week", source)
        )
    if not sent:
        why = judge_quality.stated_risk_wording(
            found_threshold=False,
            coverage=0,
            observed=0,
            low=0,
            high=0.04,
            gate_good_sends=0,
            cutoff_good_sends=0,
            good_kept=0,
            quality=None,
        )["text"]
        metrics.extend(
            [
                first.row(
                    "base.threshold",
                    None,
                    "risk",
                    source,
                    status="not_run",
                    reason="no threshold qualified, so everything is held",
                ),
                first.row("bad_morning_rate", 0, "share of mornings", source, reason=why),
                first.row("coverage", 0, "share of slots", source),
            ]
        )
        for suffix in ("", f":{NEW}", f":{OTHER}"):
            metrics.append(
                first.row(
                    f"bad_share_sent{suffix}",
                    None,
                    "share of jobs sent",
                    source,
                    n=0,
                    status="not_run",
                    reason="nothing to divide by: no such job was there",
                )
            )
    world.report = Report.model_validate(made | {"metrics": metrics})
    return world


@pytest.mark.parametrize("path", ["/", "/changes", f"/changes/{OTHER}"])
def test_empty_comparisons_link_to_their_own_metric_rows(
    monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    world = empty_report(monkeypatch, "full", sent=True)
    assert world.report is not None
    with app_client(world) as client:
        html = client.get(path).raise_for_status().text
        figures = client.get("/limits/figures").raise_for_status().text
    links = re.findall(r'data-figure="(/comparisons/[^"]+)" href="([^"]+)"', html)
    assert links
    seen = set()
    for pointer, href in links:
        _, _, place, group, name, *_ = pointer.split("/")
        policy = world.report.comparisons[int(place)].new
        seen.add(policy)
        if group == "margin_share_of_base":
            metric = f"base.{name}_sends_per_week"
        else:
            prefix = "recalibrated." if group == "recalibrated" else ""
            metric = f"{prefix}{name}:{policy}"
        index = next(i for i, row in enumerate(world.report.metrics) if row.id == metric)
        assert href == f"/limits/figures#row-{index}", pointer
        assert f'<tr id="row-{index}">' in figures
    assert seen == {"/": {NEW}, "/changes": {NEW, OTHER}, f"/changes/{OTHER}": {OTHER}}[path]


@pytest.mark.parametrize("source", ["code", "full"])
def test_scored_null_limit_explains_no_sends_and_no_changes(
    monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    world = empty_report(monkeypatch, source, sent=False)
    run = world.run_for(OLD, source)
    if source == "code":
        assert run is not None and not run.sent.any()
    else:
        assert run is None
    with app_client(world) as client:
        primary = client.get("/changes").raise_for_status().text
        other = client.get(f"/changes/{OTHER}").raise_for_status().text
        figures = client.get("/limits/figures").raise_for_status().text
    risk = read(
        primary[primary.index('<section id="stated-risk"') :].split("</section>")[0] + "</section>"
    ).words
    assert "Not a meaningful test: almost nothing was sent." in risk
    assert "No jobs sent" in risk and "not yet run" not in risk
    for html in (primary, other):
        section = html[html.index('<section aria-labelledby="others">') :].split("</section>")[0]
        words = read(section + "</section>").words
        assert words.count("No jobs sent") == 2 and "not yet run" not in words
        assert "No changed jobs" in words and "/label_coverage" not in section
    assert read(figures).words.count("No jobs sent") == 3
    assert read(figures).words.count("No changed jobs") == 2
