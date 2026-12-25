"""The whole build and the fields report, on three invented postings."""

import json
import shutil

import pytest

from evals.fields_report import build_report, report_text
from morning_read.config import Settings, load_settings
from morning_read.fields.build import build, load_postings, save
from morning_read.fields.rules import FIELDS, merge, span_problems

SENTENCES = "evals/sentences.jsonl"


@pytest.fixture
def reported(recorded: Settings) -> Settings:
    save(recorded, build(recorded))
    (recorded.root / "evals").mkdir(exist_ok=True)
    shutil.copy(load_settings().root / SENTENCES, recorded.root / SENTENCES)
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
    assert report["checked_by_a_person"]["text"] == "checked by a person: 0 of 50"
    assert json.loads(report_text(report)) == report


def test_the_report_needs_no_posting_text(reported: Settings) -> None:
    before = report_text(build_report(reported))
    shutil.rmtree(reported.raw)
    shutil.rmtree(reported.work)
    assert report_text(build_report(reported)) == before


def test_the_report_says_when_there_is_nothing_to_score(project: Settings) -> None:
    with pytest.raises(ValueError, match="no merged fields yet"):
        build_report(project)
