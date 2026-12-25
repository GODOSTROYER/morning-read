"""Work packs: what goes in, what is let back in, and what is never sent."""

import hashlib
import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from morning_read import packs
from morning_read.config import Settings, load_settings
from morning_read.model_client import (
    TASKS,
    FixtureStore,
    canonical_json,
    fixture_key,
    hash_text,
    lock_prompt,
    make_client,
    read_jsonl,
)
from morning_read.schemas import CANARIES, JudgeGrade, ManifestRow, Pack

PEOPLE = {f"person{n}": f"I want hybrid work, reason {n}." for n in range(3)}
POSTINGS = {
    f"job{n}": f"Role {n}. You will own the payments ledger from end to end. Hybrid, Bengaluru."
    for n in range(40)
}
POLICY = "Grade as a careful friend would."


@pytest.fixture
def config(tmp_path: Path) -> Settings:
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    for task in TASKS:
        (prompts / f"{task}@1.md").write_text(f"Do this: {task}.")
        lock_prompt(prompts, f"{task}@1")
    return load_settings({"MR_ROOT": str(tmp_path)})


def pair(person: str, job: str, replicate: int = 0, group: int | None = 5) -> packs.WorkItem:
    return packs.WorkItem(
        blocks={"person_text": PEOPLE[person], "posting_text": POSTINGS[job], "fit_policy": POLICY},
        input_refs={
            "person": hash_text(PEOPLE[person]),
            "posting": hash_text(POSTINGS[job]),
            "fit_policy": hash_text(POLICY),
        },
        replicate=replicate,
        group=group,
    )


def generic(task: str) -> packs.WorkItem:
    blocks = {name: f"text of {name}" for name in TASKS[task].blocks}
    return packs.WorkItem(blocks, {name: hash_text(text) for name, text in blocks.items()})


def changed(item: packs.WorkItem, **blocks: str) -> packs.WorkItem:
    """The item with other text in some blocks, and refs that fit the text."""
    texts = {**item.blocks, **blocks}
    refs = {name: hash_text(text) for name, text in texts.items()}
    return packs.WorkItem(texts, refs, item.replicate, item.group)


def load_pack(config: Settings, pack_id: str) -> Pack:
    return Pack.model_validate_json((config.packs / f"{pack_id}.json").read_text())


GOOD = {"grade": 2, "cannot_tell": False, "quote": "Hybrid, Bengaluru", "why": "The city suits."}


def answer(config: Settings, pack_id: str, **changed: Any) -> None:
    """Write an answer file: GOOD for every item, except the items named in `changed`."""
    pack = load_pack(config, pack_id)
    answers = {item.item_id: changed.get(item.item_id, GOOD) for item in pack.items}
    number = pack_id.rpartition("-")[2]
    write_answers(config, pack_id, f"judge-run-{number}", answers)


def write_answers(config: Settings, pack_id: str, run: str, answers: dict[str, Any]) -> None:
    config.answers.mkdir(parents=True, exist_ok=True)
    row = {"pack_id": pack_id, "agent_run_id": run, "answers": answers}
    (config.answers / f"{pack_id}.json").write_text(json.dumps(row))


# --- what goes in ---------------------------------------------------------------------


@pytest.mark.parametrize("task", sorted(TASKS))
def test_a_request_holds_exactly_its_allowed_blocks(config: Settings, task: str) -> None:
    expected = {
        "write_person": {"card", "style"},
        "read_person": {"person_text"},
        "write_message": {"message_brief"},
        "read_message": {"message_text", "current_prefs"},
        "read_posting": {"posting_text", "field_guide"},
        "reference_read": {"posting_text", "field_guide"},
        "adjudicate": {"posting_text", "field_guide", "read_a", "read_b"},
        "write_planted": {"planted_brief"},
        "judge_fit": {"person_text", "posting_text", "fit_policy"},
    }[task]
    [pack_id] = packs.export(config, task, [generic(task)], f"{task}@1")
    pack = load_pack(config, pack_id)
    for item in pack.items:
        assert set(pack.shared_blocks) | set(item.blocks) == expected
        assert not set(pack.shared_blocks) & set(item.blocks)

    item = generic(task)
    extra = packs.WorkItem({**item.blocks, "system_fields": "x"}, item.input_refs)
    missing = packs.WorkItem(dict(list(item.blocks.items())[1:]), item.input_refs)
    for bad in (extra, missing):
        with pytest.raises(packs.WrongBlocks):
            packs.export(config, task, [bad], f"{task}@1")


@pytest.mark.parametrize("kind", sorted(CANARIES))
def test_a_canary_in_any_block_stops_the_export(config: Settings, kind: str) -> None:
    clean = pair("person0", "job0")
    for block in clean.blocks:
        other = pair("person0", "job1")
        leaky = changed(other, **{block: f"before {CANARIES[kind]} after"})
        with pytest.raises(packs.CanaryLeak):
            packs.export(config, "judge_fit", [clean, leaky], "judge_fit@1")
    assert not config.packs.exists()


def test_the_pack_tells_the_agent_its_run_id_and_hides_the_keys(config: Settings) -> None:
    [pack_id] = packs.export(config, "judge_fit", [pair("person0", "job0")], "judge_fit@1")
    assert pack_id == "judge-0001"
    text = (config.packs / f"{pack_id}.json").read_text()
    pack = load_pack(config, pack_id)
    assert "judge-run-0001" in pack.instructions and pack.instructions.startswith("Do this")
    assert pack.answer_schema["properties"].keys() == {"grade", "cannot_tell", "quote", "why"}
    key = fixture_key("judge_fit", "judge_fit@1", pair("person0", "job0").input_refs)
    assert key not in text and "sha256:" not in text and '"group"' not in text
    mapping = json.loads((config.packs / f"{pack_id}.map.json").read_text())
    assert mapping["items"]["i01"]["key"] == key


def test_the_fixed_part_of_the_instructions_is_pinned() -> None:
    """Prompt versions cannot cover this text, so a change to it must be a deliberate one."""
    digest = hashlib.sha256(packs.FRAME.encode()).hexdigest()
    assert digest == packs.FRAME_SHA256


def test_judge_packs_hold_one_person_and_at_most_fifteen_postings(config: Settings) -> None:
    items = [pair(person, f"job{n}") for n in range(20) for person in ("person0", "person1")]
    ids = packs.export(config, "judge_fit", items, "judge_fit@1")
    loaded = [load_pack(config, pack_id) for pack_id in ids]
    assert sorted(len(pack.items) for pack in loaded) == [5, 5, 15, 15]
    for pack in loaded:
        assert set(pack.shared_blocks) == {"person_text", "fit_policy"}
    first = [item.blocks["posting_text"] for item in loaded[0].items]
    assert first == [POSTINGS[f"job{n}"] for n in range(15)]  # the builder's order is kept


def test_repeats_never_share_a_pack(config: Settings) -> None:
    items = [pair("person0", "job0", replicate=r, group=2) for r in (0, 1)]
    assert len(packs.export(config, "judge_fit", items, "judge_fit@1")) == 2


def test_judge_packs_mix_groups_in_the_order_given(config: Settings) -> None:
    """A pack of one group only, or with one group on top, would show which pairs are planted."""
    groups = [5, 1, 6, 1, 5]
    items = [pair("person0", f"job{n}", group=g) for n, g in enumerate(groups)]
    items.insert(0, pair("person1", "job0", group=4))
    first, second = packs.export(config, "judge_fit", items, "judge_fit@1")
    assert [i.blocks["posting_text"] for i in load_pack(config, first).items] == [
        POSTINGS[f"job{n}"] for n in range(5)
    ]
    maps = [json.loads((config.packs / f"{x}.map.json").read_text()) for x in (first, second)]
    assert [m["group"] for m in maps] == [1, 4]  # the lowest group of a pack, lowest first


def test_other_tasks_keep_groups_apart(config: Settings) -> None:
    base = generic("read_posting")
    items = [
        packs.WorkItem(i.blocks, i.input_refs, group=g)
        for g in (1, 2)
        for i in [changed(base, posting_text=f"posting {g}")]
    ]
    assert len(packs.export(config, "read_posting", items, "read_posting@1")) == 2


def test_an_item_listed_twice_counts_in_its_lowest_group(config: Settings) -> None:
    items = [pair("person0", "job0", group=g) for g in (None, 7, 3, 5)]
    items += [pair("person0", f"job{n}", group=4) for n in (1, 2)]
    plan = packs.plan(config, "judge_fit", items, "judge_fit@1", cap=1)
    assert [(g.group, g.items, g.within_cap) for g in plan.groups] == [(3, 1, 1), (4, 2, 0)]


@pytest.mark.parametrize(
    ("task", "block"), [(t, b) for t in sorted(TASKS) for b in TASKS[t].blocks]
)
def test_every_block_must_match_one_of_its_hashes(config: Settings, task: str, block: str) -> None:
    item = generic(task)
    stale = packs.WorkItem({**item.blocks, block: "changed since"}, item.input_refs)
    with pytest.raises(packs.WrongRefs, match=block):
        packs.export(config, task, [stale], f"{task}@1")
    with pytest.raises(packs.WrongRefs, match=block):
        packs.plan(config, task, [stale], f"{task}@1")
    assert not config.packs.exists()


def test_two_different_items_with_one_key_are_refused(config: Settings) -> None:
    item = pair("person0", "job0")
    swapped = {
        **item.blocks,
        "person_text": item.blocks["posting_text"],
        "posting_text": item.blocks["person_text"],
    }
    with pytest.raises(ValueError, match="two different items"):
        packs.export(
            config,
            "judge_fit",
            [item, packs.WorkItem(swapped, item.input_refs)],
            "judge_fit@1",
        )


@pytest.mark.parametrize("wrong", [{"group": 0}, {"group": -1}, {"replicate": -1}])
def test_a_group_or_repeat_number_that_cannot_be_recorded_is_refused(
    config: Settings, wrong: dict[str, int]
) -> None:
    item = pair("person0", "job0")
    bad = packs.WorkItem(item.blocks, item.input_refs, **{"group": 1, **wrong})
    with pytest.raises(ValueError, match=next(iter(wrong))):
        packs.export(config, "judge_fit", [bad], "judge_fit@1")
    assert not config.packs.exists()


def test_run_ids_differ_between_tasks_of_one_role(config: Settings) -> None:
    first = packs.export(config, "read_person", [generic("read_person")], "read_person@1")
    second = packs.export(config, "read_posting", [generic("read_posting")], "read_posting@1")
    assert (first, second) == (["system-reader-0001"], ["system-reader-0002"])


def test_an_unlocked_or_foreign_prompt_is_refused(config: Settings) -> None:
    (config.prompts / "judge_fit@1.md").write_text("Changed.")
    with pytest.raises(ValueError, match="template changed"):
        packs.export(config, "judge_fit", [pair("person0", "job0")], "judge_fit@1")
    with pytest.raises(ValueError, match="not a prompt for"):
        packs.export(config, "judge_fit", [pair("person0", "job0")], "read_person@1")


# --- planning -------------------------------------------------------------------------


def test_plan_counts_groups_in_order_against_the_cap_and_writes_nothing(config: Settings) -> None:
    items = [pair("person0", f"job{n}", group=5) for n in range(6)]
    items += [pair("person1", f"job{n}", group=1) for n in range(4)]
    before = sorted(config.root.rglob("*"))
    plan = packs.plan(config, "judge_fit", items, "judge_fit@1", cap=7)
    assert sorted(config.root.rglob("*")) == before
    assert [(g.group, g.items, g.within_cap) for g in plan.groups] == [(1, 4, 4), (5, 6, 3)]
    assert (plan.items, plan.within_cap, plan.done, plan.to_export) == (10, 7, 0, 7)
    assert packs.plan(config, "judge_fit", items, "judge_fit@1").cap == 4000


def test_export_stops_at_the_cap_in_group_order(config: Settings) -> None:
    items = [pair("person0", f"job{n}", group=5) for n in range(6)]
    items += [pair("person1", f"job{n}", group=1) for n in range(4)]
    ids = packs.export(config, "judge_fit", items, "judge_fit@1", cap=7)
    sent = [item.blocks["posting_text"] for i in ids for item in load_pack(config, i).items]
    assert len(sent) == 7
    assert POSTINGS["job3"] not in sent[4:]  # group 1 is complete, group 5 is cut


def test_items_survive_a_round_trip_through_the_work_folder(config: Settings) -> None:
    items = [pair("person0", "job0"), pair("person1", "job1", replicate=1, group=None)]
    packs.write_items(config, "judge_fit", items)
    assert packs.read_items(config, "judge_fit") == items
    with pytest.raises(packs.NoItems, match="read_person"):
        packs.read_items(config, "read_person")


# --- what is let back in --------------------------------------------------------------


@pytest.fixture
def exported(config: Settings) -> Iterator[tuple[Settings, str]]:
    items = [pair("person0", f"job{n}") for n in range(3)]
    [pack_id] = packs.export(config, "judge_fit", items, "judge_fit@1")
    yield config, pack_id


def test_good_answers_become_fixtures_that_replay(exported: tuple[Settings, str]) -> None:
    config, pack_id = exported
    answer(config, pack_id)
    report = packs.import_answers(config, "judge_fit", "2026-12-26")
    assert (report.accepted, report.rejected) == (3, [])

    refs = pair("person0", "job1").input_refs
    result = make_client(config).complete("judge_fit", "judge_fit@1", refs, JudgeGrade, str)
    row = result.fixture.row()
    start, end = row["response"]["quote_ref"]["start"], row["response"]["quote_ref"]["end"]
    assert POSTINGS["job1"][start:end] == "Hybrid, Bengaluru"
    assert row["response"]["quote_ref"]["span_hash"] == hash_text("Hybrid, Bengaluru")
    assert (row["recorded_by"], row["recorded_at"]) == ("claude-code-subagent", "2026-12-26")
    assert (row["pack_id"], row["usage"]) == (pack_id, None)
    stored = "".join(path.read_text() for path in config.fixtures.rglob("*.jsonl"))
    assert "Hybrid, Bengaluru" not in stored and '"quote"' not in stored


def test_the_manifest_records_what_the_pack_held(exported: tuple[Settings, str]) -> None:
    config, pack_id = exported
    answer(config, pack_id)
    packs.import_answers(config, "judge_fit", "2026-12-26")
    [row] = read_jsonl(config.manifest)
    ManifestRow.model_validate(row)
    refs = {ref for n in range(3) for ref in pair("person0", f"job{n}").input_refs.values()}
    pack = json.loads((config.packs / f"{pack_id}.json").read_text())
    assert row == {
        "pack_id": pack_id,
        "task": "judge_fit",
        "role": "judge",
        "agent_run_id": "judge-run-0001",
        "prompt_version": "judge_fit@1",
        "blocks": ["fit_policy", "person_text", "posting_text"],
        "input_hashes": sorted(refs),
        "request_hash": hash_text(canonical_json(pack)),
        "canary_clean": True,
        "group": 5,
    }


def test_importing_twice_changes_nothing(exported: tuple[Settings, str]) -> None:
    config, pack_id = exported
    answer(config, pack_id)
    packs.import_answers(config, "judge_fit", "2026-12-26")
    before = {path: path.read_bytes() for path in config.fixtures.rglob("*.jsonl")}
    assert packs.import_answers(config, "judge_fit", "2026-12-27").accepted == 0
    config.pack_state.unlink()  # as after a lost disk
    packs.import_answers(config, "judge_fit", "2026-12-27")
    assert {path: path.read_bytes() for path in config.fixtures.rglob("*.jsonl")} == before


LONG = "word " * 26
BAD_ANSWERS: dict[str, tuple[Any, str]] = {
    "schema": ({**GOOD, "grade": 7}, "schema"),
    "extra key": ({**GOOD, "score": 1}, "schema"),
    "not an object": ("2", "schema"),
    "quote not there": ({**GOOD, "quote": "Fully remote"}, "quote is not in the text"),
    "why copies the posting": (
        {**GOOD, "why": "Good: will own the payments ledger from day one."},
        "repeats the posting",
    ),
    "broken unicode": ({**GOOD, "why": "Suits \ud83d them."}, "unicode"),
    "canary": ({**GOOD, "why": f"See {CANARIES['card']}."}, "canary"),
}


@pytest.mark.parametrize("case", sorted(BAD_ANSWERS))
def test_a_bad_answer_is_rejected_and_the_rest_are_kept(
    exported: tuple[Settings, str], case: str
) -> None:
    config, pack_id = exported
    bad, reason = BAD_ANSWERS[case]
    answer(config, pack_id, i02=bad)
    report = packs.import_answers(config, "judge_fit", "2026-12-26")
    assert report.accepted == 2
    [rejection] = report.rejected
    assert (rejection.pack_id, rejection.item_id) == (pack_id, "i02")
    assert reason in rejection.reason
    key = fixture_key("judge_fit", "judge_fit@1", pair("person0", "job1").input_refs)
    assert FixtureStore(config.fixtures).find("judge_fit", key) is None


def test_a_span_that_is_too_long_is_rejected(config: Settings) -> None:
    item = changed(pair("person0", "job0"), posting_text=LONG)
    [pack_id] = packs.export(config, "judge_fit", [item], "judge_fit@1")
    answer(config, pack_id, i01={**GOOD, "quote": LONG.strip()})
    [rejection] = packs.import_answers(config, "judge_fit", "2026-12-26").rejected
    assert "26 words" in rejection.reason


def test_an_existing_key_with_another_response_is_rejected(
    exported: tuple[Settings, str],
) -> None:
    config, pack_id = exported
    answer(config, pack_id)
    packs.import_answers(config, "judge_fit", "2026-12-26")
    config.pack_state.unlink()
    answer(config, pack_id, i01={**GOOD, "grade": 0})
    before = {path: path.read_bytes() for path in config.fixtures.rglob("*.jsonl")}
    [rejection] = packs.import_answers(config, "judge_fit", "2026-12-26").rejected
    assert "different response" in rejection.reason
    assert {path: path.read_bytes() for path in config.fixtures.rglob("*.jsonl")} == before


def test_an_unknown_pack_is_rejected(exported: tuple[Settings, str]) -> None:
    config, _ = exported
    write_answers(config, "judge-0099", "judge-run-0099", {"i01": GOOD})
    [rejection] = packs.import_answers(config, "judge_fit", "2026-12-26").rejected
    assert (rejection.pack_id, rejection.reason) == ("judge-0099", "unknown pack id")
    assert not config.manifest.exists()


def test_an_answer_from_the_wrong_run_or_an_unreadable_file_rejects_every_item(
    exported: tuple[Settings, str],
) -> None:
    config, pack_id = exported
    write_answers(config, pack_id, "judge-run-0002", dict.fromkeys(("i01", "i02", "i03"), GOOD))
    report = packs.import_answers(config, "judge_fit", "2026-12-26")
    assert report.accepted == 0
    assert {r.reason for r in report.rejected} == {"agent_run_id is not judge-run-0001"}
    [again] = packs.export(
        config, "judge_fit", [pair("person0", f"job{n}") for n in range(3)], "judge_fit@1"
    )
    (config.answers / f"{again}.json").write_text('{"answers": []}')
    report = packs.import_answers(config, "judge_fit", "2026-12-26")
    assert len(report.rejected) == 3 and "answer file" in report.rejected[0].reason


@pytest.mark.parametrize("cut", [0, 1, 40, -1])
def test_a_half_written_file_costs_no_try_and_is_read_later(
    exported: tuple[Settings, str], cut: int
) -> None:
    config, pack_id = exported
    answer(config, pack_id)
    path = config.answers / f"{pack_id}.json"
    whole = path.read_text()
    path.write_text(whole[:cut])
    report = packs.import_answers(config, "judge_fit", "2026-12-26")
    [rejection] = report.rejected
    assert (report.packs, rejection.item_id) == ([], None)
    assert "still open" in rejection.reason
    assert not config.manifest.exists()
    [row] = packs.status(config, "judge_fit")
    assert (row.done, row.waiting, row.to_retry) == (0, 3, 0)

    path.write_text(whole)
    assert packs.import_answers(config, "judge_fit", "2026-12-26").accepted == 3


def test_an_answer_file_that_names_another_pack_is_refused(
    exported: tuple[Settings, str],
) -> None:
    config, pack_id = exported
    answer(config, pack_id)
    path = config.answers / f"{pack_id}.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "pack_id": "judge-0002"}))
    report = packs.import_answers(config, "judge_fit", "2026-12-26")
    assert report.accepted == 0
    assert {r.reason for r in report.rejected} == {f"pack_id is not {pack_id}"}


def test_the_manifest_says_when_a_pack_held_a_canary(exported: tuple[Settings, str]) -> None:
    """Export refuses such a pack, so this stands for one that got past it."""
    config, pack_id = exported
    path, map_path = (config.packs / f"{pack_id}{end}" for end in (".json", ".map.json"))
    path.write_text(path.read_text().replace("Role 0.", f"Role 0. {CANARIES['card']}"))
    pack = json.loads(path.read_text())
    mapping = {**json.loads(map_path.read_text()), "request_hash": hash_text(canonical_json(pack))}
    map_path.write_text(json.dumps(mapping))
    answer(config, pack_id)
    packs.import_answers(config, "judge_fit", "2026-12-26")
    [row] = read_jsonl(config.manifest)
    assert row["canary_clean"] is False


def test_a_manifest_row_with_other_contents_stops_before_anything_is_stored(
    exported: tuple[Settings, str],
) -> None:
    config, pack_id = exported
    answer(config, pack_id)
    packs.import_answers(config, "judge_fit", "2026-12-26")
    [row] = read_jsonl(config.manifest)
    config.manifest.write_text(canonical_json({**row, "group": 6}) + "\n")
    before = config.manifest.read_bytes()
    for path in [config.pack_state, *config.fixtures.glob("judge_fit/*.jsonl")]:
        path.unlink()
    with pytest.raises(ValueError, match="other contents"):
        packs.import_answers(config, "judge_fit", "2026-12-26")
    assert config.manifest.read_bytes() == before
    assert not list(config.fixtures.glob("judge_fit/*.jsonl"))


def test_exports_at_the_same_time_get_different_numbers(config: Settings) -> None:
    def export(n: int) -> list[str]:
        return packs.export(config, "judge_fit", [pair("person0", f"job{n}")], "judge_fit@1")

    with ThreadPoolExecutor(8) as pool:
        ids = [pack_id for found in pool.map(export, range(24)) for pack_id in found]
    assert sorted(ids) == [f"judge-{n:04d}" for n in range(1, 25)]


@pytest.mark.parametrize("command", ["export", "import"])
def test_pack_commands_wait_for_each_other(config: Settings, command: str) -> None:
    def run() -> object:
        if command == "import":
            return packs.import_answers(config, "judge_fit", "2026-12-26")
        return packs.export(config, "judge_fit", [pair("person0", "job0")], "judge_fit@1")

    with ThreadPoolExecutor(1) as pool:
        with packs.only_one(config):
            waiting = pool.submit(run)
            with pytest.raises(TimeoutError):
                waiting.result(timeout=0.3)
        assert waiting.result(timeout=20) is not None


@pytest.mark.parametrize("bad", [{}, {"i01": BAD_ANSWERS["schema"][0]}])
def test_a_number_known_only_from_the_state_is_not_used_again(
    exported: tuple[Settings, str], bad: dict[str, Any]
) -> None:
    config, pack_id = exported
    answer(config, pack_id, **bad)
    packs.import_answers(config, "judge_fit", "2026-12-26")
    config.manifest.unlink()
    for path in config.packs.iterdir():
        path.unlink()
    assert packs.export(config, "judge_fit", [pair("person1", "job0")], "judge_fit@1") == [
        "judge-0002"
    ]


def test_a_missing_item_is_a_rejection(exported: tuple[Settings, str]) -> None:
    config, pack_id = exported
    write_answers(config, pack_id, "judge-run-0001", {"i01": GOOD, "i03": GOOD})
    report = packs.import_answers(config, "judge_fit", "2026-12-26")
    assert [(r.item_id, r.reason) for r in report.rejected] == [("i02", "no answer")]
    [row] = packs.status(config, "judge_fit")
    assert (row.done, row.waiting, row.to_retry) == (2, 0, 1)


def test_a_pack_edited_after_export_is_refused(exported: tuple[Settings, str]) -> None:
    config, pack_id = exported
    answer(config, pack_id)
    path = config.packs / f"{pack_id}.json"
    path.write_text(path.read_text().replace("Hybrid, Bengaluru", "Hybrid, Bengaluru!", 1))
    report = packs.import_answers(config, "judge_fit", "2026-12-26")
    assert report.accepted == 0
    assert {r.reason for r in report.rejected} == {"the pack was changed after export"}


def test_a_rejected_item_is_retried_twice_and_then_left_unlabelled(config: Settings) -> None:
    items = [pair("person0", "job0"), pair("person0", "job1")]
    seen = []
    for _ in range(3):
        [pack_id] = packs.export(config, "judge_fit", items, "judge_fit@1")
        seen.append(pack_id)
        pack = load_pack(config, pack_id)
        bad = {i.item_id: BAD_ANSWERS["schema"][0] for i in pack.items if "Role 0" in str(i.blocks)}
        answer(config, pack_id, **bad)
        packs.import_answers(config, "judge_fit", "2026-12-26")
    assert seen == ["judge-0001", "judge-0002", "judge-0003"]
    assert len(load_pack(config, "judge-0003").items) == 1
    assert packs.export(config, "judge_fit", items, "judge_fit@1") == []
    [row] = packs.status(config, "judge_fit")
    assert (row.done, row.waiting, row.to_retry, row.unlabelled) == (1, 0, 0, 1)


def test_export_skips_what_is_done_or_already_out(exported: tuple[Settings, str]) -> None:
    config, pack_id = exported
    items = [pair("person0", f"job{n}") for n in range(5)]
    [second] = packs.export(config, "judge_fit", items, "judge_fit@1")
    assert len(load_pack(config, second).items) == 2
    [row] = packs.status(config, "judge_fit")
    assert (row.done, row.waiting) == (0, 5)
    answer(config, pack_id)
    packs.import_answers(config, "judge_fit", "2026-12-26")
    assert packs.export(config, "judge_fit", items, "judge_fit@1") == []
    [row] = packs.status(config, "judge_fit")
    assert (row.done, row.waiting) == (3, 2)


def test_pack_numbers_continue_after_a_lost_work_folder(exported: tuple[Settings, str]) -> None:
    config, pack_id = exported
    answer(config, pack_id)
    packs.import_answers(config, "judge_fit", "2026-12-26")
    for path in sorted(config.work.rglob("*"), reverse=True):
        path.rmdir() if path.is_dir() else path.unlink()
    assert packs.export(config, "judge_fit", [pair("person1", "job0")], "judge_fit@1") == [
        "judge-0002"
    ]


def test_field_reads_keep_offsets_and_drop_every_quote(config: Settings) -> None:
    guide, text = "Read these fields.", "Pune office.\nYou have 5+ years of experience."
    item = packs.WorkItem(
        {"field_guide": guide, "posting_text": text},
        {"field_guide": hash_text(guide), "posting": hash_text(text)},
    )
    [pack_id] = packs.export(config, "read_posting", [item], "read_posting@1")
    years = {"alternatives": [{"min": 5, "max": None, "condition": None}], "scope": "overall"}
    fields = [
        {"name": "experience_years", "value": years, "state": "stated", "quote": "5+ years"},
        {"name": "pay", "value": None, "state": "not_stated", "quote": None},
    ]
    write_answers(
        config,
        pack_id,
        "system-reader-run-0001",
        {"i01": {"task": "read_posting", "fields": fields}},
    )
    assert packs.import_answers(config, "read_posting", "2026-12-26").rejected == []
    [path] = (config.fixtures / "read_posting").iterdir()
    [row] = read_jsonl(path)
    stored = {field["name"]: field for field in row["response"]["fields"]}
    assert "quote" not in stored["experience_years"]
    ref = stored["experience_years"]["quote_ref"]
    assert text[ref["start"] : ref["end"]] == "5+ years"
    assert stored["pay"]["quote_ref"] is None


@pytest.mark.parametrize(
    ("condition", "ok"), [("with an MBA", True), ("office you have 5+ years of", False)]
)
def test_a_condition_may_not_copy_the_posting(config: Settings, condition: str, ok: bool) -> None:
    text = "Pune office.\nYou have 5+ years of experience."
    item = changed(generic("read_posting"), posting_text=text)
    [pack_id] = packs.export(config, "read_posting", [item], "read_posting@1")
    years = {"alternatives": [{"min": 5, "max": None, "condition": condition}], "scope": "overall"}
    field = {"name": "experience_years", "value": years, "state": "stated", "quote": "5+ years"}
    answers = {"i01": {"task": "read_posting", "fields": [field]}}
    write_answers(config, pack_id, "system-reader-run-0001", answers)
    report = packs.import_answers(config, "read_posting", "2026-12-26")
    assert report.accepted == int(ok)
    assert ok or "condition repeats the posting" in report.rejected[0].reason
