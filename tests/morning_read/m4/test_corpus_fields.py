"""The frozen fields of the real corpus. Each test skips until the file it reads exists."""

import json
from pathlib import Path

import pytest

from evals.fields_report import build_report, report_text
from morning_read.capture import raw_text
from morning_read.config import load_settings
from morning_read.corpus import read_openings
from morning_read.fields.build import build, load_refs
from morning_read.fields.read import load_guide, posting_refs
from morning_read.fields.rules import FIELDS, merge, span_problems
from morning_read.model_client import FixtureStore, hash_text, read_jsonl
from morning_read.schemas import MergedField, ReaderField

SETTINGS = load_settings()
FIELDS_PATH = SETTINGS.frozen / "fields.jsonl"
READERS_PATH = SETTINGS.frozen / "reader_fields.jsonl"
STORE = FixtureStore(SETTINGS.fixtures)


def need(path: Path, made_by: str) -> None:
    if not path.is_file():
        pytest.skip(f"{path.relative_to(SETTINGS.root)} does not exist yet; {made_by} writes it")


def rows() -> tuple[list[MergedField], list[ReaderField]]:
    need(FIELDS_PATH, "`mr fields build`")
    need(READERS_PATH, "`mr fields build`")
    return (
        [MergedField.model_validate(row) for row in read_jsonl(FIELDS_PATH)],
        [ReaderField.model_validate(row) for row in read_jsonl(READERS_PATH)],
    )


def test_every_opening_has_its_committed_hashes() -> None:
    need(SETTINGS.frozen / "openings.jsonl", "`mr freeze`")
    assert set(load_refs(SETTINGS)) == {row.content_hash for row in read_openings(SETTINGS)}


def test_every_opening_has_seven_merged_fields() -> None:
    merged, _ = rows()
    wanted = {(row.content_hash, name) for row in read_openings(SETTINGS) for name in FIELDS}
    assert {(row.content_hash, row.name) for row in merged} == wanted
    assert len(merged) == len(wanted)


def test_spans_hold_without_raw_text() -> None:
    merged, readers = rows()
    assert span_problems([*merged, *readers], lambda content_hash: None) == []


def test_spans_hold_against_raw_text() -> None:
    merged, readers = rows()
    texts = {key: raw_text(key, SETTINGS) for key in {row.content_hash for row in merged}}
    if None in texts.values():
        pytest.skip("raw posting text is not on this disk; `mr refetch` gets it")
    assert span_problems([*merged, *readers], texts.get) == []


def test_merged_values_follow_from_the_committed_readings() -> None:
    merged, readers = rows()
    grouped: dict[str, list[ReaderField]] = {}
    for row in readers:
        grouped.setdefault(row.content_hash, []).append(row)
    again = {
        (row.content_hash, row.name): (row.state, row.value)
        for key, group in grouped.items()
        for row in merge(key, group, None)
    }
    assert again == {(row.content_hash, row.name): (row.state, row.value) for row in merged}


def test_the_build_from_raw_text_gives_the_committed_files() -> None:
    merged, readers = rows()
    if any(raw_text(row.content_hash, SETTINGS) is None for row in read_openings(SETTINGS)):
        pytest.skip("raw posting text is not on this disk; `mr refetch` gets it")
    built = build(SETTINGS, allow_missing=True)
    assert built.merged == merged and built.readers == readers


def test_system_and_reference_answers_are_apart() -> None:
    tasks = {
        "system": STORE.rows("read_posting"),
        "reference": [*STORE.rows("reference_read"), *STORE.rows("adjudicate")],
    }
    if not all(tasks.values()):
        pytest.skip("no recorded posting reads of both kinds yet; `mr packs import` writes them")
    for part in ("pack_id", "prompt_version", "agent_run_id"):
        system, reference = ({getattr(row, part) for row in tasks[side]} for side in tasks)
        assert not system & reference, part
    first, second = (
        {
            row.pack_id
            for row in tasks["reference"]
            if row.task == "reference_read" and row.replicate == run
        }
        for run in (0, 1)
    )
    assert not first & second


def test_recorded_reads_are_of_the_committed_text_and_guide() -> None:
    found = [*STORE.rows("read_posting"), *STORE.rows("reference_read")]
    if not found:
        pytest.skip("no recorded posting reads yet; `mr packs import` writes them")
    guide, known = hash_text(load_guide(SETTINGS.prompts)), load_refs(SETTINGS)
    for row in found:
        key = row.input_refs["posting"]
        assert row.input_refs == posting_refs(key, str(known[key]["posting_text"]), guide)


def test_the_committed_report_is_what_the_files_give() -> None:
    path = SETTINGS.reports / "fields.json"
    need(path, "`python -m evals.fields_report`")
    text = path.read_text("utf-8")
    assert text == report_text(build_report(SETTINGS))
    report = json.loads(text)
    for part in ("accuracy", "accuracy_rules_only", "reference_reads_agree"):
        assert set(report[part]) == set(FIELDS)
    assert report["checked_by_a_person"]["text"].startswith("checked by a person: ")
    assert report["sentences"]["open_ended"]["max_null"] == 40
