"""The invented world, and the measures that feed the simulation. Nothing recorded is used."""

from __future__ import annotations

import json
from dataclasses import fields, replace
from pathlib import Path

import numpy as np
import pytest

from evals import invented, pipeline, simulate, variances
from evals.pipeline import World
from evals.reference_checks import stated
from morning_read import db, engine, reasons, replay
from morning_read.config import load_settings
from morning_read.corpus import read_openings
from morning_read.hashing import hash_text
from morning_read.schemas import PrefEvent
from morning_read.text import canonical_text
from morning_read.world import Fields, View

SETTINGS = load_settings({})


@pytest.fixture(scope="module")
def world() -> World:
    return pipeline.invented_world(SETTINGS)


def test_the_same_seed_gives_the_same_world(world: World) -> None:
    again = pipeline.invented_world(SETTINGS)
    assert again.scene.corpus.input_hash == world.scene.corpus.input_hash
    assert again.scene.panel.input_hash == world.scene.panel.input_hash
    assert again.model == world.model
    assert pipeline.run_policy(again, "base").run_id("code") == pipeline.run_policy(
        world, "base"
    ).run_id("code")


def test_nothing_in_it_is_real(world: World) -> None:
    real = read_openings(SETTINGS)
    openings = world.scene.corpus.openings
    assert all(o.synthetic and o.ats == "invented" for o in openings)
    assert not {o.company for o in openings} & {o.company for o in real}
    assert not {o.content_hash for o in openings} & {o.content_hash for o in real}
    recorded = {c.display_name for c in pipeline.load_cards(SETTINGS.root / pipeline.CARDS)}
    assert not recorded & {card.display_name for card in world.cards.values()}


def test_every_stated_field_quotes_its_posting() -> None:
    made = invented.make(SETTINGS, {"dev": 4}, 160, seed=3)
    assert len(made.texts) == len(made.openings) == 160
    for content_hash, text in made.texts.items():
        assert canonical_text(text) == text and hash_text(text) == content_hash
    states = set()
    for merged in (field for of_posting in made.merged.values() for field in of_posting):
        states.add(merged.state)
        assert (merged.span is not None) == (merged.state == "stated" and merged.name != "skills")
        if merged.span is not None:
            assert made.texts[merged.content_hash][merged.start : merged.end] == merged.span
            assert hash_text(merged.span) == merged.span_hash
    for read in made.reference:
        states.add(read.state)
        assert (read.quote_ref is not None) == (read.state == "stated" and read.name != "skills")
        if read.quote_ref is not None:
            where = slice(read.quote_ref.start, read.quote_ref.end)
            assert hash_text(made.texts[read.content_hash][where]) == read.quote_ref.span_hash
    assert states == {"stated", "not_stated"}


def test_it_exercises_the_whole_path(world: World) -> None:
    run = pipeline.run_policy(world, "base")
    assert run.lam is not None and run.sent.any() and (run.ask_row >= 0).any()
    found = pipeline.compare_policies(world, "base", "stretch-1y", people="evaluate")
    assert found.changes and found.rule_breaks == 0 and found.verdict is not None
    assert set(found.person_ids) == set(world.splits["evaluate"])
    both = pipeline.recalibrate_policies(world, "base", "stretch-1y", draws=100)
    assert both.old_lambda == run.lam
    fields_read = [stated(f, "pay") for f in world.scene.corpus.fields]
    assert any(fields_read) and not all(fields_read)


def test_more_label_sources_can_be_added(world: World) -> None:
    unsure = world.labels["code"].copy()
    unsure[:, ::7] = replay.CANNOT_TELL
    full = world.with_labels("full", unsure)
    strict = pipeline.calibrate(full, "base", label_source="full")
    assert strict is None or strict <= pipeline.calibrate(world, "base")  # type: ignore[operator]
    found = pipeline.compare_policies(
        full, "base", "stretch-1y", people="evaluate", label_source="full", lam=1.0, draws=200
    )
    assert [v.cannot_tell for v in found.versions] == ["bad", "good"]
    with pytest.raises(ValueError, match="whole world"):
        world.with_labels("full", unsure[:3])


def _work_mode(wanted: str, becomes: str) -> engine.Transforms:
    def hook(fields: Fields) -> Fields:
        mode = fields["work_mode"]
        if mode.value != wanted:
            return fields
        return {**fields, "work_mode": mode.model_copy(update={"value": becomes})}

    return engine.Transforms(f"{wanted}-as-{becomes}", fields=hook)


def _breaks_by_the_fields_of(world: World, run: engine.Run) -> int:
    """The mistake to avoid: judging a run by the fields that its own change rewrote."""
    own = run.slates.scene
    return len(pipeline.breaks(replace(world, scene=own), run))


def test_rule_breaks_are_judged_on_the_stored_fields(world: World) -> None:
    # A hybrid job sent as remote breaks a rule, although its rewritten fields look fine.
    planted = pipeline.run_policy(world, "base", _work_mode("hybrid", "remote"), lam=1.0)
    found = pipeline.breaks(world, planted)
    assert found and _breaks_by_the_fields_of(world, planted) == 0
    stored = dict(zip(world.scene.corpus.opening_ids, world.scene.corpus.fields, strict=True))
    assert {stored[broken.opening_id]["work_mode"].value for broken in found} == {"hybrid"}
    compared = pipeline.compare_runs(
        world, pipeline.run_policy(world, "base", lam=1.0), planted, draws=200
    )
    assert compared.rule_breaks == len(found)

    # And a send that keeps the rules stays so, whatever its run's own fields say.
    kept = pipeline.run_policy(world, "base", lam=1.0)
    change = _work_mode("remote", "onsite").fields
    assert change is not None
    rewritten = replace(kept, slates=replace(kept.slates, scene=world.scene.with_fields(change)))
    assert _breaks_by_the_fields_of(world, rewritten) > 0
    assert pipeline.breaks(world, rewritten) == []


def test_rule_breaks_use_confirmed_preferences_only(world: World) -> None:
    """An unconfirmed change is no limit yet, so the reference checker does not see it."""
    run = pipeline.run_policy(world, "base", lam=1.0)
    panel = world.scene.panel
    unconfirmed = tuple(
        replace(view, readings=(view.readings[0], replace(view.readings[0], facts={})))
        for view in panel.views
    )
    emptied = tuple(replace(view, readings=tuple(reversed(view.readings))) for view in unconfirmed)
    assert emptied[0].readings[0].facts == {}

    def with_views(views: tuple[View, ...]) -> World:
        return replace(world, scene=replace(world.scene, panel=replace(panel, views=views)))

    planted = pipeline.run_policy(world, "base", _work_mode("hybrid", "remote"), lam=1.0)
    assert pipeline.breaks(with_views(unconfirmed), run) == []
    assert pipeline.breaks(with_views(unconfirmed), planted) == pipeline.breaks(world, planted)
    assert pipeline.breaks(with_views(emptied), planted) == []


@pytest.mark.parametrize("unsure", [replay.CANNOT_TELL, replay.UNLABELLED])
def test_an_uncertain_label_counts_as_bad_when_the_threshold_is_chosen(
    world: World, unsure: int
) -> None:
    code = world.labels["code"]
    known = pipeline.calibrate(world, "base")
    full = world.with_labels("full", np.where(code == replay.BAD, unsure, code).astype(np.int8))
    assert pipeline.calibrate(full, "base", label_source="full") == known
    # Read as good, the same pairs would let everything through.
    lenient = world.with_labels("full", np.full_like(code, replay.GOOD))
    assert known is not None
    assert pipeline.calibrate(lenient, "base", label_source="full") == 1.0 > known


def test_unknown_people_are_refused(world: World) -> None:
    with pytest.raises(ValueError, match="nobody"):
        world.ids("nobody")


def test_replaying_the_ledger_gives_the_same_decisions(world: World, tmp_path: Path) -> None:
    corpus = world.scene.corpus
    prefs: dict[str, PrefEvent] = {}
    for view in world.scene.panel.views:
        for fact in view.readings[0].facts.values():
            prefs |= {event.event_id: event for event in fact.sources}
    hasher = reasons.shown_hasher(
        dict(zip(corpus.opening_ids, corpus.openings, strict=True)),
        dict(zip(corpus.opening_ids, corpus.fields, strict=True)),
        prefs,
    )
    database = db.connect(tmp_path / "ledger.sqlite")
    db.metadata.create_all(database)
    for policy in world.policies:
        run = pipeline.run_policy(world, policy)
        given = engine.ledger(run, "code", hasher)
        assert db.write_ledger(database, run, given) == len(given.events) > 0
        fresh = replace(world, _slates={})
        again = engine.ledger(pipeline.run_policy(fresh, policy), "code", hasher)
        assert db.write_ledger(database, run, again) == 0
        stored = {e.event_id: e for e in db.read_ledger(database, given.run_id)}
        assert stored == {e.event_id: e for e in again.events}
    database.dispose()


# --------------------------------------------------------------------------------------
# Variances for the simulation
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "truth",
    [
        simulate.Settings(),
        simulate.Settings(
            bad_share=0.35, score_strength=1.2, visible_employer_share=0.2,
            visible_person_share=0.4, hidden_employer_sd=0.8, hidden_person_sd=0.3,
            employer_size_exponent=0.2,
        ),
    ],
    ids=["assumed", "other"],
)  # fmt: skip
def test_the_measures_recover_what_a_simulation_was_given(truth: simulate.Settings) -> None:
    """Averaged over panels from the simulation's own model.

    With 200 employers of similar size a panel says enough about employers. With a few large
    ones their shared part is noisy, although right on average.
    """
    truth = replace(truth, employers=200)
    found = []
    for n in range(12):
        rng = np.random.default_rng((7, n))
        people = simulate.draw_people(400, rng)
        jobs = simulate.draw_jobs(truth, simulate.draw_employers(truth, rng), people, rng, False)
        who = np.broadcast_to(np.arange(400)[:, None, None], jobs.risk.shape)
        found.append(
            variances.estimate(
                who.ravel(), jobs.employer.ravel(), jobs.risk.ravel(), jobs.bad.ravel()
            )
        )
    near = {
        "bad_share": 0.03, "employer_size_exponent": 0.1, "score_strength": 0.15,
        "visible_employer_share": 0.05, "visible_person_share": 0.05,
        "hidden_employer_sd": 0.12, "hidden_person_sd": 0.12,
    }  # fmt: skip
    for name, allowed in near.items():
        mean = float(np.mean([row[name] for row in found]))
        assert mean == pytest.approx(getattr(truth, name), abs=allowed), name


def test_the_file_is_a_settings_file_of_the_simulation(world: World, tmp_path: Path) -> None:
    measured = variances.measure(world)
    path = tmp_path / "measured.json"
    path.write_text(variances.to_json(measured), encoding="utf-8")
    loaded = simulate.Settings.load(path)
    assert set(measured) <= {f.name for f in fields(simulate.Settings)}
    assert list(json.loads(path.read_text("utf-8"))) == sorted(measured)
    assert loaded == replace(simulate.Settings(), **measured)
    assert measured == variances.measure(replace(world, _slates={}))


def test_evaluation_people_never_feed_the_simulation(world: World) -> None:
    with pytest.raises(ValueError, match="dev and calibration"):
        variances.measure(world, ("dev", "evaluate"))
    who = world.scene.panel.indices(world.ids("evaluate"))
    other = world.labels["code"].copy()
    other[who] = 1 - other[who]
    assert variances.measure(world.with_labels("code", other)) == variances.measure(world)
