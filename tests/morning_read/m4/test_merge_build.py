"""The whole build and the fields report, on three invented postings."""

import json
import shutil
import subprocess
import sys
from typing import Any

import pytest

from evals.fields_report import (
    accuracy,
    ats_against_text,
    build_report,
    findings,
    merged_reads,
    report_text,
)
from morning_read.config import Settings, load_settings
from morning_read.fields.build import build, load_postings, save
from morning_read.fields.read import CANARY
from morning_read.fields.rules import FIELDS, merge, span_problems
from morning_read.model_client import hash_text, write_file
from morning_read.schemas import MergedField, ReaderField

SENTENCES = "evals/sentences.jsonl"


@pytest.fixture
def reported(recorded: Settings) -> Settings:
    save(recorded, build(recorded))
    (recorded.root / "evals").mkdir(exist_ok=True)
    for name in (SENTENCES, "evals/sentence_runs.jsonl"):
        shutil.copy(load_settings().root / name, recorded.root / name)
    return recorded


def test_only_merged_rows_hold_posting_text(recorded: Settings) -> None:
    built = build(recorded)
    save(recorded, built)
    assert len(built.merged) == 21
    stored = (recorded.frozen / "reader_fields.jsonl").read_text()
    assert "7+ years" not in stored and '"text"' not in stored
    texts = {posting.content_hash: posting.text for posting in load_postings(recorded)}
    assert span_problems([*built.merged, *built.readers], texts.get) == []


def test_the_build_is_the_same_twice(recorded: Settings) -> None:
    files = [recorded.frozen / name for name in ("fields.jsonl", "reader_fields.jsonl")]
    save(recorded, build(recorded))
    first = [path.read_bytes() for path in files]
    save(recorded, build(recorded))
    assert [path.read_bytes() for path in files] == first


def test_merged_values_follow_from_the_readings_alone(recorded: Settings) -> None:
    built = build(recorded)
    for key in {row.content_hash for row in built.merged}:
        again = merge(key, [row for row in built.readers if row.content_hash == key], None)
        before = [row for row in built.merged if row.content_hash == key]
        assert {r.name: (r.state, r.value) for r in again} == {
            r.name: (r.state, r.value) for r in before
        }


def test_the_report(reported: Settings) -> None:
    report = build_report(reported)
    assert report["postings"] == report["postings_with_a_reference"] == 3
    assert set(report["accuracy"]) == set(report["accuracy_rules_only"]) == set(FIELDS)
    # The model gives what the reference gives, except where the merge overrules it.
    assert report["accuracy_model_only"]["experience_years"]["value"] == 1
    # One of three pairs of reads differs on the work mode, and one read left out the pay.
    assert report["reference_reads_agree"]["work_mode"]["hits"] == 2
    assert report["reference_reads_agree"]["pay"]["hits"] == 2
    assert report["reference_reads_agree"]["location"]["hits"] == 3
    assert report["checked_by_a_person"]["line"] == "checked by a person: 0 of 50"
    assert json.loads(report_text(report)) == report


def test_the_report_needs_no_posting_text(reported: Settings) -> None:
    before = report_text(build_report(reported))
    shutil.rmtree(reported.raw)
    shutil.rmtree(reported.work)
    assert report_text(build_report(reported)) == before


def test_the_report_says_when_there_is_nothing_to_score(project: Settings) -> None:
    with pytest.raises(ValueError, match="no merged fields yet"):
        build_report(project)


def reading(content_hash: str, reader: str, value: str | None) -> ReaderField:
    listed = "employmentType" if reader == "ats" else "title"
    return ReaderField.model_validate(
        {
            "content_hash": content_hash,
            "name": "employment_type",
            "reader": reader,
            "value": value,
            "state": "stated" if value else "not_stated",
            "quote_ref": None,
            "ats_field": listed if value else None,
            "canary": CANARY,
        }
    )


def test_a_value_only_the_ats_gives_is_told_apart_from_one_in_the_text() -> None:
    """Three postings: the text is silent in one, says otherwise in one, and is all there is."""
    one, two, three = (f"sha256:{number:064x}" for number in range(3))
    rows = [
        *(reading(one, reader, None) for reader in ("rules", "model", "reference")),
        *(reading(two, reader, "contract") for reader in ("rules", "model", "reference")),
        *(reading(three, reader, "contract") for reader in ("rules", "model", "reference")),
        reading(one, "ats", "full_time"),
        reading(two, "ats", "full_time"),
    ]
    merged = [
        row
        for key in (one, two, three)
        for row in merge(key, [r for r in rows if r.content_hash == key], None)
        if row.name == "employment_type"
    ]
    found = accuracy(merged_reads(merged), rows)["employment_type"]
    assert (found["hits"], found["n"]) == (1, 3)
    ats, text = found["by_source"]["ats_field"], found["by_source"]["posting"]
    assert (ats["hits"], ats["n"], text["hits"], text["n"]) == (0, 2, 1, 1)
    assert ats["reference_not_stated"] == 1 and ats["reference_says_otherwise"] == 1


def test_the_winner_is_named_before_any_explanation(reported: Settings) -> None:
    lines = build_report(reported)["findings"]
    winners = [i for i, line in enumerate(lines) if "than the merged fields" in line]
    reasons = [i for i, line in enumerate(lines) if "never saw" in line]
    assert reasons and all(i < min(reasons) for i in winners)

    better = {"accuracy": {"pay": row(5)}, "accuracy_rules_only": {"pay": row(9)}}
    assert findings({**better, "accuracy_model_only": {"pay": row(5)}})[0] == (
        "The rules alone agree with the reference more often than the merged fields on: "
        "pay (9 against 5 of 10)."
    )


def row(hits: int) -> dict[str, Any]:
    source = {"hits": hits, "n": 10, "reference_not_stated": 0, "reference_says_otherwise": 0}
    return {"hits": hits, "n": 10, "by_source": {"ats_field": source, "posting": source}}


def test_scores_after_the_fixes_are_not_called_held_out(reported: Settings) -> None:
    sentences = build_report(reported)["sentences"]
    assert sentences["held_out"]["open_ended"] == {"gate": "FAIL", "max_null": 33, "n": 40}
    held_out = sentences["held_out"]["other"]
    assert (held_out["hits"], held_out["n"], held_out["result"]) == (117, 160, "MISSED")
    assert "not held out" in sentences["note"]
    assert sentences["other"]["result"] == "MISSED"


def test_the_licence_scan_accepts_the_report(reported: Settings) -> None:
    """The scan reads staged files only, so the report is staged in a repository of its own."""
    root = reported.root / "clone"
    write_file(root / "reports" / "fields.json", report_text(build_report(reported)))
    for command in (["init", "-q"], ["add", "--", "reports/fields.json"]):
        subprocess.run(["git", "-C", str(root), *command], check=True, capture_output=True)
    scan = [sys.executable, str(load_settings().root / "scripts/check_license.py")]
    done = subprocess.run([*scan, "--root", str(root)], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "checked 1 files" in done.stdout


def quoted(name: str, value: Any, text: str, words: str) -> ReaderField:
    start = text.index(words)
    digest = hash_text(words)
    ref = {"start": start, "end": start + len(words), "span_hash": digest, "multiple": False}
    row = {"content_hash": HASH, "name": name, "reader": "rules", "value": value}
    more = {"state": "stated", "quote_ref": ref, "ats_field": None, "canary": CANARY}
    return ReaderField.model_validate({**row, **more})


HASH = "sha256:" + "cd" * 32
LONG = [f"{name} " + " ".join(f"{name}{n}" for n in range(23)) for name in "abcde"]
"""Five invented quotes of 24 words. Four fit the 100 words of one posting."""
WORK: Any = {"alternatives": [{"min": 5, "max": None, "condition": None}], "scope": "overall"}
PAID = {"min": 1, "max": 2, "currency": "INR", "period": "year"}


def test_the_least_needed_quotes_give_up_their_words_first() -> None:
    text = ". ".join(LONG)
    values = {
        "role_family": "software",
        "employment_type": "full_time",
        "work_mode": "remote",
        "location": [{"country": "India", "city": None}],
        "experience_years": WORK,
    }
    rows = [
        quoted(name, v, text, words) for (name, v), words in zip(values.items(), LONG, strict=True)
    ]
    merged = {row.name: row for row in merge(HASH, rows, text)}
    assert merged["role_family"].span is None
    assert all(merged[name].span for name in values if name != "role_family")
    # The place and hash of the quote stay.
    assert merged["role_family"].start == 0 and merged["role_family"].span_hash

    same = [quoted(n, v, text, LONG[0]) for n, v in (("work_mode", "remote"), ("pay", PAID))]
    wider = quoted("experience_years", WORK, text, LONG[0][:60])
    kept = {row.name: row.span for row in merge(HASH, [*same, wider], text) if row.span}
    assert set(kept) == {"experience_years"}


def test_a_quote_that_does_not_fit_its_hash_is_a_problem() -> None:
    text = "Work from home. Ship lamps to Pune."
    row = merge(HASH, [quoted("work_mode", "remote", text, "Work from home")], text)
    good = next(r for r in row if r.name == "work_mode")
    assert span_problems([good], lambda _: None) == span_problems([good], lambda _: text) == []
    other = good.model_copy(update={"span": "Ship lamps"})
    assert "not that of the span" in span_problems([other], lambda _: None)[0]
    moved = good.model_copy(update={"start": 1, "end": 15})
    assert "something else there" in span_problems([moved], lambda _: text)[0]
    reader = quoted("work_mode", "remote", text, "Work from home")
    ref = reader.quote_ref
    assert ref
    shifted = reader.model_copy(update={"quote_ref": ref.model_copy(update={"start": 3})})
    assert "something else there" in span_problems([shifted], lambda _: text)[0]


def test_listing_fields_that_contradict_the_text_are_counted() -> None:
    one, two, three = (f"sha256:{number:064x}" for number in range(3))
    rows = [
        reading(one, "ats", "full_time"), reading(one, "model", "contract"),
        reading(two, "ats", "full_time"), reading(two, "model", "full_time"),
        reading(three, "ats", "full_time"), reading(three, "model", None),
    ]  # fmt: skip
    assert ats_against_text(rows)["employment_type"] == {
        "both_state_it": 2,
        "differ": 1,
        "kinds": {"listing field full_time, text contract": 1},
    }


def test_a_stated_row_has_a_source_and_a_silent_one_has_none() -> None:
    text = "Work from home."
    reader = quoted("work_mode", "remote", text, text)
    merged = next(r for r in merge(HASH, [reader], text) if r.name == "work_mode")
    silent = {"value": None, "state": "not_stated"}
    no_quote = {"span": None, "start": None, "end": None, "span_hash": None}
    for model, row, bare in (
        (ReaderField, reader.row(), {"quote_ref": None}),
        (MergedField, merged.row(), no_quote),
    ):
        model.model_validate(row)
        model.model_validate({**row, **bare, "ats_field": "workplaceType"})
        model.model_validate({**row, **bare, **silent})
        with pytest.raises(ValueError, match="needs a quote"):
            model.model_validate({**row, **bare})
        for source in ({}, {**bare, "ats_field": "workplaceType"}):
            with pytest.raises(ValueError, match="has no quote"):
                model.model_validate({**row, **source, **silent})
