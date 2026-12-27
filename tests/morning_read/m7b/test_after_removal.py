"""An employer has a posting removed after people have graded: the report can still be made.

The draw is history. A slot that the new runs no longer have is lost, never good.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from functools import cache
from pathlib import Path

import numpy as np
import pytest

from evals import pipeline, report, run
from evals.judge_labels import NotReady, full_table
from evals.pipeline import World
from evals.run import Contents
from evals.scored import NEW, OLD
from morning_read import replay
from morning_read.labels import packet
from morning_read.schemas import HumanGrade, MetricRow
from tests.morning_read.m7a import _rehearsal as made
from tests.morning_read.m7a._rehearsal import DRAWS, SETTINGS

Unit = tuple[str, int]


@cache
def asked() -> made.Asked240:
    return made.sample(made.judge())


def row(contents: Contents, name: str, source: str) -> MetricRow:
    [found] = [r for r in contents.metrics if (r.id, r.label_source) == (name, source)]
    return found


def report_of(w: World, grades: list[HumanGrade]) -> Contents:
    return run.build(
        w, "evaluate", corpus_kind="public", judge=made.judge(), human=grades,
        drawn=asked().sample, draws=DRAWS,
    )  # fmt: skip


def removed_jobs() -> list[str]:
    """A job of a drawn morning, and one of a drawn changed pair."""
    slots = asked().sample.slots
    return [next(s.opening_id for s in slots if s.sample == name) for name in ("H1", "H2")]


@cache
def after() -> tuple[World, Contents]:
    gone = removed_jobs()
    w = made.after_removal(gone)
    kept = [g for g in made.human(asked()) if g.opening_id not in gone]  # as `mr remove` does
    return w, report_of(w, kept)


def sent_now(w: World) -> tuple[dict[Unit, set[str]], set[tuple[str, str]]]:
    """What `base` sends to each person and morning, and the changed pairs, worked out plainly."""
    full = w.with_labels("full", full_table(w, made.judge()))
    lam = pipeline.calibrate(full, OLD, label_source="full")
    runs = [pipeline.run_policy(full, name, lam=lam, seed=DRAWS.seed) for name in (OLD, NEW)]
    ids, openings = w.scene.panel.person_ids, w.scene.corpus.opening_ids
    by_morning: dict[Unit, set[str]] = {}
    pairs = []
    for one in runs:
        found = set()
        for p, m, s in np.argwhere(one.sent).tolist():
            opening = openings[one.slates.openings[p, m, s]]
            found.add((ids[p], opening))
            if one is runs[0]:
                by_morning.setdefault((ids[p], m + 1), set()).add(opening)
        pairs.append(found)
    return by_morning, pairs[0] ^ pairs[1]


def drawn_mornings() -> dict[Unit, set[str]]:
    found: dict[Unit, set[str]] = {}
    for slot in asked().sample.slots:
        if slot.sample == "H1" and slot.morning is not None:
            found.setdefault((slot.person_id, slot.morning), set()).add(slot.opening_id)
    return found


def test_every_slot_that_no_longer_fits_is_counted_as_lost() -> None:
    w, contents = after()
    by_morning, changed = sent_now(w)
    drawn = drawn_mornings()
    lost = sum(by_morning.get(at) != jobs for at, jobs in drawn.items())
    assert 0 < lost < len(drawn)
    why = f"{lost} because a posting was removed or the jobs sent changed"
    for source in ("human", "combined"):
        told = str(row(contents, "bad_morning_rate", source).reason)
        assert f"{len(drawn)} mornings drawn, {len(drawn) - lost} returned, {lost} lost" in told
        assert why in told
    pairs = {(s.person_id, s.opening_id) for s in asked().sample.slots if s.sample == "H2"}
    left = len(pairs - changed)
    assert 0 < left < len(pairs)
    told = str(row(contents, f"d_bad:{NEW}", "human").reason)
    assert f"{len(pairs)} changed jobs drawn, {len(pairs) - left} returned, {left} lost" in told


def test_the_remaining_slots_keep_their_weights_scaled_up() -> None:
    w, contents = after()
    by_morning, _ = sent_now(w)
    chance = {(s.person_id, s.morning): s.inclusion_prob for s in asked().sample.slots}
    bad = {pair for pair, label in asked().truth.items() if label == replay.BAD}
    here = {at: jobs for at, jobs in drawn_mornings().items() if at in by_morning}
    fits = {at: jobs for at, jobs in here.items() if by_morning[at] == jobs}
    total = sum(1 / chance[at] for at in here)
    returned = sum(1 / chance[at] for at in fits)
    hits = sum(1 / chance[at] for at, jobs in fits.items() if any((at[0], o) in bad for o in jobs))
    people = len(w.ids("evaluate"))
    value = row(contents, "bad_morning_rate", "human").value
    assert value == pytest.approx(hits * total / returned / (5 * people))


def test_a_new_slate_job_without_a_grade_is_counted_and_bad() -> None:
    """The judge never saw what moved up into the free places."""
    w, contents = after()
    before = report_of(made.world(), made.human(asked()))
    judged = {pair for pair, answer in made.judge().grades.items() if answer}
    ids, openings = w.scene.panel.person_ids, w.scene.corpus.opening_ids
    for name, people in (("slate_jobs", "evaluate"), ("calibration_jobs", "calibrate")):
        offered = {
            (ids[p], openings[o])
            for p in w.scene.panel.indices(w.ids(people)).tolist()
            for o in pipeline.slates(w, OLD).openings[p].ravel().tolist()
            if o >= 0 and not w.plainly_bad[p, o]
        }
        found = row(contents, f"labels.{name}.missing", "full")
        assert found.value == pytest.approx(len(offered - judged) / len(offered))
        assert found.value > (row(before, f"labels.{name}.missing", "full").value or 0)
    table = full_table(w, made.judge())  # grades on removed postings are left out
    assert table.shape[1] == len(openings) < len(made.world().scene.corpus.opening_ids)


def test_with_unchanged_runs_the_stored_draw_changes_nothing() -> None:
    grades = made.human(asked())
    redrawn = run.build(
        made.world(), "evaluate", corpus_kind="public", judge=made.judge(), human=grades,
        draws=DRAWS,
    )  # fmt: skip
    assert report_of(made.world(), grades).metrics == redrawn.metrics


def reasons(grades: Iterable[HumanGrade]) -> str:
    return str(row(report_of(made.world(), list(grades)), "bad_morning_rate", "human").reason)


def test_each_reason_for_a_loss_is_counted_apart() -> None:
    grades = made.human(asked())
    mornings = {(g.person_id, g.morning) for g in grades if g.sample == "H1" and g.rater == "r1"}
    told = reasons(g for g in grades if g.rater != "r1")
    assert f"{len(mornings)} because a rater withdrew or sent nothing" in told
    one = next(g for g in grades if g.sample == "H1")
    told = reasons(g for g in grades if g is not one)
    assert "1 lost (1 because one grade was not sent or its posting text was gone)" in told


def test_when_no_drawn_slot_is_left_the_row_says_why() -> None:
    everything = {slot.opening_id for slot in asked().sample.slots}
    kept = [g for g in made.human(asked()) if g.opening_id not in everything]
    assert kept == []
    one = made.human(asked())[:1]
    contents = report_of(made.after_removal(everything), one)
    found = row(contents, "bad_morning_rate", "human")
    assert found.status == "not_run" and "removed" in str(found.reason)


# --- the command ---


def test_the_draw_stays_and_the_message_names_the_handover(tmp_path: Path) -> None:
    settings = replace(SETTINGS, root=tmp_path)
    _, contents = after()
    old = asked().sample.model_copy(update={"synthetic": False})
    new = contents.sample
    assert new is not None and new.slots != old.slots
    path = packet.write_sample(settings, old)
    stored = path.read_bytes()
    real = replace(contents, sample=new.model_copy(update={"synthetic": False}))
    told = run.keep_sample(settings, real)
    assert "stays as it is" in told and "After a removal" in told
    assert path.read_bytes() == stored


def test_grades_without_their_draw_stop_with_a_plain_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(NotReady, match=r"label_sample\.json"):
        run.load_draw(replace(SETTINGS, root=tmp_path))
    grades = made.human(asked())
    grades[0] = grades[0].model_copy(update={"inclusion_prob": 0.123})

    def broken(_: object) -> Contents:
        return report_of(made.world(), grades)

    (tmp_path / "evals").mkdir()
    (tmp_path / "evals" / "GATE_FROZEN.json").write_text("[]", "utf-8")
    monkeypatch.setattr(run, "load_settings", lambda: replace(SETTINGS, root=tmp_path))
    monkeypatch.setattr(run, "scored_commit", lambda *_: "abc1234")
    monkeypatch.setattr(run, "evaluation", broken)
    monkeypatch.setattr(report, "write", lambda *_: pytest.fail("a report was written"))
    assert run.main(["--reason", "A posting was removed"]) == 1
    told = capsys.readouterr().out
    assert told.startswith("not ready: ") and "After a removal" in told
