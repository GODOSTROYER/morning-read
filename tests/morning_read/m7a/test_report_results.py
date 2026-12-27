"""docs/RESULTS.md: made from the report alone, and only once there is a scored run."""

from __future__ import annotations

import copy
import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from evals import components, report, results, run
from evals.judge_labels import SyntheticRefused
from evals.scored import NEW
from morning_read.labels import packet
from scripts.check_claims import find_claims
from tests.morning_read.m7a import _rehearsal as made
from tests.morning_read.m7a._rehearsal import DRAWS, SETTINGS, world

SIMULATION = components.load(SETTINGS, "sim.json")


@pytest.fixture(scope="module")
def contents() -> run.Contents:
    return run.build(
        world(), "evaluate", corpus_kind="public", judge=made.judge(),
        others=components.rows(SETTINGS), draws=DRAWS,
    )  # fmt: skip


@pytest.fixture(scope="module")
def data(contents: run.Contents) -> Any:
    return json.loads(json.dumps(report.as_data(contents)))


def page(data: Any) -> str:
    made = results.render(data, SIMULATION)
    assert made is not None
    return made


def test_the_four_numbers_come_first_then_misses_then_what_was_not_run(data: Any) -> None:
    heads = re.findall(r"^## (.*)$", page(data), re.M)
    assert [head[:2] for head in heads[:5]] == ["1.", "2.", "3.", "4.", "5."]
    assert heads[5:] == ["Missed targets", "Not run or withheld"]


def test_the_same_report_gives_the_same_bytes_as_the_written_page(
    contents: run.Contents, data: Any, tmp_path: Path
) -> None:
    report.write(SETTINGS, contents, tmp_path)
    assert (tmp_path / "RESULTS.md").read_text("utf-8") == page(data)


@pytest.mark.parametrize(
    ("name", "source"),
    [("false_block", "simulation"), ("bad_share_sent", "full"), (f"d_good:{NEW}", "code")],
)
def test_another_number_in_the_report_changes_the_page(data: Any, name: str, source: str) -> None:
    changed = copy.deepcopy(data)
    [row] = [r for r in changed["metrics"] if (r["id"], r["label_source"]) == (name, source)]
    before = results.shown(row)
    row["value"] = 0.98765
    assert before in page(data)
    assert results.shown(row) in page(changed) and page(changed) != page(data)


def test_the_self_test_line_tracks_the_current_report(data: Any) -> None:
    [row] = [r for r in data["metrics"] if r["id"] == "selftest.harmful_caught"]
    flag = "MISSED. " if row["status"] == "missed" else ""
    assert f"Harmful changes blocked: {flag}{results.shown(row)}" in page(data)
    assert "human labels 0 of 240 planned" in page(data)


def test_a_missing_number_shows_its_reason(data: Any) -> None:
    # The checkout can already have a self-test. Give this rehearsal the real absent rows.
    waiting = copy.deepcopy(data)
    absent = {row.id: row.row() for row in components.selftest_rows(None)}
    waiting["metrics"] = [absent.get(row["id"], row) for row in waiting["metrics"]]
    text = page(waiting)
    assert "Harmful changes blocked: not run (not yet run)" in text
    assert "human labels 0 of 240 planned" in text
    absent["selftest.harmful_caught"]["reason"] = "still waiting for the self-test"
    assert "Harmful changes blocked: not run (still waiting for the self-test)" in page(waiting)


def test_the_page_makes_no_banned_claim(data: Any) -> None:
    assert find_claims(page(data)) == []


def test_before_the_first_scored_run_no_page_is_written(tmp_path: Path) -> None:
    waiting = report.pending(SETTINGS)
    assert results.render(report.as_data(waiting), SIMULATION) is None
    report.write(SETTINGS, waiting, tmp_path)
    assert sorted(path.name for path in tmp_path.iterdir()) == ["report.json", "report.md"]


def test_the_committed_page_is_the_one_the_report_gives() -> None:
    path = SETTINGS.root / "docs" / "RESULTS.md"
    stored = components.load(SETTINGS, "report.json")
    if stored is None or not results.was_scored(stored):
        assert not path.exists()
        return
    assert path.read_text("utf-8") == results.render(stored, SIMULATION)


# --------------------------------------------------------------------------------------
# The sample for people's grades
# --------------------------------------------------------------------------------------


def test_a_judged_run_gives_the_slots_and_a_made_up_one_never_stores_them(
    contents: run.Contents, tmp_path: Path
) -> None:
    settings = replace(SETTINGS, root=tmp_path)
    assert contents.sample is not None and contents.sample.synthetic
    assert {slot.sample for slot in contents.sample.slots} == {"H1", "H2"}
    with pytest.raises(SyntheticRefused):
        run.keep_sample(settings, contents)
    assert list(tmp_path.iterdir()) == []


def test_the_sample_is_stored_once_and_not_after_a_packet_exists(
    contents: run.Contents, tmp_path: Path
) -> None:
    assert contents.sample is not None
    settings = replace(SETTINGS, root=tmp_path)
    real = replace(contents, sample=contents.sample.model_copy(update={"synthetic": False}))
    assert "sample.json" in run.keep_sample(settings, real)
    path = packet.sample_path(settings)
    first = path.read_bytes()
    assert real.sample is not None
    another = replace(real, sample=real.sample.model_copy(update={"seed": 1}))
    said = run.keep_sample(settings, another)
    assert "stays as it is" in said and "After a removal" in said
    assert path.read_bytes() == first
    packet.key_path(settings).parent.mkdir(parents=True)
    packet.key_path(settings).write_text("{}", "utf-8")
    assert "already in use" in run.keep_sample(settings, real)
    assert path.read_bytes() == first


def test_without_a_judge_there_is_no_sample(tmp_path: Path) -> None:
    waiting = run.build(world(), "evaluate", corpus_kind="public", draws=DRAWS)
    assert waiting.sample is None
    assert "no sample" in run.keep_sample(replace(SETTINGS, root=tmp_path), waiting)


def test_corrected_range_and_skipped_draws_are_beside_the_model_rate(data: Any) -> None:
    [row] = [r for r in data["metrics"] if r["id"] == "bad_morning_rate.if_judge_errs"]
    body = page(data).split("## 3.")[1].split("**Scored by code")[0]
    assert "if the judge errs as it did on planted pairs" in body
    assert results.shown(row) in body and "draws skipped" in body
    assert row["reason"] in " ".join(body.split())


@pytest.mark.parametrize(
    ("name", "source", "unit", "method"),
    [
        ("false_block", "simulation", "simulated panels", "Wilson"),
        ("bad_morning_rate", "full", "people", "bootstrap by person"),
        ("bad_morning_rate.if_judge_errs", "full", "people", "judge-error correction"),
        ("coverage", "code", "places", "bootstrap by person"),
        ("bad_share_sent", "full", "jobs sent", "bootstrap by person"),
    ],
)
def test_published_rates_identify_the_sample_and_interval(
    data: Any, name: str, source: str, unit: str, method: str
) -> None:
    [row] = [r for r in data["metrics"] if (r["id"], r["label_source"]) == (name, source)]
    line = results.shown(row)
    assert line in page(data)
    assert f"{row['n']} {unit}" in line
    assert method in line
    assert {"simulation": "simulation", "code": "code", "full": "model"}[source] in line
