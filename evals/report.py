"""Writes `reports/report.json` and `reports/report.md`: the one source of published numbers.

    make report      # python -m evals.report: rebuild both from committed files

Before the first scored run (`evals.run`) every row about mornings says "not yet run", and no
evaluation person is loaded. After it, the same run is repeated to rebuild the same bytes, which
is no new look at those people. If anything that decides the numbers has changed since, the
rebuild stops: a new result needs `python -m evals.run`, which records the look.

The Markdown is made from the JSON alone. Neither file holds a time, and rows have a fixed order.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from evals import components, inputs, judge_quality, pipeline, results, run
from evals.judge_labels import SyntheticRefused
from evals.panel_use import PANEL_USE
from evals.run import NOT_YET, Contents
from evals.scored import NEW, Draws
from morning_read.config import Settings, load_settings
from morning_read.corpus import read_lock
from morning_read.model_client import read_jsonl, write_file

JSON, MARKDOWN = "report.json", "report.md"
DECIMALS: Final = 6
"""Published numbers are rounded, so that the last bits of a matrix library change no byte."""
Row = Mapping[str, Any]

HIGHER_IS_BETTER: Final = ("good_sends_kept", "field_accuracy.", "experience_reading")
LOWER_IS_BETTER: Final = (
    "bad_morning_rate", "bad_share_sent", "false_silence", "violations_sent", "rule_breaks",
    "false_block", "false_ship", "threshold_above_limit",
)  # fmt: skip
SECTIONS: Final[Sequence[tuple[str, tuple[str, ...]]]] = (
    ("The check itself", ("selftest.", "averages_only.", "false_", "worse_of_two.", "power",
                          "simulation.", "same_policy_twice", "rule_breaks",
                          "search_only.rule_breaks", "evaluation_runs")),
    ("How far the judge can be trusted", ("judge.", "labels.", "wrongly_removed", "human_labels")),
    ("Reading postings, people and messages", (
        "open_ended", "experience_reading", "first_number.", "field_accuracy", "rules_only.",
        "reader_agreement", "reference_fields", "recorded_", "rules_")),
    ("Added cues", ("cues.",)),
    ("Stated risk at other levels, and on days and employers not seen",
     ("risk_curve.", "stress.")),
    ("Groups", ("by_role_family.", "by_experience.")),
    ("Morning quality", ("",)),
)  # fmt: skip


# --------------------------------------------------------------------------------------
# Writing
# --------------------------------------------------------------------------------------


def as_data(made: Contents) -> dict[str, Any]:
    """The JSON document of docs/SCHEMAS.md section 7. Two parts are carried along for the
    pages: `selftest`, as in its own file, and `opening_example`. A rehearsal is marked as one."""
    data: dict[str, Any] = {
        "metrics": [found.row() for found in made.metrics],
        "comparisons": [found.row() for found in made.comparisons],
    }
    if made.selftest is not None:
        data["selftest"] = made.selftest.row()
    if made.opening_example is not None:
        data["opening_example"] = made.opening_example.model_dump(mode="json")
    if made.synthetic:
        data["synthetic"] = True
    data = dict(_rounded(data))
    if made.input_hashes is not None:  # exact, because a later report may have to use them again
        data["scored"] = {
            "input_hashes": dict(made.input_hashes),
            "thresholds": {source: dict(one) for source, one in made.thresholds.items()},
        }
    return data


def _rounded(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, DECIMALS) + 0.0  # no minus zero
    if isinstance(value, dict):
        return {key: _rounded(part) for key, part in value.items()}
    return [_rounded(part) for part in value] if isinstance(value, list) else value


def write(settings: Settings, made: Contents, folder: Path | None = None) -> None:
    """Both files, into `reports/` or another folder, and `docs/RESULTS.md` made from them. Anything made up stays out of the
    repository, whichever folder is named."""
    folder = folder or settings.reports
    roots = (settings.root.resolve(), settings.reports.resolve())
    if made.synthetic and any(folder.resolve().is_relative_to(root) for root in roots):
        raise SyntheticRefused("a rehearsal on made-up labels or people is not a report")
    data = as_data(made)
    text = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
    write_file(folder / JSON, text + "\n")
    write_file(folder / MARKDOWN, markdown(data))
    page = results.render(data, components.load(settings, "sim.json"))
    if page is not None:  # before the first scored run there is nothing to call a result
        home = settings.root / "docs" if folder == settings.reports else folder
        write_file(home / results.RESULTS, page)


# --------------------------------------------------------------------------------------
# The Markdown
# --------------------------------------------------------------------------------------


def markdown(data: Mapping[str, Any]) -> str:
    """The report for reading, from the JSON document alone."""
    rows: list[Row] = data["metrics"]
    lines = ["# Report", ""]
    if data.get("synthetic"):
        lines += ["**A rehearsal on made-up people and labels. No number here is a result.**", ""]
    lines += [
        "Made by `make report` from `report.json`. Synthetic people, real public postings, "
        "mornings rebuilt from one capture. Intervals are 95% and describe this synthetic panel, "
        "not real users. `ok` means measured. A target that was not reached is MISSED.",
        "",
    ]
    lines += results.recordings(rows)
    for source in ("full", "code"):
        stated = _find(rows, "bad_morning_rate", source)
        if stated is not None and stated["reason"]:
            lines += [f"**Mornings with a bad job, {_labelled(source)}:** {stated['reason']}", ""]
    removed = _find(rows, run.REMOVED, "none")
    if removed is not None:
        lines += [
            f"**Postings removed after scoring:** {_value(removed)}, {removed['reason']}.",
            "",
        ]
    lines += [f"**What the stated risk promises:** {judge_quality.PROMISE}", ""]
    lines += [judge_quality.ONE_DRAW, "", *_above_the_promise(rows), ""]
    for comparison in data["comparisons"]:
        lines += _comparison(comparison, rows)
    if not data["comparisons"]:
        lines += [f"**{NEW} against base:** {NOT_YET}.", ""]
    missed = [row for row in rows if row["status"] == "missed"]
    lines += ["## Missed targets", ""]
    lines += [f"- `{row['id']}` ({row['label_source']}): {_value(row)}. {row['reason']}" for row in missed]  # fmt: skip
    lines += [] if missed else ["None among the rows that were run."]
    lines += ["", "## Where a simple baseline did better", ""]
    beaten = [found for row in rows if (found := _beaten(rows, row))]
    lines += beaten or ["Nowhere among the rows that were run."]
    changed = [row for row in rows if row["id"].endswith(f":{NEW}")]
    lines += ["", "## The rule change", "", *_table(changed)]
    left = [row for row in rows if row not in changed]
    for title, prefixes in SECTIONS:
        chosen = [row for row in left if row["id"].startswith(prefixes)]
        left = [row for row in left if row not in chosen]
        lines += ["", f"## {title}", "", *_table(chosen)]
    return results.document(lines)


def _above_the_promise(rows: Sequence[Row]) -> list[str]:
    """The share of drawn thresholds above the stated risk, for each kind of variances."""
    made = []
    for words, name in results.ABOVE:
        row = _find(rows, name, "simulation")
        shown = NOT_YET if row is None else _value(row) if row["low"] is not None else row["reason"]
        made.append(
            f"- Share of simulated thresholds whose true rate is above it, {words}: {shown}."
        )
    return made


def _labelled(source: str) -> str:
    return {
        "code": "scored by code, not by a person or a model judge",
        "full": "judged by a model",
    }[source]


def _find(rows: Sequence[Row], name: str, source: str) -> Row | None:
    return next((r for r in rows if r["id"] == name and r["label_source"] == source), None)


def _number(value: float | None) -> str:
    return "" if value is None else f"{value:.4g}"


def _value(row: Row) -> str:
    interval = f" [{_number(row['low'])} to {_number(row['high'])}]"
    return _number(row["value"]) + ("" if row["low"] is None else interval)


def _table(rows: Sequence[Row]) -> list[str]:
    """Results in a table. Rows with none are listed by reason below it."""
    shown = [row for row in rows if row["value"] is not None]
    lines, below = [], []
    if shown:
        lines += [
            "| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
    for row in shown:
        interval = "" if row["low"] is None else f"{_number(row['low'])} to {_number(row['high'])}"
        note = ("MISSED. " if row["status"] == "missed" else "") + (row["reason"] or "")
        n = "" if row["n"] is None else str(row["n"])
        start = (
            f"| `{row['id']}` | {row['label_source']} | {_number(row['value'])} | {interval} | {n} "
            f"| {row['unit']} | {row['interval_method'] or 'none'} | {row['baseline_id'] or 'none'} "
        )
        whole = f"{start}| {note.replace('|', '/')} |"
        if len(whole) > results.LONGEST_LINE:  # a row of a table cannot run over two lines
            whole = f"{start}| see below |"
            below.append(f"- `{row['id']}` ({row['label_source']}): {note.replace('|', '/')}")
        lines.append(whole)
    lines += ["", *below] if below else []
    without: dict[tuple[str, str, str], list[str]] = {}
    for row in rows:
        if row["value"] is None:
            key = (row["status"], row["label_source"], row["reason"])
            without.setdefault(key, []).append(f"`{row['id']}`")
    for (status, source, reason), names in without.items():
        word = "Not run" if status == "not_run" else "Withheld"
        lines += ["", f"{word} ({source} labels): {', '.join(names)}. Reason: {reason}."]
    return lines


def _beaten(rows: Sequence[Row], row: Row) -> str | None:
    """A line that names the baseline first, if it did better than the row."""
    if row["baseline_id"] is None or row["value"] is None:
        return None
    other = _find(rows, row["baseline_id"], row["label_source"])
    if other is None or other["value"] is None:
        return None
    higher = row["id"].startswith(HIGHER_IS_BETTER) and other["value"] > row["value"]
    lower = row["id"].startswith(LOWER_IS_BETTER) and other["value"] < row["value"]
    if not (higher or lower):
        return None
    return (
        f"- `{other['id']}` did better than `{row['id']}` ({row['label_source']} labels): "
        f"{_value(other)} against {_value(row)}."
    )


def _comparison(found: Row, rows: Sequence[Row]) -> list[str]:
    fixed, again, share = found["fixed"], found["recalibrated"], found["margin_share_of_base"]

    def percent(value: float | None) -> str:
        return "no share, since base sends none" if value is None else f"{100 * value:.0f}%"

    reason = f" ({found['result_reason']})" if found["result_reason"] else ""
    lines = [
        f"## {found['new']} against {found['old']}, {_labelled(found['label_source'])}",
        "",
        f"**{found['result']}**{reason}. Rule fired: {found['rule_fired'] or 'none'}. "
        f"Changed jobs with a label: {100 * found['label_coverage']:.1f}%.",
        "",
        f"The allowed margins are {percent(share['bad'])} of the bad jobs and "
        f"{percent(share['good'])} of the good jobs that {found['old']} sends in a person-week.",
        "",
        *results.employers(found, rows),
        *_table([fixed[name] for name in sorted(fixed)]),
        "",
        "With a threshold of its own for each policy (no verdict):",
        "",
        *_table([again[name] for name in sorted(again)]),
        "",
    ]
    for version in found["versions"]:
        if version["cannot_tell"] is not None:
            missing = version["unlabelled"] or "none"
            lines.append(
                f"- `cannot_tell` as {version['cannot_tell']}, missing labels as {missing}: "
                f"{version['result']}"
            )
    people = sorted(found["people"], key=lambda p: (-p["d_bad"], p["d_good"], p["person_id"]))
    lines += ["", f"### Estimated gains and losses ({found['label_source']} labels)", ""]
    if people:
        lines += ["| Person | Bad jobs | Good jobs | Jobs that changed | Labels |", "|---|---|---|---|---|"]  # fmt: skip
    lines += [
        f"| {p['person_id']} | {p['d_bad']:+d} | {p['d_good']:+d} | {len(p['changed'])} "
        f"| {found['label_source']} |"
        for p in people
    ]
    return [*lines, *([] if people else ["Nobody's jobs changed."]), ""]


def targets(made: Contents) -> str:
    """One line for each row that has a target."""
    judged = {"bad_morning_rate", "experience_reading", "judge.specificity", "judge.sensitivity",
              f"label_coverage:{NEW}", "selftest.harmful_caught", "selftest.statistics_alone",
              "selftest.harmless_blocked"}  # fmt: skip
    lines = []
    for found in made.metrics:
        if found.status == "missed" or (found.id in judged and found.status == "ok"):
            word = "MISSED" if found.status == "missed" else "PASS"
            lines.append(f"{word:7}{found.id} ({found.label_source}): {found.value:.4g}")
        elif found.id in judged:
            lines.append(f"NOT RUN {found.id} ({found.label_source}): {found.reason}")
    return "\n".join(lines)


# --------------------------------------------------------------------------------------
# Rebuilding
# --------------------------------------------------------------------------------------


class Changed(RuntimeError):
    """The committed inputs are not those of the last scored run."""


def pending(settings: Settings) -> Contents:
    """The report before the first scored run: every row, and no result about mornings.

    The names of the rows come from a run on a small invented world, whose values are dropped.
    """
    small = pipeline.invented_world(settings, dev=8, calibrate=8, evaluate=8, openings=60)
    draws = Draws(fixed=20, recalibrated=20)
    kind = read_lock(settings).corpus_kind
    made = run.build(small, "evaluate", corpus_kind=kind, draws=draws)
    rows = [
        found.model_copy(
            update={
                "value": None, "low": None, "high": None, "n": None, "interval_method": None,
                "status": "not_run",
                "reason": found.reason if found.status == "not_run" and found.n != 0 else NOT_YET,
            }
        )
        for found in made.metrics
        if found.id != "human_labels"
    ]  # fmt: skip
    counted = [found for found in made.metrics if found.id == "human_labels"]
    return run.contents(
        [*rows, *counted, *components.rows(settings)],
        synthetic=False,
        selftest=components.selftest(settings),
    )


def last_scored(settings: Settings) -> str | None:
    """The commit of the last scored run of the primary comparison, from the record of use."""
    path = settings.root / PANEL_USE
    uses = read_jsonl(path) if path.is_file() else []
    return next((use["commit"] for use in reversed(uses) if use["policy"] == NEW), None)


def check_unchanged(root: Path, commit: str) -> None:
    """Raise unless everything that decides the numbers is as it was at `commit`."""

    def git(*args: str) -> str:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
        if done.returncode:
            raise Changed(f"git cannot compare with commit {commit}: {done.stderr.strip()}")
        return done.stdout.strip()

    changed = git("diff", "--name-only", commit, "--", *run.SCORED)
    new = git("ls-files", "--others", "--exclude-standard", "--", *run.SCORED)
    if changed or new:
        raise Changed(
            f"changed since the scored run at {commit}:\n{changed}\n{new}\n"
            "A new result about the evaluation people needs python -m evals.run"
        )
    try:
        inputs.check_sample(root)
    except inputs.Refused as error:
        raise Changed(str(error)) from error


def rebuild(settings: Settings) -> Contents:
    try:
        inputs.check(settings.root)
        commit = last_scored(settings)
        if commit is None:
            return run.with_uses(settings, pending(settings))
        check_unchanged(settings.root, commit)
        return run.with_uses(settings, run.evaluation(settings))
    except inputs.Refused as error:
        raise Changed(str(error)) from error


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rebuild the report from committed files.")
    parser.add_argument("--out", type=Path, help="another folder than reports/")
    asked = parser.parse_args(argv)
    settings = load_settings()
    try:
        made = rebuild(settings)
    except (Changed, run.NotReady) as error:
        print(f"not rebuilt: {error}")
        return 1
    write(settings, made, asked.out)
    print(targets(made))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
