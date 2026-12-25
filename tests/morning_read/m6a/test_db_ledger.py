"""The append-only ledger, the loaders and the build from committed files."""

from __future__ import annotations

import dataclasses
import json
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import sqlalchemy as sa

from morning_read import build_db, db, engine, reasons
from morning_read.hashing import hash_json
from morning_read.prefs.state import current_state
from morning_read.risk import FEATURES
from morning_read.schemas import CANARIES, DecisionEvent, ReaderField
from morning_read.world import Scene

from ._engine_world import (
    BASE,
    DAYS,
    ROOT,
    STRETCH,
    build_corpus,
    changed,
    made_up_labels,
    model,
    opening,
    panel,
    person_events,
    random_people,
    random_rows,
    small_scene,
    years,
)

SCENE = small_scene()
MODEL = model()


def words(event: DecisionEvent) -> str | None:
    n = SCENE.corpus.index_of[event.opening_id]
    told = reasons.tell(event, SCENE.corpus.openings[n], SCENE.corpus.fields[n], {})
    return reasons.shown_hash(event, told.text)


def make(policy: Any = BASE, lam: float | None = 0.35) -> tuple[engine.Run, engine.Ledger]:
    result = engine.run(SCENE, policy, MODEL, lam, seed=1)
    return result, engine.ledger(result, "code", words)


@pytest.fixture
def empty(tmp_path: Path) -> sa.Engine:
    database = db.connect(tmp_path / "test.sqlite")
    db.metadata.create_all(database)
    return database


def count(database: sa.Engine, table: sa.Table) -> int:
    with database.connect() as connection:
        return int(connection.execute(sa.select(sa.func.count()).select_from(table)).scalar_one())


def test_events_and_counts_cover_every_opening_once() -> None:
    result, given = make()
    people, openings = SCENE.panel.person_ids, SCENE.corpus.opening_ids
    assert len(given.events) == len(given.risks) == len({e.event_id for e in given.events})
    assert len(given.events) + sum(n for *_, n in given.counts) == len(people) * 5 * len(openings)
    seen = Counter((e.morning, e.person_id, e.stage) for e in given.events)
    seen.update({(m, p, stage): n for m, p, stage, n in given.counts})
    for (m, person_id, stage), n in seen.items():
        row = result.stage[SCENE.panel.index_of[person_id], m - 1]
        assert (row == engine.CODE[stage]).sum() == n
    actions = Counter(e.action for e in given.events)
    assert actions["SEND"] == result.sent.sum() > 0
    assert actions["ASK"] == (result.ask_row >= 0).sum() > 0
    places = [e for e in given.events if e.slate_position]
    assert len(places) == (result.slates.openings >= 0).sum()


def test_the_next_20_survivors_are_the_best_ones_left_out() -> None:
    easy = {"p0200": person_events("p0200", {"years_experience": 5.0})}  # few limits
    scene = Scene(build_corpus(random_rows(3, 300)), panel(random_people(3, 10) | easy))
    result = engine.run(scene, BASE, MODEL, 0.35, seed=1)
    given = engine.ledger(result, "code", lambda e: None)
    full = 0
    for p, person_id in enumerate(scene.panel.person_ids):
        for m, rows in enumerate(result.slates.mornings):
            left = (rows.person == p) & ~rows.held & (result.slates.places[m] == 0)
            expected = [scene.corpus.opening_ids[o] for o in rows.opening[left][:20].tolist()]
            stored = [
                e.opening_id
                for e in given.events
                if e.person_id == person_id and e.morning == m + 1 and e.slate_position is None
                and not e.reason_code.startswith("ask")
            ]  # fmt: skip
            assert stored == expected
            full += len(stored) == 20
    assert full


def test_the_fields_of_an_event() -> None:
    result, given = make()
    for e in given.events:
        assert (e.action == "SEND") == (e.stage == "sent") == (e.shown_position is not None)
        assert e.p_send == (1.0 if e.action == "SEND" else 0.0)
        assert (e.shown_hash is None) == (e.action == "HOLD")
        assert e.risk is not None and (e.action != "SEND" or e.risk <= 0.35)
        assert all(check.field_ref for check in e.checks.values())
        assert e.canary == CANARIES["decision"]
    by_morning: dict[tuple[str, int], list[DecisionEvent]] = {}
    for e in given.events:
        if e.action == "SEND":
            by_morning.setdefault((e.person_id, e.morning), []).append(e)
    for sent in by_morning.values():
        assert sorted(e.shown_position or 0 for e in sent) == list(range(1, len(sent) + 1))
        assert all(e.p_position == pytest.approx(1 / len(sent)) for e in sent)
    mixed = [s for s in by_morning.values() if len(s) > 1]
    assert any(sorted(s, key=lambda e: e.shown_position or 0) != sorted(s, key=lambda e: e.slate_position or 0) for s in mixed)  # fmt: skip
    slated = Counter((e.morning, e.opening_id) for e in given.events if e.slate_position)
    assert all(e.panel_count_today == slated[e.morning, e.opening_id] for e in given.events)
    assert result.lam == 0.35


def test_withheld_items_keep_their_chance_of_being_sent() -> None:
    _, given = make(changed(BASE, explore__withhold_epsilon=0.4), 0.6)
    withheld = [e for e in given.events if e.reason_code == "withheld_at_random"]
    assert withheld and all(e.p_send == 0.6 and e.action == "HOLD" for e in withheld)


def test_running_again_adds_no_rows_and_the_ledger_replays(empty: sa.Engine) -> None:
    result, given = make()
    assert db.write_ledger(empty, result, given) == len(given.events)
    sizes = [count(empty, table) for table in (db.RUN, db.DECISION_EVENT, db.STAGE_COUNT)]
    again, second = make()
    assert db.write_ledger(empty, again, second) == 0
    assert sizes == [count(empty, t) for t in (db.RUN, db.DECISION_EVENT, db.STAGE_COUNT)]
    lines = [json.dumps(e.row(), sort_keys=True) for e in given.events]
    assert lines == [json.dumps(e.row(), sort_keys=True) for e in second.events]

    stored = {e.event_id: e for e in db.read_ledger(empty, given.run_id)}
    assert stored == {e.event_id: e for e in given.events}
    with empty.connect() as connection:
        row = connection.execute(sa.select(db.RUN)).mappings().one()
    replayed = engine.run(SCENE, BASE, MODEL, row["lambda"], seed=row["seed"])
    assert {e.event_id: e for e in engine.ledger(replayed, "code", words).events} == stored


def test_each_run_has_its_own_rows(empty: sa.Engine) -> None:
    for policy, lam in ((BASE, 0.35), (STRETCH, 0.35), (BASE, 0.5), (BASE, None)):
        result, given = make(policy, lam)
        assert db.write_ledger(empty, result, given) == len(given.events)
    assert count(empty, db.RUN) == 4


def test_a_stored_row_is_never_rewritten(empty: sa.Engine) -> None:
    result, given = make()
    db.write_ledger(empty, result, given)
    first = given.events[0].model_copy(update={"reason_code": "something_else"})
    broken = dataclasses.replace(given, events=(first,), risks=(), counts=())
    with pytest.raises(db.RowChanged):
        db.write_ledger(empty, result, broken)
    assert {e.event_id: e for e in db.read_ledger(empty, given.run_id)}[
        first.event_id
    ] == given.events[0]


def test_labels_are_replaced_by_source(empty: sa.Engine) -> None:
    table = made_up_labels(SCENE)

    def rows(names: tuple[str, str], source: str = "code") -> list[db.Row]:
        return [
            {
                "person_id": p, "opening_id": o, "source": source, "rater": "code", "replicate": 0,
                "grade": names[table[i, j]], "cannot_tell": False, "quote_ref": None,
                "pack_id": None, "inclusion_prob": None,
            }
            for i, p in enumerate(SCENE.panel.person_ids[:3])
            for j, o in enumerate(SCENE.corpus.opening_ids)
        ]  # fmt: skip

    db.replace_labels(empty, "judge", rows(("good", "good"), "judge")[:1])
    db.replace_labels(empty, "code", rows(("bad", "good")))
    db.replace_labels(empty, "code", rows(("good", "bad")))
    found = db.load_labels(empty, "code")
    assert len(found) == 3 * len(SCENE.corpus.openings) == count(empty, db.LABEL) - 1
    first = (SCENE.panel.person_ids[0], SCENE.corpus.opening_ids[0])
    assert found[first] == ("bad" if table[0, 0] else "good")
    with pytest.raises(ValueError, match="source"):
        db.replace_labels(empty, "code", rows(("good", "bad"), "judge"))


def test_messages_match_whatever_their_case_and_quotes() -> None:
    first = db.message_key("My father is unwell, so I'm back in Jaipur for now.")
    assert first == db.message_key("  my father is unwell so i\u2019m back in  Jaipur for now")
    assert first != db.message_key("My father is unwell, so I'm back in Pune for now.")
    assert db.message_key("C++") != db.message_key("C")


def test_no_table_uses_what_only_sqlite_has() -> None:
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable

    for table in db.metadata.sorted_tables:
        assert "CREATE TABLE" in str(CreateTable(table).compile(dialect=postgresql.dialect()))


def test_two_readers_disagree_only_when_both_state_a_value() -> None:
    def row(reader: str, name: str, value: Any, posting: str) -> ReaderField:
        ref = {"start": 0, "end": 3, "span_hash": "sha256:" + "0" * 64, "multiple": False}
        return ReaderField.model_validate(
            {
                "content_hash": "sha256:" + posting * 64, "name": name, "reader": reader,
                "value": value, "state": "stated" if value else "not_stated",
                "quote_ref": ref if value and name != "skills" else None, "ats_field": None,
                "canary": "MRCANARY-FIELD-2c91",
            }
        )  # fmt: skip

    rows = [
        row("rules", "work_mode", "remote", "a"), row("model", "work_mode", "hybrid", "a"),
        row("rules", "work_mode", "remote", "b"), row("model", "work_mode", None, "b"),
        row("rules", "work_mode", "remote", "c"), row("model", "work_mode", "remote", "c"),
        row("rules", "skills", ["java"], "d"), row("model", "skills", ["sql"], "d"),
    ]  # fmt: skip
    assert build_db.readers_disagree(rows) == {"sha256:" + "a" * 64}


def test_a_run_without_events_is_stored_too(empty: sa.Engine) -> None:
    """Impossible preferences: nothing passes, and the counts by stage say why."""
    engineer = {"p0001": person_events("p0001", {"role_families": ["software"]})}
    rows = [(opening(0, "Acme", "Account Executive"), {"role_family": "gtm"})]
    result = engine.run(Scene(build_corpus(rows), panel(engineer)), BASE, MODEL, 0.35, seed=1)
    given = engine.ledger(result, "code", lambda e: None)
    assert given.events == () and given.label_source == "code"
    assert [db.write_ledger(empty, result, given) for _ in range(2)] == [0, 0]
    assert (count(empty, db.RUN), count(empty, db.STAGE_COUNT)) == (1, 5)
    assert db.read_ledger(empty, given.run_id) == ()


@pytest.mark.parametrize("name", ["run", "decision_event", "stage_count"])
@pytest.mark.parametrize("change", ["UPDATE {0} SET run_id = 'x'", "DELETE FROM {0}"])
def test_the_database_refuses_to_change_the_ledger(
    empty: sa.Engine, name: str, change: str
) -> None:
    db.write_ledger(empty, *make())
    before = count(empty, db.metadata.tables[name])
    with pytest.raises(sa.exc.IntegrityError, match="append-only"), empty.begin() as connection:
        connection.execute(sa.text(change.format(name)))
    assert count(empty, db.metadata.tables[name]) == before > 0


def test_the_run_id_covers_everything_a_run_is_made_from() -> None:
    result, given = make()
    other = Scene(build_corpus(random_rows(2, 60)), SCENE.panel)
    fewer = Scene(SCENE.corpus, panel(random_people(1, 11)))
    runs = [
        engine.run(other, BASE, MODEL, 0.35, seed=1), engine.run(fewer, BASE, MODEL, 0.35, seed=1),
        engine.run(SCENE, BASE, model(n_unknown=0.4), 0.35, seed=1),
        engine.run(SCENE, BASE, MODEL, 0.35, seed=1, transforms=engine.Transforms("planted")),
        engine.run(SCENE, BASE, MODEL, 0.35, seed=2), result,
    ]  # fmt: skip
    ids = [run.run_id("code") for run in runs]
    assert len({*ids, result.run_id("full")}) == 7 and ids[-1] == given.run_id


@pytest.mark.parametrize("name", ["cities.yaml", "skills.yaml"])
def test_a_change_to_a_name_table_gives_another_run_id(tmp_path: Path, name: str) -> None:
    for table in ("cities.yaml", "skills.yaml"):
        shutil.copy(ROOT / "data" / table, tmp_path / table)
    database = db.connect(tmp_path / "world.sqlite")
    db.metadata.create_all(database)
    about = {"mornings": DAYS, "readers_disagree": []}
    with database.begin() as connection:
        db.add_rows(
            connection, db.META, [{"key": k, "value": json.dumps(v)} for k, v in about.items()]
        )

    def input_hash() -> str:
        scene = Scene(db.load_corpus(database, tmp_path), SCENE.panel)
        return engine.run(scene, BASE, MODEL, 0.35, seed=1).input_hash

    before = input_hash()
    assert input_hash() == before
    with (tmp_path / name).open("a", encoding="utf-8") as file:
        file.write("\n# changed\n")
    assert input_hash() != before


def test_the_stored_values_are_those_of_the_run() -> None:
    """The five values a reader follows from a decision back to what it was made of."""
    result, given = make()
    corpus, people, events = SCENE.corpus, SCENE.panel, random_people(1, 12)
    reasons_seen = set()
    for e in given.events:
        p, m, o = people.index_of[e.person_id], e.morning - 1, corpus.index_of[e.opening_id]
        rows = result.slates.mornings[m]
        [row] = np.flatnonzero((rows.person == p) & (rows.opening == o))
        assert e.risk == rows.risk[row]
        if e.slate_position:
            assert e.risk == result.slates.risks[p, m, e.slate_position - 1]
        assert e.lambda_ == result.lam == 0.35
        assert e.content_hash == corpus.openings[o].content_hash
        state = current_state(events[e.person_id], e.person_id, DAYS[m])
        assert e.pref_state_hash == hash_json(state.content())
        assert e.stage == engine.STAGES[result.stage[p, m, o]]
        if e.action == "ASK":
            [open_check] = [n for n, c in e.checks.items() if c.result == "unknown"]
            assert e.reason_code in (f"ask:{open_check}", f"ask_change:{open_check}")
        else:
            expected = {"sent": "fits", "gate_hold": "risk_above_limit"}.get(e.stage, e.stage)
            assert e.reason_code == expected
        reasons_seen.add(e.reason_code.partition(":")[0])
    assert reasons_seen >= {"fits", "risk_above_limit", "ask", "below_slate", "company_limit"}


def test_a_reason_and_a_risk_worked_out_by_hand() -> None:
    """Risk is 1 / (1 + e^-0.2) with every weight at zero: 0.549833997312."""
    flat = model(**dict.fromkeys(FEATURES, 0.0))
    me = person_events("p0001", {"years_experience": 3.0})
    rows = [(opening(0, "Acme", "Engineer"), {"experience_years": years(2)})]
    scene = Scene(build_corpus(rows), panel({"p0001": me}))
    for lam, reason in ((0.55, "fits"), (0.54, "risk_above_limit")):
        run = engine.run(scene, BASE, flat, lam, seed=1)
        first = engine.ledger(run, "code", lambda e: None).events[0]
        assert (first.reason_code, first.risk, first.lambda_) == (reason, 0.549833997312, lam)
