"""The same rules on the real corpus and the 40 dev people. No label and no score is used here.

Evaluation people are left out of the database that these tests build, so none can be looked at
by accident. The risk model and the threshold are invented: only rules are tested.
"""

from __future__ import annotations

from itertools import product
from pathlib import Path

import numpy as np
import pytest

from evals.pipeline import load_risk_model
from morning_read import build_db, checks, db, engine, reasons, replay
from morning_read.config import load_settings
from morning_read.prefs.state import current_state
from morning_read.schemas import DecisionEvent, PrefEvent
from morning_read.text import Cities
from morning_read.world import Scene, panel_from_events

from ._engine_world import BASE, POLICIES, STRETCH, changed, model

SETTINGS = load_settings({})
NEEDED = [SETTINGS.frozen / f"{n}.jsonl" for n in ("openings", "fields", "reader_fields", "people")]
NEEDED.append(SETTINGS.fixtures / "read_person")
MISSING = [str(path) for path in NEEDED if not path.exists()]
pytestmark = pytest.mark.skipif(bool(MISSING), reason=f"not recorded yet: {', '.join(MISSING)}")
CAPPED = changed(BASE, exposure__panel_cap_per_opening=3)
World = tuple[Scene, dict[str, tuple[PrefEvent, ...]], Path]


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> World:
    path = tmp_path_factory.mktemp("db") / "dev.sqlite"
    build_db.build(SETTINGS, path, ("dev",))
    database = db.connect(path)
    people = db.load_people(database)
    corpus = db.load_corpus(database, SETTINGS.data)
    day = db.meta(database)["capture_date"]
    return Scene(corpus, panel_from_events(people, [day] * 5)), people, path


def test_dev_people_only(world: World) -> None:
    scene, people, path = world
    assert len(people) == 40 and all(people.values())
    assert people == db.load_people(db.connect(path), "dev")
    assert not db.load_people(db.connect(path), "calibrate", "evaluate")
    assert scene.corpus.live.shape == (5, len(scene.corpus.openings))


def test_two_builds_hold_the_same_rows(world: World, tmp_path: Path) -> None:
    second = build_db.build(SETTINGS, tmp_path / "again.sqlite", ("dev",)).path
    dumps = []
    for path in (world[2], second):
        with db.connect(path).connect() as connection:
            dumps.append([connection.execute(t.select()).all() for t in db.metadata.sorted_tables])
    assert dumps[0] == dumps[1]


@pytest.mark.parametrize("policy", [BASE, STRETCH, CAPPED], ids=lambda p: p.id)
def test_limits_and_checks_hold(world: World, policy: engine.Policy) -> None:
    scene, people, _ = world
    run = engine.run(scene, policy, model(), 0.4, seed=1)
    assert run.sent.any()
    resolve = Cities.load(SETTINGS.data / "cities.yaml").resolve
    for p, m in np.ndindex(run.sent.shape[:2]):
        row = [o for o in run.slates.openings[p, m].tolist() if o >= 0]
        assert len({scene.corpus.company_of[o] for o in row}) == len(row) <= 3
        state = current_state(
            people[scene.panel.person_ids[p]], scene.panel.person_ids[p], scene.corpus.dates[-1]
        )
        for o in row:
            for name, found in checks.evaluate(
                policy, scene.corpus.postings[o], state, resolve
            ).items():
                assert found.result != "fail"
                assert found.result == "pass" or getattr(policy.checks, name).on_unknown == "flag"
    who, morning, slot = np.nonzero(run.slates.openings >= 0)
    pairs = list(zip(who.tolist(), run.slates.openings[who, morning, slot].tolist(), strict=True))
    assert len(set(pairs)) == len(pairs)  # nothing comes back within five days
    if policy is CAPPED:
        for m in range(5):
            day = run.slates.openings[:, m]
            assert np.bincount(day[day >= 0]).max() <= 3


@pytest.mark.parametrize("policy", [BASE, CAPPED], ids=lambda p: p.id)
def test_the_order_of_people_changes_nothing(world: World, policy: engine.Policy) -> None:
    scene, people, _ = world
    names = list(people)
    np.random.default_rng(1).shuffle(names)
    other = Scene(
        scene.corpus, panel_from_events({n: people[n] for n in names}, scene.corpus.dates[-1:] * 5)
    )
    one, two = (engine.run(s, policy, model(), 0.4, seed=1) for s in (scene, other))
    assert np.array_equal(one.stage, two.stage) and np.array_equal(one.shown, two.shown)
    assert one.run_id("code") == two.run_id("code")


def test_a_stricter_threshold_only_removes_sends(world: World) -> None:
    slates = engine.run_slates(world[0], BASE, model())
    sent = [engine.decide(slates, lam, seed=1).sent for lam in (0.2, 0.4, 0.8)]
    assert not (sent[0] & ~sent[1]).any() and not (sent[1] & ~sent[2]).any()


def test_base_against_itself_changes_nothing(world: World) -> None:
    one, two = (engine.run(world[0], BASE, model(), 0.4, seed=1) for _ in range(2))
    nothing = np.full((40, len(world[0].corpus.openings)), replay.UNLABELLED, dtype=np.int8)
    found = replay.compare(one, two, nothing, label_source="code", rule=None, seed=1, draws=200)
    assert found.changes == () and not found.versions[0].d_bad.draws.any()


def test_the_ledger_is_stored_once_and_every_row_has_words(world: World, tmp_path: Path) -> None:
    scene, people, _ = world
    prefs = {e.event_id: e for events in people.values() for e in events}
    openings = dict(zip(scene.corpus.opening_ids, scene.corpus.openings, strict=True))
    fields = dict(zip(scene.corpus.opening_ids, scene.corpus.fields, strict=True))
    hasher = reasons.shown_hasher(openings, fields, prefs)
    run = engine.run(scene, BASE, model(), 0.4, seed=1)
    given = engine.ledger(run, "code", hasher)
    database = db.connect(tmp_path / "ledger.sqlite")
    db.metadata.create_all(database)
    assert db.write_ledger(database, run, given) == len(given.events)
    assert db.write_ledger(database, run, engine.ledger(run, "code", hasher)) == 0
    stored = {e.event_id: e for e in db.read_ledger(database, given.run_id)}
    assert stored == {e.event_id: e for e in given.events}

    def sentence(row: DecisionEvent) -> reasons.Told:
        return reasons.tell(row, openings[row.opening_id], fields[row.opening_id], prefs)

    for row in given.events:
        told = sentence(row)
        assert told.reason and "None" not in told.text and "_" not in told.reason.split("“")[0]
        assert reasons.trace(row.checks, openings[row.opening_id], fields[row.opening_id], prefs)


def test_the_shipped_policies_are_the_ones_tested() -> None:
    assert set(POLICIES) >= {"base", "stretch-1y"}


def test_what_the_rule_about_a_free_place_changes(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Counts the mornings on which dev people get another question, or none, because a job is
    asked about only if a place is free (SPEC section 4). Read the count with `pytest -s`. It uses
    the committed risk model, every published policy and a row of thresholds."""
    if not (SETTINGS.policies / "risk@1.json").is_file():
        pytest.skip("the risk model is not committed yet")
    fitted = load_risk_model(SETTINGS)
    policies = [p for _, p in sorted(POLICIES.items())]
    thresholds = [n / 20 for n in range(1, 20)]
    slates = [engine.run_slates(world[0], p, fitted) for p in policies]
    pairs = list(product(slates, thresholds))
    after = [engine.decide(s, lam, seed=1) for s, lam in pairs]
    monkeypatch.setattr(engine._Room, "possible", lambda self, at: np.ones(len(at), dtype=np.bool_))
    monkeypatch.setattr(engine._Room, "certain", lambda self, row: True)
    before = [engine.decide(s, lam, seed=1) for s, lam in pairs]
    assert all(np.array_equal(a.sent, b.sent) for a, b in zip(after, before, strict=True))
    changed_on = sum(
        int((a.ask_row != b.ask_row).sum()) for a, b in zip(after, before, strict=True)
    )
    asked = sum(int((a.ask_row >= 0).sum()) for a in after)
    print(
        f"dev people: {changed_on} of {sum(a.ask_row.size for a in after)} person-mornings change, "
        f"{asked} questions asked, {len(policies)} policies, {len(thresholds)} thresholds"
    )
    assert asked > 0
