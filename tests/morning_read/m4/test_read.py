"""Items for the readers, and their recorded answers turned into rows. All postings invented."""

import json
import shutil

import pytest

from evals import posting_items
from morning_read.config import Settings, load_settings
from morning_read.fields.build import (
    build,
    load_committed,
    load_postings,
    load_refs,
    make_reader,
    save_refs,
)
from morning_read.fields.read import adjudicate_refs, load_guide, posting_refs
from morning_read.model_client import (
    FixtureMissing,
    FixtureStore,
    fixture_key,
    hash_text,
    load_prompt,
)
from morning_read.packs import export, plan, read_items


def keys_without_text(settings: Settings) -> dict[str, set[str]]:
    """Every fixture key, from committed files alone."""
    guide = hash_text(load_guide(settings.prompts))
    keys: dict[str, set[str]] = {
        "read_posting": set(),
        "reference_read": set(),
        "adjudicate": set(),
    }
    for content_hash, row in load_refs(settings).items():
        assert row["posting_text"] is not None
        refs = posting_refs(content_hash, row["posting_text"], guide)
        keys["read_posting"].add(fixture_key("read_posting", "read_posting@1", refs))
        for run in (0, 1):
            keys["reference_read"].add(fixture_key("reference_read", "reference_read@1", refs, run))
        if row["read_a"] and row["read_b"]:
            both = adjudicate_refs(refs, row["read_a"], row["read_b"])
            keys["adjudicate"].add(fixture_key("adjudicate", "adjudicate@1", both))
    return keys


def test_the_same_keys_with_and_without_raw_text(recorded: Settings) -> None:
    with_text = {
        task: {
            fixture_key(task, f"{task}@1", item.input_refs, item.replicate)
            for item in read_items(recorded, task)
        }
        for task in ("read_posting", "reference_read", "adjudicate")
    }
    shutil.rmtree(recorded.raw)
    shutil.rmtree(recorded.work)
    assert keys_without_text(recorded) == with_text
    store = FixtureStore(recorded.fixtures)
    for task, keys in with_text.items():
        assert {row.key for row in store.rows(task)} == keys


def test_items_hold_the_text_and_the_guide_only(project: Settings) -> None:
    postings = load_postings(project)
    items = posting_items.read_items(project, postings, [0, 1], "reference_read")
    assert len(items) == 6 and {item.replicate for item in items} == {0, 1}
    for item in items:
        assert set(item.blocks) == {"posting_text", "field_guide"}
        assert set(item.input_refs) == {"posting", "posting_text", "field_guide"}
    text = next(
        i.blocks["posting_text"] for i in items if "lamps to hotels" in i.blocks["posting_text"]
    )
    assert text == "Sell lamps to hotels, with care.\nTitle: Account Executive\nLocation: Kochi"


def test_two_reference_reads_never_share_a_pack(recorded: Settings) -> None:
    rows = FixtureStore(recorded.fixtures).rows("reference_read")
    packs = {run: {row.pack_id for row in rows if row.replicate == run} for run in (0, 1)}
    assert packs[0] and packs[1] and not packs[0] & packs[1]


def test_only_differences_go_to_the_third_reader(recorded: Settings) -> None:
    items = read_items(recorded, "adjudicate")
    shown = {
        item.blocks["posting_text"].split("Title: ")[1].split("\n")[0]: [
            json.loads(item.blocks[name]) for name in ("read_a", "read_b")
        ]
        for item in items
    }
    assert set(shown) == {"Backend Engineer", "Account Executive"}
    a, b = shown["Backend Engineer"]
    assert a == [{"name": "work_mode", "value": "hybrid", "state": "stated",
                  "quote": "three days a week in the office"}]  # fmt: skip
    assert b == [{"name": "work_mode", "value": None, "state": "not_stated", "quote": None}]
    assert shown["Account Executive"][1][0]["state"] == "no_answer"
    assert "CANARY" not in json.dumps(shown)


def test_reference_rows_are_what_was_agreed_or_settled(recorded: Settings) -> None:
    built = build(recorded)
    backend = next(p for p in load_postings(recorded) if p.title == "Backend Engineer")
    rows = {
        row.name: row
        for row in built.readers
        if row.reader == "reference" and row.content_hash == backend.content_hash
    }
    assert len(rows) == 7
    assert rows["work_mode"].value == "hybrid"
    assert rows["skills"].value == ["python", "postgresql"]
    # A quote from the head of the listing names the listing's field, never offsets past the text.
    assert (rows["location"].quote_ref, rows["location"].ats_field) == (None, "location")
    assert (rows["role_family"].quote_ref, rows["role_family"].ats_field) == (None, "title")
    ref = rows["experience_years"].quote_ref
    assert ref and backend.text[ref.start : ref.end] == "7+ years of experience"


def test_answers_read_the_same_without_posting_text(recorded: Settings) -> None:
    built = build(recorded)
    shutil.rmtree(recorded.raw)
    shutil.rmtree(recorded.work)
    reader = make_reader(recorded)
    again = []
    for known in load_committed(recorded):
        found = reader.without_text(known)
        again += [*found.model.rows.values(), *found.reference]
    before = [row for row in built.readers if row.reader in ("model", "reference")]
    assert sorted(map(str, again)) == sorted(map(str, before)) and len(again) == 42


def test_a_missing_answer_is_an_error_unless_given_up(project: Settings) -> None:
    postings = load_postings(project)
    save_refs(project, postings)
    with pytest.raises(FixtureMissing):
        make_reader(project).read(postings[0])
    with pytest.raises(FixtureMissing):
        build(project)
    built = build(project, allow_missing=True)
    assert len(built.missing) == 9
    assert {row.reader for row in built.readers} == {"ats", "rules"} and len(built.merged) == 21


def test_missing_raw_text_is_an_error(project: Settings) -> None:
    shutil.rmtree(project.raw / "text")
    with pytest.raises(ValueError, match=r"no raw text for 3 openings.*never in git.*make m4"):
        load_postings(project)


def test_prompts_are_different_and_give_nothing_away() -> None:
    settings = load_settings()
    texts = [
        load_prompt(settings.prompts, f"{t}@1")
        for t in ("read_posting", "reference_read", "adjudicate")
    ]
    texts.append(load_guide(settings.prompts))
    assert len(set(texts)) == 4
    for text in texts:
        for word in (
            "policy",
            "polic",
            "planted",
            "evaluat",
            "judge fit",
            "benchmark",
            "send",
            "morning",
        ):
            assert word not in text.lower(), word


def test_packs_hold_ten_and_twenty(project: Settings) -> None:
    postings = load_postings(project)
    from morning_read.packs import write_items

    write_items(project, "reference_read", posting_items.read_items(project, postings, [0, 1], "x"))
    assert (
        plan(
            project, "reference_read", read_items(project, "reference_read"), "reference_read@1"
        ).packs
        == 2
    )
    assert (
        len(
            export(
                project, "reference_read", read_items(project, "reference_read"), "reference_read@1"
            )
        )
        == 2
    )
