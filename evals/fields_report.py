"""How well postings are read: `reports/fields.json`.

    python -m evals.fields_report              # writes the report; needs the merged fields
    python -m evals.fields_report sentences    # only the invented sentences; writes nothing

Accuracy is agreement with the reference fields, which a model read too. How many of those a
person has checked is printed beside it.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from morning_read.config import Settings, load_settings
from morning_read.fields.build import FIELDS_FILE, READER_FILE, load_committed, make_reader
from morning_read.fields.refcheck import DRAWN, load, load_unavailable, progress
from morning_read.fields.rules import (
    FIELDS,
    FieldRead,
    RulesReader,
    read_of,
    same_reading,
    skill_overlap,
)
from morning_read.model_client import FixtureMissing, read_jsonl, write_file
from morning_read.schemas import Experience, MergedField, ReaderField
from morning_read.stats import wilson

SENTENCES = Path("evals") / "sentences.jsonl"
RUNS = Path("evals") / "sentence_runs.jsonl"
FORMS = {"open_ended": 40, "range": 40, "skill_level": 40, "alternatives": 40, "silent": 40}
TARGET = 152
OUT = "fields.json"
Row = Mapping[str, Any]


def share(hits: int, n: int) -> dict[str, Any]:
    """A share with its 95% Wilson interval, or nulls if there is nothing to count."""
    low, high = wilson(hits, n) if n else (None, None)
    return {"hits": hits, "n": n, "value": hits / n if n else None, "low": low, "high": high}


# --------------------------------------------------------------------------------------
# Invented sentences
# --------------------------------------------------------------------------------------


def meaning(state: str, value: Mapping[str, Any] | None) -> tuple[Any, ...]:
    """What is compared: state, scope, each alternative's ends, and whether it has a condition."""
    if state != "stated" or value is None:
        return (state,)
    alternatives = [(a["min"], a["max"], a["condition"] is not None) for a in value["alternatives"]]
    return (state, value["scope"], sorted(alternatives, key=repr))


def first_number(text: str) -> tuple[Any, ...]:
    """The baseline: the first number in the text is the minimum."""
    found = re.search(r"\d+", text)
    return ("stated", "overall", [(float(found[0]), None, False)]) if found else ("not_stated",)


def load_sentences(root: Path) -> list[dict[str, Any]]:
    rows = read_jsonl(root / SENTENCES)
    count = {form: sum(row["form"] == form for row in rows) for form in FORMS}
    if count != FORMS or len(rows) != 200 or not all(row["synthetic"] is True for row in rows):
        raise ValueError(f"{SENTENCES} should hold 200 invented sentences, 40 of each form")
    for row in rows:
        if row["expected"]["value"] is not None:
            Experience.model_validate(_numbers_as_float(row["expected"]["value"]))
    return rows


def _numbers_as_float(value: Mapping[str, Any]) -> dict[str, Any]:
    return dict(json.loads(json.dumps(value), parse_int=float))


def open_ended_ok(state: str, value: Mapping[str, Any] | None) -> bool:
    """The gate of EVAL_PLAN 3.3: a stated minimum with `max: null`."""
    return (
        state == "stated"
        and value is not None
        and all(a["max"] is None for a in value["alternatives"])
    )


def load_runs(root: Path) -> list[dict[str, Any]]:
    """Every scored run on the sentences, each with the commit that held the reader.

    A test scores all of them again from git. Only the first was held out.
    """
    return read_jsonl(root / RUNS)


def held_out_scores(runs: Iterable[Row]) -> dict[str, Any]:
    first = next(run for run in runs if run["held_out"])
    gate, hits = first["open_ended"], first["other"]
    return {
        "commit": first["commit"],
        "open_ended": {"gate": "PASS" if gate == 40 else "FAIL", "max_null": gate, "n": 40},
        "other": {
            **share(hits, 160),
            "target": TARGET,
            "result": "PASS" if hits >= TARGET else "MISSED",
        },
    }


def score_sentences(rows: Iterable[Row], reader: RulesReader) -> dict[str, Any]:
    rows = list(rows)
    reads = [reader.read(row["text"])["experience_years"] for row in rows]
    return score_reads(rows, [(read.state, read.value) for read in reads])


def score_reads(
    rows: Iterable[Row], reads: Iterable[tuple[str, Mapping[str, Any] | None]]
) -> dict[str, Any]:
    """The gate on open-ended sentences and the target on the other 160, with the baseline."""
    gate, exact, base = 0, dict.fromkeys(FORMS, 0), dict.fromkeys(FORMS, 0)
    missed: list[str] = []
    for row, (state, value) in zip(rows, reads, strict=True):
        expected = meaning(row["expected"]["state"], row["expected"]["value"])
        right = meaning(state, value) == expected
        exact[row["form"]] += right
        base[row["form"]] += first_number(row["text"]) == expected
        if row["form"] == "open_ended":
            gate += open_ended_ok(state, value)
        if not right:
            missed.append(row["sentence_id"])
    hits = sum(n for form, n in exact.items() if form != "open_ended")
    base_hits = sum(n for form, n in base.items() if form != "open_ended")
    return {
        "open_ended": {
            "gate": "PASS" if gate == 40 else "FAIL",
            "max_null": gate,
            "exact": exact["open_ended"],
            "baseline_exact": base["open_ended"],
            "n": 40,
        },
        "other": {
            **share(hits, 160),
            "target": TARGET,
            "result": "PASS" if hits >= TARGET else "MISSED",
            "by_form": {form: exact[form] for form in FORMS if form != "open_ended"},
            "baseline": {
                **share(base_hits, 160),
                "name": "first number in the text",
                "by_form": {form: base[form] for form in FORMS if form != "open_ended"},
            },
        },
        "missed": missed,
    }


def with_history(scores: Mapping[str, Any], runs: Sequence[Row]) -> dict[str, Any]:
    """The scores of the reader as it is, beside those from before anyone had seen a miss."""
    first, gate, other = held_out_scores(runs), scores["open_ended"], scores["other"]
    note = (
        f"Held out, the reader gave {first['open_ended']['max_null']} of 40 open-ended sentences "
        f"no ceiling (gate {first['open_ended']['gate']}) and read {first['other']['hits']} of the "
        f"other 160 exactly ({first['other']['result']} against {TARGET}). Bugs seen in those "
        f"misses were then fixed, and later more that real postings showed. So the present {gate['max_null']} of 40 and {other['hits']} of "
        f"160 ({other['result']} against {TARGET}) are not held out."
    )
    return {**scores, "held_out": first, "note": note, "runs": list(runs)}


def sentence_lines(scores: Mapping[str, Any]) -> list[str]:
    gate, other = scores["open_ended"], scores["other"]
    return [
        *([scores["note"]] if "note" in scores else []),
        f"open-ended sentences with no ceiling: {gate['max_null']} of 40, gate {gate['gate']} "
        f"(exact {gate['exact']}, first number {gate['baseline_exact']})",
        f"other sentences read exactly: {other['hits']} of 160, target {TARGET}, "
        f"{other['result']} (first number {other['baseline']['hits']})",
        f"  by form: {other['by_form']}",
        f"  first number: {other['baseline']['by_form']}",
        f"  missed: {', '.join(scores['missed']) or 'none'}",
    ]


# --------------------------------------------------------------------------------------
# Real postings
# --------------------------------------------------------------------------------------

Reads = Mapping[tuple[str, str], FieldRead]
"""Content hash and field name to one reading."""


def compare(reads: Reads, truth: Reads) -> dict[str, Any]:
    """Per field, how often `reads` says the same as `truth`. A field with no reading is wrong."""
    result = {}
    for name in FIELDS:
        keys = sorted(key for key in truth if key[1] == name)
        right = [key for key in keys if key in reads and same_reading(name, reads[key], truth[key])]
        stated = [key for key in keys if truth[key].state == "stated"]
        row = share(len(right), len(keys))
        row["when_stated"] = share(len(set(right) & set(stated)), len(stated))
        if name == "skills":
            overlaps = [
                skill_overlap(reads[key].value or [], truth[key].value or [])
                for key in stated
                if key in reads
            ]
            row["identical"] = sum(overlap == 1 for overlap in overlaps)
            row["identical_in_order"] = sum(
                key in reads and reads[key].value == truth[key].value for key in stated
            )
            row["mean_overlap"] = sum(overlaps) / len(overlaps) if overlaps else None
        result[name] = row
    return result


def accuracy(reads: Reads, readers: Sequence[ReaderField]) -> dict[str, Any]:
    """`compare` with the reference, split by where the merged value came from.

    The merge takes a structured field of the listing (`ats_field`) before anything in the text.
    The reference readers had only the text, the title and the location line, so on other fields the
    two may differ with neither being wrong.
    """
    truth = {(r.content_hash, r.name): read_of(r) for r in readers if r.reader == "reference"}
    listed = {
        (r.content_hash, r.name) for r in readers if r.reader == "ats" and r.state == "stated"
    }
    result = compare(reads, truth)
    for source, wanted in (("ats_field", True), ("posting", False)):
        part = {key: read for key, read in truth.items() if (key in listed) == wanted}
        for name, row in compare(reads, part).items():
            wrong = [
                truth[key].state
                for key in part
                if key[1] == name
                and not (key in reads and same_reading(name, reads[key], truth[key]))
            ]
            silent = wrong.count("not_stated")
            result[name].setdefault("by_source", {})[source] = {
                **{
                    part_name: row[part_name] for part_name in ("hits", "n", "value", "low", "high")
                },
                "reference_not_stated": silent,
                "reference_says_otherwise": len(wrong) - silent,
            }
    return result


def findings(report: Mapping[str, Any]) -> list[str]:
    """What the accuracy tables say, in plain words: first who wins, and only then why."""
    merged = report["accuracy"]

    def ahead(part: str) -> str:
        return ", ".join(
            f"{name} ({row['hits']} against {merged[name]['hits']} of {row['n']})"
            for name, row in report[part].items()
            if row["hits"] > merged[name]["hits"]
        )

    lines = []
    for who, part in (("rules", "accuracy_rules_only"), ("model reads", "accuracy_model_only")):
        if names := ahead(part):
            lines.append(
                f"The {who} alone agree with the reference more often than the merged fields on: "
                f"{names}."
            )
    lines.append(
        "The merged fields take a value from a structured field of the listing before anything in "
        "the text. The reference readers never saw those fields, only the text with the title and "
        "the location line."
    )
    modes = report.get("listing_field_against_text", {}).get("work_mode")
    if modes and modes["differ"]:
        kinds = "; ".join(f"{n} with {kind}" for kind, n in sorted(modes["kinds"].items()))
        lines.append(
            f"work_mode: in {modes['differ']} jobs the listing field contradicts the text ({kinds}). "
            "The merge keeps the listing field, so such a job can be wrongly rejected for someone "
            "who accepts only what the text says."
        )
    both = report.get("agreement_over_all_fields")
    if both:
        system, two = both["system_and_one_reference_read"], both["two_reference_reads"]
        lines.append(
            f"The system's read agrees with one reference read on {system['hits']} of {system['n']} "
            f"fields, and the two reference reads agree on {two['hits']} of {two['n']}. So this "
            "agreement shows that the readings are repeatable, not that they are right."
        )
    for name, clash in report.get("merge_found_a_conflict", {}).items():
        lines.append(
            f"{name}: for {clash} the rules state a value that the model does not share. The merge "
            f"then calls the field ambiguous and takes neither."
        )
    for name, row in merged.items():
        ats, text = row["by_source"]["ats_field"], row["by_source"]["posting"]
        if ats["hits"] < ats["n"]:
            lines.append(
                f"{name}: {ats['n']} values come from a listing field, and {ats['hits']} agree with "
                f"the reference. For {ats['reference_not_stated']} the reference found nothing in "
                f"the text; for {ats['reference_says_otherwise']} it reads the text otherwise. Of "
                f"the {text['n']} values from the text, {text['hits']} agree."
            )
    return lines


@dataclass(frozen=True)
class Agreement:
    between_reads: dict[str, Any]
    """The two reference reads, before a third settles them."""
    system_with_first: dict[str, Any]
    """The system's read and the first reference read."""
    short: int
    """Postings without two reference reads and a system read."""


def reference_agreement(settings: Settings) -> Agreement:
    """How often recorded reads of one posting agree. Works without posting text."""
    reader = make_reader(settings)
    first: dict[tuple[str, str], FieldRead] = {}
    second: dict[tuple[str, str], FieldRead] = {}
    system: dict[tuple[str, str], FieldRead] = {}
    left_out = FieldRead(state="ambiguous", ats_field="left out")
    short = 0
    for known in load_committed(settings):
        try:
            found = reader.without_text(known)
        except FixtureMissing:
            short += 1
            continue
        for name in {*found.one.rows, *found.other.rows, *found.model.rows}:
            for reads, answer in ((first, found.one), (second, found.other), (system, found.model)):
                row = answer.rows.get(name)
                reads[known.content_hash, name] = read_of(row) if row else left_out
    return Agreement(compare(first, second), compare(system, first), short)


def overall(table: Mapping[str, Any]) -> dict[str, Any]:
    return share(
        sum(row["hits"] for row in table.values()), sum(row["n"] for row in table.values())
    )


def ats_against_text(readers: Iterable[ReaderField]) -> dict[str, Any]:
    """Where a listing field and the model's reading of the text both state a value, and differ."""
    found: dict[tuple[str, str], dict[str, ReaderField]] = {}
    for row in readers:
        if row.reader in ("ats", "model") and row.state == "stated":
            found.setdefault((row.content_hash, row.name), {})[row.reader] = row
    result: dict[str, Any] = {}
    for name in ("work_mode", "employment_type"):
        both = [pair for key, pair in found.items() if key[1] == name and len(pair) == 2]
        kinds: dict[str, int] = {}
        for pair in both:
            if pair["ats"].value != pair["model"].value:
                kind = f"listing field {pair['ats'].value}, text {pair['model'].value}"
                kinds[kind] = kinds.get(kind, 0) + 1
        result[name] = {"both_state_it": len(both), "differ": sum(kinds.values()), "kinds": kinds}
    return result


def merged_reads(rows: Iterable[MergedField]) -> dict[tuple[str, str], FieldRead]:
    return {
        (row.content_hash, row.name): FieldRead(row.row()["value"], row.state, None, row.ats_field)
        for row in rows
    }


def build_report(settings: Settings) -> dict[str, Any]:
    merged = [MergedField.model_validate(r) for r in read_jsonl(settings.frozen / FIELDS_FILE)]
    readers = [ReaderField.model_validate(r) for r in read_jsonl(settings.frozen / READER_FILE)]
    if not merged or not readers:
        raise ValueError("no merged fields yet; run `mr fields build` first")

    def by(name: str) -> dict[tuple[str, str], FieldRead]:
        return {(r.content_hash, r.name): read_of(r) for r in readers if r.reader == name}

    rules = by("rules")
    agreement = reference_agreement(settings)
    checks = load(settings)
    unavailable = load_unavailable(settings)
    states = {name: dict.fromkeys(("stated", "not_stated", "ambiguous"), 0) for name in FIELDS}
    for row in merged:
        states[row.name][row.state] += 1
    sentences = score_sentences(load_sentences(settings.root), RulesReader.load(settings.data))
    report = {
        "postings": len({row.content_hash for row in merged}),
        "postings_with_a_reference": len(
            {r.content_hash for r in readers if r.reader == "reference"}
        ),
        "postings_without_all_reads": agreement.short,
        "note": (
            "The reference was read by a model too, from the text alone. Accuracy is agreement "
            "with it, not proof of being right: the system's read agrees with a reference read "
            "about as often as two reference reads agree with each other, and they can share a "
            "mistake. Two lists of skills agree if they share at least half of all names in them; "
            "`identical` counts the lists that hold the same names. The rules were corrected once after "
            "a review that had compared them with the reference, so the scores of the rules and of "
            "the merged fields are not held out."
        ),
        "merged_states": states,
        "merge_found_a_conflict": {
            name: sum(
                row.name == name
                and row.state == "ambiguous"
                and rules[row.content_hash, name].state == "stated"
                for row in merged
            )
            for name in ("experience_years", "pay")
        },
        "accuracy": accuracy(merged_reads(merged), readers),
        "accuracy_rules_only": accuracy(rules, readers),
        "accuracy_model_only": accuracy(by("model"), readers),
        "reference_reads_agree": agreement.between_reads,
        "system_read_agrees_with_one_reference_read": agreement.system_with_first,
        "agreement_over_all_fields": {
            "two_reference_reads": overall(agreement.between_reads),
            "system_and_one_reference_read": overall(agreement.system_with_first),
        },
        "listing_field_against_text": ats_against_text(readers),
        "checked_by_a_person": {
            "line": progress(len(checks), unavailable),
            "checked": len(checks),
            "planned": DRAWN,
            "unavailable": unavailable,
            "agrees": sum(check.agrees for check in checks),
            "note": "Drawn by field, mostly stated values, so this is no rate over all fields. "
            "The import cannot prove that a person filled in the sheet.",
        },
        "sentences": with_history(sentences, load_runs(settings.root)),
    }
    return {**report, "findings": findings(report)}


def report_text(report: Mapping[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: Sequence[str]) -> int:
    settings = load_settings()
    if list(argv) == ["sentences"]:
        rules = RulesReader.load(settings.data)
        scores = score_sentences(load_sentences(settings.root), rules)
        print("\n".join(sentence_lines(with_history(scores, load_runs(settings.root)))))
        return 0
    if argv:
        print(__doc__)
        return 2
    report = build_report(settings)
    write_file(settings.reports / OUT, report_text(report))
    print("\n".join(report["findings"]))
    print(f"{'field':18}{'merged':>9}{'ats field':>13}{'text':>13}{'rules':>9}{'reads agree':>13}")
    parts = ("accuracy", "accuracy_rules_only", "reference_reads_agree")
    for name in FIELDS:
        shown = [report[part][name]["value"] for part in parts]
        merged, rules, agree = ["-" if value is None else f"{value:.3f}" for value in shown]
        sources = report["accuracy"][name]["by_source"]
        ats, text = (f"{sources[k]['hits']}/{sources[k]['n']}" for k in ("ats_field", "posting"))
        print(f"{name:18}{merged:>9}{ats:>13}{text:>13}{rules:>9}{agree:>13}")
    print("\n".join(sentence_lines(report["sentences"])))
    print(report["checked_by_a_person"]["line"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
