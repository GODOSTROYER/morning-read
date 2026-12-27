"""docs/RESULTS.md, made by code from the report. No figure in it comes from anywhere else.

`make report` calls this with the document it has just written and with `reports/sim.json`, whose
stated limits are quoted in the words that the simulation wrote. Before the first scored run there
is no such page, because it would look like results.
"""

from __future__ import annotations

import textwrap
from collections.abc import Mapping, Sequence
from typing import Any, Final

from evals import judge_quality
from evals.components import ABOVE as ABOVE_ASSUMED
from evals.components import ABOVE_MEASURED
from evals.effects import EMPLOYERS
from evals.scored import NEW

RESULTS: Final = "RESULTS.md"
LONGEST_LINE: Final = 400
"""As `MAX_STRING` in scripts/check_license.py; a test compares them."""
Row = Mapping[str, Any]
Line = tuple[str, str, str]
"""What it is in plain words, the id of its row, and the label source."""

SELF_TEST: Final[Sequence[Line]] = (
    ("Harmful changes blocked", "selftest.harmful_caught", "code"),
    ("Harmful changes let through", "selftest.harmful_shipped", "code"),
    ("Later harmful changes that break no rule, blocked by statistics alone",
     "selftest.statistics_alone", "code"),
    ("Harmless changes blocked", "selftest.harmless_blocked", "code"),
)  # fmt: skip
SIMULATED: Final[Sequence[Line]] = (
    ("Harmless change blocked", "false_block", "simulation"),
    ("Change let through with bad jobs exactly at the margin", "false_ship_bad", "simulation"),
    ("Change let through with lost good jobs exactly at the margin", "false_ship_good",
     "simulation"),
    ("Change let through with empty mornings exactly at the limit, which has no target",
     "false_ship_empty", "simulation"),
)  # fmt: skip
MORNINGS: Final = (
    ("Mornings with a bad job", "bad_morning_rate"),
    ("Bad jobs among those sent", "bad_share_sent"),
    ("Places filled", "coverage"),
    ("Mornings with no job", "empty_mornings"),
)
EFFECTS: Final = (
    ("Bad jobs sent, per person and week", f"d_bad:{NEW}"),
    ("Good jobs sent, per person and week", f"d_good:{NEW}"),
)
ABOVE: Final = (
    ("with assumed variances", ABOVE_ASSUMED),
    ("with measured variances", ABOVE_MEASURED),
)
"""The two shares that stand beside the promise wherever it is printed (owner decision 4)."""
CAPS: Final = {"none": "no limit", "12": "limit 12", "6": "limit 6", "3": "limit 3"}
BY: Final = {
    "full": "judged by a model",
    "code": "scored by code, not by a person or a model judge",
    "human": "graded by people",
    "combined": "people and the model judge together",
}


def was_scored(report: Row) -> bool:
    """Whether the report holds a scored run at all."""
    return any(r["id"] == "bad_morning_rate" and r["value"] is not None for r in report["metrics"])


def render(report: Row, simulation: Row | None) -> str | None:
    """The page, or None before the first scored run."""
    if not was_scored(report):
        return None
    rows: Sequence[Row] = report["metrics"]
    lines = ["# Results", ""]
    if report.get("synthetic"):
        lines += ["**A rehearsal on made-up people and labels. No number here is a result.**", ""]
    lines += [
        "Written by `make report` from the files in `reports/`. No figure is typed by hand. The "
        "people are synthetic, the postings are real and public, and the mornings are rebuilt from "
        "one capture. Ranges are 95% intervals. All rows are in `reports/report.md`.",
        "",
        "## 1. Does the check catch planted changes?",
        "",
        *_lines(rows, SELF_TEST),
        "",
        "## 2. How often is its verdict wrong by chance?",
        "",
        *_lines(rows, SIMULATED),
        "",
        *_not_confirmed(rows),
        *_assumed(simulation),
        "## 3. How many mornings contain a bad job?",
        "",
        *recordings(rows),
        "Stated beforehand: no more than 1 morning in 10 should contain a bad job. "
        f"{judge_quality.PROMISE} {judge_quality.ONE_DRAW}",
        "",
        *_lines(rows, [(f"Drawn thresholds whose true rate is above the stated one, {words}",
                        name, "simulation") for words, name in ABOVE]),
        "",
    ]  # fmt: skip
    human = _find(rows, "bad_morning_rate", "human")
    judge_note = None
    for source in ("full", "code"):
        lines += [f"**{_capital(BY[source])}.** {_said(rows, source)}", ""]
        morning = [(words, name, source) for words, name in MORNINGS]
        correction = "bad_morning_rate.if_judge_errs"
        estimates = _lines(rows, morning)
        corrected = _find(rows, correction, source)
        if source == "full" and corrected is not None:
            label = "Range allowing for judge errors"
            # With human estimates alongside it, keep model-only diagnostics in one note.
            if human and human["value"] is not None and corrected["value"] is not None:
                judge_note = corrected["reason"]
                note = "[How the judge interval was calculated](#judge-interval)"
                estimates.insert(1, f"- {label}: {shown(corrected)}. {note}")
            else:
                estimates[1:1] = _lines(rows, [(label, correction, source)])
        lines += [*estimates, ""]
    lines += [*_people(rows, MORNINGS[:1]), "", f"## 4. What does `{NEW}` change?", ""]
    for source in ("full", "code"):
        verdict = next(
            (
                c
                for c in report["comparisons"]
                if (c["label_source"], c["role"]) == (source, "primary")
            ),
            None,
        )
        lines += [f"**{_capital(BY[source])}:** {_verdict(verdict)}", ""]
        lines += employers(verdict, rows) if verdict else []
        for words, name in EFFECTS:
            lines += [*_lines(rows, [(words, name, source)]), *_left_out(rows, name, source)]
        lines.append("")
    lines += [*_people(rows, EFFECTS), "", *_secondary(report), "## Missed targets", ""]
    missed = [row for row in rows if row["status"] == "missed"]
    lines += [f"- `{r['id']}` ({r['label_source']}): {shown(r)}. {r['reason']}" for r in missed]
    lines += [] if missed else ["None among the rows that were run."]
    if judge_note:
        lines += ["", '<a id="judge-interval"></a>', "", "### Judge interval", "", judge_note]
    return document([*lines, "", "## Not run or withheld", "", *_absent(rows)])


def recordings(rows: Sequence[Row]) -> list[str]:
    """Counts and limits of the recording run, where the report supplies them."""
    repeat = _find(rows, "judge.recordings.cross_recorder", "none")
    if repeat is None:
        return []
    counts = [
        f"- {r['unit']}: {r['value']:.0f} of {r['n']}"
        for r in rows
        if r["id"].startswith("judge.recordings.")
    ]
    return ["**Who judged the jobs**", "", repeat["reason"], "", *counts, ""]


def document(lines: Sequence[str]) -> str:
    """The text of a page. A long paragraph or list item goes on in the next line, which reads the
    same: the licence scan takes a longer line for the text of a posting."""
    made: list[str] = []
    for line in lines:
        if len(line) <= LONGEST_LINE or line.startswith("|"):
            made.append(line)
            continue
        lead = len(line) - len(line.lstrip())
        inside = " " * (lead + 2 if line.lstrip().startswith("- ") else lead)
        made += textwrap.wrap(line, LONGEST_LINE, subsequent_indent=inside,
                              break_long_words=False, break_on_hyphens=False)  # fmt: skip
    return "\n".join(made) + "\n"


def _capital(text: str) -> str:
    return text[0].upper() + text[1:]


def _find(rows: Sequence[Row], name: str, source: str) -> Row | None:
    return next((r for r in rows if (r["id"], r["label_source"]) == (name, source)), None)


def shown(row: Row) -> str:
    """A result with its range, or why there is none."""
    if row["value"] is None:
        return f"{'withheld' if row['status'] == 'withheld' else 'not run'} ({row['reason']})"
    if row["unit"] == "planted changes":
        return f"{row['value']:.0f} of {row['n']}"

    def number(value: float) -> str:
        return f"{100 * value:.1f}%" if row["unit"].startswith("share") else f"{value:.4g}"

    between = "" if row["low"] is None else f" [{number(row['low'])} to {number(row['high'])}]"
    text = number(row["value"]) + between
    if not row["unit"].startswith("share") or row["n"] is None:
        return text
    # For a person's mean over the mornings, the independent units are people.
    units = row["unit"].removeprefix("share of ")
    if row["id"].startswith("bad_morning_rate") or "people_losing_a_limit" in row["id"]:
        units = "people"
    sample = f"{row['n']} {units}" if units != "share" else f"n = {row['n']}"
    source = {"full": "model", "none": "counted"}.get(row["label_source"], row["label_source"])
    kind = row.get("interval_method")
    method = {
        "wilson": "Wilson",
        "bootstrap_person": "bootstrap by person",
        "judge_error_corrected": "judge-error correction",
        "zero_upper_bound_people": "one-sided upper bound",
    }.get(kind, (kind or "no interval").replace("_", " "))
    return f"{text} ({sample}, {source}, {method})"


def _lines(rows: Sequence[Row], wanted: Sequence[Line]) -> list[str]:
    made = []
    for words, name, source in wanted:
        row = _find(rows, name, source)
        if row is None:
            made.append(f"- {words}: not run (the report has no such row)")
            continue
        missed = "MISSED. " if row["status"] == "missed" else ""
        # The sentence of number 3 stands above the list. People's grades have their counts here.
        said = name == "bad_morning_rate" and source in ("full", "code")
        plain = row["value"] is not None and row["reason"] and not said
        made.append(f"- {words}: {missed}{shown(row)}{'. ' + row['reason'] if plain else ''}")
    return made


def _said(rows: Sequence[Row], source: str) -> str:
    """The sentence of EVAL_PLAN section 4, which the report chose."""
    row = _find(rows, "bad_morning_rate", source)
    if row is None or row["value"] is None:
        return "No result."
    return str(row["reason"])


def _people(rows: Sequence[Row], wanted: Sequence[tuple[str, str]]) -> list[str]:
    """What people's grades say, with the numbers drawn, returned and lost in the reason."""
    return _lines(
        rows,
        [
            (f"{words}, {BY[source]}", name, source)
            for words, name in wanted
            for source in ("human", "combined")
        ],
    )


def _verdict(found: Row | None) -> str:
    if found is None:
        return "no verdict."
    reason = f" ({found['result_reason']})" if found["result_reason"] else ""
    fired = f" Rule fired: {found['rule_fired']}." if found["rule_fired"] else ""
    return f"**{found['result']}**{reason}.{fired}"


def employers(comparison: Row, rows: Sequence[Row]) -> list[str]:
    """How many employers are behind a comparison, for the place beside its result."""
    row = _find(rows, f"{EMPLOYERS}:{comparison['new']}", comparison["label_source"])
    if row is None or row["value"] is None:
        return []
    why = _capital(row["reason"])
    return [f"Employers behind the changed jobs: {row['value']:.0f}. {why}.", ""]


def _left_out(rows: Sequence[Row], name: str, source: str) -> list[str]:
    """How far one morning or one employer alone moves an effect (EVAL_PLAN section 5.2)."""
    effect, _, policy = name.partition(":")
    made = []
    for one in ("morning", "company"):
        row = _find(rows, f"{effect}.without_one_{one}:{policy}", source)
        if row is not None and row["low"] is not None:
            made.append(f"  - with any one {one} left out: {row['low']:.4g} to {row['high']:.4g}")
    return made


def _not_confirmed(rows: Sequence[Row]) -> list[str]:
    """Number 2 again with measured variances, and every case that could not be built."""
    gates = [("Harmless change blocked", "power.gates.false_block", "simulation"),
             ("Change let through with harm exactly at a margin", "power.gates.false_ship",
              "simulation")]  # fmt: skip
    beside = ("false_block", "false_ship", "simulation.", "power.")
    done = {name for _, name, _ in (*SIMULATED, *gates)}
    gone = [row for row in rows if row["label_source"] == "simulation" and row["value"] is None
            and row["id"].startswith(beside) and row["id"] not in done]  # fmt: skip
    return [
        "These rates rest on assumed variances. The same limits with the variances measured on "
        "this project's people:",
        "",
        *_lines(rows, gates),
        *(f"- `{row['id']}`: {shown(row)}" for row in gone),
        "",
    ]


def _secondary(report: Row) -> list[str]:
    """The secondary policies, each with its own label and never a verdict word."""
    lines = [
        "## 5. What do the secondary policies change?",
        "",
        "Each is compared with `base` alone. Their labels are corrected for three policies, and "
        "none of them is a verdict.",
        "",
    ]
    found = [c for c in report["comparisons"] if c["role"] == "secondary"]
    for one in found:
        name, source = one["new"], one["label_source"]
        lines += [f"**`{name}`, {BY[source]}:** {_verdict(one)}", ""]
        wanted = [(words, f"{row.partition(':')[0]}:{name}", source) for words, row in EFFECTS]
        wanted += [(words, f"{row}:{name}", source) for words, row in MORNINGS]
        lines += [*_lines(report["metrics"], wanted), ""]
    lines += [] if found else ["No result.", ""]
    caps = [(f"Good jobs lost, {words}", f"exposure.good_sends_lost.cap_{cap}", "code")
            for cap, words in CAPS.items()]  # fmt: skip
    return [*lines, "What a limit on people per job costs, scored by code:", "",
            *_lines(report["metrics"], caps), ""]  # fmt: skip


def _assumed(simulation: Row | None) -> list[str]:
    said = [] if simulation is None else simulation["assumptions"].get("stated_limits", [])
    if not said:
        return []
    return [
        "What the simulation with assumed variances says about its own limits:",
        "",
        *(f"- {s}" for s in said),
        "",
    ]


def _absent(rows: Sequence[Row]) -> list[str]:
    groups: dict[tuple[str, str], list[str]] = {}
    for row in rows:
        if row["value"] is None:
            word = "Withheld" if row["status"] == "withheld" else "Not run"
            name = f"`{row['id']}` ({row['label_source']})"
            groups.setdefault((word, row["reason"]), []).append(name)
    made = [f"- {word}: {why}. {', '.join(names)}" for (word, why), names in groups.items()]
    return made or ["Everything was run."]
