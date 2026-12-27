"""Invented report rows, following the writer's judge-quality and coverage decisions."""

from __future__ import annotations

from typing import Any

import pytest

from evals import judge_quality
from morning_read.web.demo import NEW, SECONDARY
from morning_read.web.report import BY_CODE, SOURCES, Report
from tests.morning_read.r1 import _world as first
from tests.morning_read.r1._page import Page, read

from . import _world
from .conftest import app_client

SHARE = "share of mornings"
SKIPPED = "7 of 123 draws skipped"
CORRECTED = "the range is what it would be if the judge errs as it did on planted pairs"


def pages(monkeypatch: pytest.MonkeyPatch, *rows: dict[str, Any]) -> dict[str, str]:
    # No recorded messages or database needed for a page about a report.
    monkeypatch.setattr(first, "recorded", dict)
    world = first.demo(with_report=False)
    made = first.report(world)
    made["metrics"] = [r for r in made["metrics"] if r["label_source"] != "full"] + list(rows)
    world.report = Report.model_validate(made)
    with app_client(world) as client:
        return {
            path: client.get(path).raise_for_status().text for path in ("/", "/changes", "/limits")
        }


def item(html: str, number: int) -> Page:
    start = html.index(f'<li id="number-{number}">')
    return read(html[start : html.index("</li>", start) + len("</li>")])


def test_primary_disagreement_is_visible_from_either_tab(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(first, "recorded", dict)
    world = first.demo(with_report=False)
    made = _world.report(world)
    verdicts = {"code": "SHIP", "full": "BLOCK"}
    for comparison in list(made["comparisons"]):
        if comparison["new"] == NEW:
            comparison.update(result=verdicts["code"], versions=[])
        model = comparison | {"label_source": "full"}
        if model["new"] == NEW:
            model["result"] = verdicts["full"]
        made["comparisons"].append(model)
    world.report = Report.model_validate(made)
    with app_client(world) as client:
        for path, active, other in (
            ("/changes", "full", "code"),
            ("/changes?source=code", "code", "full"),
        ):
            html = client.get(path).raise_for_status().text
            start = html.index('<section class="outcome"')
            header = html[start : html.index("</section>", start) + len("</section>")]
            assert html.count('class="verdict"') == 1
            assert f'<span class="verdict">{verdicts[active]}</span>' in header
            text = read(header).words
            assert f"{verdicts[other]} {SOURCES[other]}" in text
            assert "own risk threshold" in text and "jobs can differ" in text
            assert f'href="/changes?source={active}" aria-current="true"' in header
            assert f'href="/changes?source={other}">{SOURCES[other]}</a>' in header
        secondary = read(client.get(f"/changes/{SECONDARY[0]}").raise_for_status().text)
        assert all(word not in secondary.words for word in verdicts.values())


def risk(quality: tuple[int, int], coverage: float) -> dict[str, Any]:
    told = judge_quality.stated_risk_wording(
        found_threshold=True,
        coverage=coverage,
        observed=0.16,
        low=0.12,
        high=0.20,
        gate_good_sends=5,
        cutoff_good_sends=4,
        good_kept=0.30,
        quality=quality,
    )
    return first.row(
        "bad_morning_rate",
        0.16,
        SHARE,
        "full",
        low=0.12,
        high=0.20,
        interval_method="bootstrap_person",
        reason=told["text"],
        status="missed" if told["row"] == "not_supported" else "ok",
    )


@pytest.mark.parametrize(
    "quality,coverage,wording",
    [
        ((54, 60), 0.40, "dominated by judge error"),
        ((60, 60), 0.14, "Not a meaningful test"),
        ((54, 60), 0.14, "Not a meaningful test"),
        ((60, 60), 0.15, "Stated risk not supported"),
    ],
)
def test_writer_decides_risk(
    monkeypatch: pytest.MonkeyPatch, quality: tuple[int, int], coverage: float, wording: str
) -> None:
    rate = risk(quality, coverage)
    assert wording in rate["reason"]
    shown = pages(monkeypatch, rate, first.row("coverage", coverage, "share of slots", "full"))
    for path, html in shown.items():
        text = read(html).words
        if path != "/limits":
            assert rate["reason"] in item(html, 3).words
        assert text.lower().count("stated risk not supported") == (rate["status"] == "missed"), path


@pytest.mark.parametrize("specificity", [54, 49])
def test_withheld_effects_show_the_code_comparison_and_why(
    monkeypatch: pytest.MonkeyPatch, specificity: int
) -> None:
    why = judge_quality.consequence(specificity, 60)["text"]
    withheld = {"status": "withheld", "reason": why}
    rate = (
        risk((specificity, 60), 0.40)
        if specificity == 54
        else first.row("bad_morning_rate", None, SHARE, "full", **withheld)
    )
    shown = pages(
        monkeypatch,
        rate,
        *(
            first.row(f"{name}:{NEW}", None, "jobs per person-week", "full", **withheld)
            for name in ("d_bad", "d_good")
        ),
    )
    for path in ("/", "/changes"):
        fourth = item(shown[path], 4)
        assert BY_CODE in fourth.words and why in fourth.words
        assert "not yet run" not in fourth.words and "To be judged" not in fourth.words
        assert "/changes?source=code#gains-and-losses" in fourth.links
        for name, value in (("d_bad", "+0.08"), ("d_good", "+0.29")):
            assert (f"/comparisons/0/fixed/{name}/value", value) in fourth.numbers
        third = item(shown[path], 3)
        assert "To be judged" not in third.words and "not yet run" not in third.words
        if specificity == 49:
            assert why in third.words and "withheld" in third.words


def test_corrected_interval_and_skipped_draws_beside_observed_rate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corrected = first.row(
        "bad_morning_rate.if_judge_errs",
        0.16,
        SHARE,
        "full",
        low=0.027,
        high=0.183,
        interval_method="judge_error_corrected",
        reason=f"{CORRECTED}; {SKIPPED}",
    )
    shown = pages(monkeypatch, risk((54, 60), 0.40), corrected)
    for path in ("/", "/changes"):
        third = item(shown[path], 3)
        assert CORRECTED in third.words and SKIPPED in third.words
        assert {"12%", "20%", "2.7%", "18.3%"} <= {value for _, value in third.numbers}
        assert any(p.endswith("/low") and v == "2.7%" for p, v in third.numbers)
        assert any(p.endswith("/high") and v == "18.3%" for p, v in third.numbers)
