"""The frozen fields of the real corpus. Each test skips until the file it reads exists."""

import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any

import pytest

from evals.fields_report import (
    build_report,
    load_runs,
    load_sentences,
    report_text,
    score_reads,
    score_sentences,
)
from morning_read.capture import raw_text
from morning_read.config import load_settings
from morning_read.corpus import file_hash, read_lock, read_openings
from morning_read.fields.build import build, load_committed, load_refs, make_reader
from morning_read.fields.read import load_guide, posting_refs
from morning_read.fields.rules import FIELDS, RulesReader, merge, span_problems, to_rows
from morning_read.model_client import FixtureStore, hash_text, read_jsonl
from morning_read.schemas import MergedField, ReaderField
from morning_read.text import find_quote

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


def test_every_stored_quote_is_still_one_that_would_be_accepted() -> None:
    """Whole words and numbers, at a place whose words have the stored hash."""
    _, readers = rows()
    checked = 0
    for row in readers:
        text = raw_text(row.content_hash, SETTINGS)
        if text is None:
            pytest.skip("raw posting text is not on this disk; `mr refetch` gets it")
        if row.quote_ref:
            found = find_quote(text, text[row.quote_ref.start : row.quote_ref.end])
            assert found is not None and found.start <= row.quote_ref.start
            assert found.span_hash == row.quote_ref.span_hash
            checked += 1
    assert checked


def test_merged_values_follow_from_the_committed_readings() -> None:
    merged, readers = rows()
    grouped: dict[str, list[ReaderField]] = {}
    for row in readers:
        grouped.setdefault(row.content_hash, []).append(row)
    again = [row for key in sorted(grouped) for row in merge(key, grouped[key], None)]
    assert without_words(again) == without_words(merged)


def without_words(rows: list[MergedField]) -> dict[tuple[str, str], dict[str, Any]]:
    """Everything a row holds but the quoted words, which `span_hash` stands for."""
    return {(r.content_hash, r.name): {**r.row(), "span": None} for r in rows}


def test_model_and_reference_rows_follow_from_the_recorded_answers() -> None:
    """Values, states, offsets, hashes and listing fields. Needs no posting text."""
    _, readers = rows()
    reader = make_reader(SETTINGS)
    again = []
    for known in load_committed(SETTINGS):
        found = reader.without_text(known)
        again += [*found.model.rows.values(), *found.reference]
    committed = [row for row in readers if row.reader in ("model", "reference")]

    def order(row: ReaderField) -> tuple[str, str, str]:
        return row.content_hash, row.name, row.reader

    assert sorted(again, key=order) == sorted(committed, key=order)


def test_rows_from_the_listing_follow_from_the_openings() -> None:
    """Places and role families come from the title and place, which are committed."""
    _, readers = rows()
    rules = RulesReader.load(SETTINGS.data)
    found = {(row.content_hash, row.name, row.reader): row for row in readers}
    for opening in read_openings(SETTINGS):
        read = rules.read("", opening.title, opening.location_text)
        for name in ("location", "role_family"):
            row = found[opening.content_hash, name, "rules"]
            if read[name].state == "stated":
                assert (row.value, row.ats_field) == (
                    to_rows(opening.content_hash, "rules", {name: read[name]})[0].value,
                    read[name].ats_field,
                )


def test_the_field_files_are_the_locked_ones() -> None:
    """Rows of the rules reader cannot be made again without posting text. The lock covers them."""
    rows()
    lock = read_lock(SETTINGS)
    for path in (FIELDS_PATH, READERS_PATH):
        assert lock.files[path.name] == file_hash(path)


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
    manifest = {row["pack_id"]: row for row in read_jsonl(SETTINGS.manifest)}
    used = {}
    for side, answers in tasks.items():
        packs = {row.pack_id for row in answers}
        assert packs <= set(manifest), f"{side}: a pack is not in the manifest"
        used[side] = {
            "pack": packs,
            "prompt": {row.prompt_version for row in answers},
            "prompt in the manifest": {manifest[pack]["prompt_version"] for pack in packs},
            "role": {manifest[pack]["role"] for pack in packs},
            "agent run": {manifest[pack]["agent_run_id"] for pack in packs},
        }
        assert used[side]["prompt"] == used[side]["prompt in the manifest"]
        assert all(used[side].values())
    for part, system in used["system"].items():
        assert not system & used["reference"][part], part
    # A new agent for every pack, so no run read for both sides or read a posting twice.
    everything = used["system"]["pack"] | used["reference"]["pack"]
    assert len({manifest[pack]["agent_run_id"] for pack in everything}) == len(everything)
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
    assert report["checked_by_a_person"]["line"].startswith("checked by a person: ")
    assert report["sentences"]["open_ended"]["max_null"] == 40
    for part in ("accuracy", "accuracy_rules_only"):
        for row in report[part].values():
            sources = row["by_source"].values()
            assert sum(source["n"] for source in sources) == row["n"]
            assert sum(source["hits"] for source in sources) == row["hits"]
    held_out = report["sentences"]["held_out"]
    assert held_out["open_ended"]["max_null"] == 33 and held_out["other"]["hits"] == 117


def test_the_logged_sentence_scores_can_be_recomputed_from_git() -> None:
    """Every logged run, the held-out one first, scored again with the reader of its commit."""
    rows, runs = load_sentences(SETTINGS.root), load_runs(SETTINGS.root)
    assert [run["held_out"] for run in runs] == [n == 0 for n in range(len(runs))]
    code = (
        "import json, sys; from pathlib import Path; "
        "from morning_read.fields.rules import RulesReader; "
        "reader = RulesReader.load(Path(sys.argv[1])); "
        "reads = [reader.read(t)['experience_years'] for t in json.load(sys.stdin)]; "
        "print(json.dumps([[r.state, r.value] for r in reads]))"
    )
    for run in runs:
        with tempfile.TemporaryDirectory() as folder:
            command = ["git", "archive", run["commit"], "src/morning_read", "data"]
            done = subprocess.run(command, cwd=SETTINGS.root, capture_output=True, check=False)
            if done.returncode:
                pytest.skip(f"commit {run['commit']} is not in this clone; fetch the full history")
            with tarfile.open(fileobj=io.BytesIO(done.stdout)) as archive:
                archive.extractall(folder, filter="data")
            reads = json.loads(
                subprocess.run(
                    [sys.executable, "-c", code, f"{folder}/data"],
                    input=json.dumps([row["text"] for row in rows]),
                    env={**os.environ, "PYTHONPATH": f"{folder}/src"},
                    cwd=folder,
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
            )
        scores = score_reads(rows, [(state, value) for state, value in reads])
        found = (scores["open_ended"]["max_null"], scores["other"]["hits"])
        assert found == (run["open_ended"], run["other"]), run


def test_the_last_logged_run_is_the_reader_as_it_is() -> None:
    scores = score_sentences(load_sentences(SETTINGS.root), RulesReader.load(SETTINGS.data))
    last = load_runs(SETTINGS.root)[-1]
    assert (scores["open_ended"]["max_null"], scores["other"]["hits"]) == (
        last["open_ended"],
        last["other"],
    )
