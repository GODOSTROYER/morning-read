"""Render development results only from the report files. Never choose a method here."""

from __future__ import annotations

import json
import math
from typing import Any

from evals.dev_record import STUDY
from morning_read.config import load_settings
from morning_read.model_client import write_file

Row = dict[str, Any]


def interpret(change: Row) -> str:
    if change["difference"] == 0:
        return "Tie on the observed mornings"
    if change["lower"] > 0:
        return "More useful first choices on this development sample"
    if change["upper"] < 0:
        return "Fewer useful first choices on this development sample"
    return "Inconclusive"


def check(report: Row, extra: Row) -> None:
    if report["locked"] != extra["locked"]:
        raise ValueError("reports concern different predictions")
    n = report["mornings"]
    t = report["first_transitions"]
    if sum(t[k] for k in ("gained", "lost", "both_good", "both_not_good")) != n:
        raise ValueError("unpaired mornings")
    for name, direction in (("baseline", "lost"), ("challenger", "gained")):
        rows = extra["existing_slates"][name]
        if not (
            rows["mornings"]
            == n
            == sum(rows[k] for k in ("good_first", "good_later_only", "no_good_choice", "empty"))
            and rows["good_first"]
            == report["full"]["first"][name]["good"]
            == t["both_good"] + t[direction]
        ):
            raise ValueError("inconsistent counts")


def agreement_row(name: str, row: Row) -> str:
    a = row["both_good"] + row["both_bad"]
    n = row["compared"]
    rate = f"{a}/{n} ({a / n:.1%})" if n else "unavailable"
    return f"| {name} | {rate} | {row['code_good_only']} | {row['judge_good_only']} |"


def shift(row: Row) -> str:
    return (
        f"{row['difference'] * 100:+.1f} pp [{row['lower'] * 100:+.1f}, {row['upper'] * 100:+.1f}]"
    )


def uncertainty_note(first: Row) -> str:
    old, new = first["baseline"], first["challenger"]
    n = first["slots"]
    a = old["good"] + old["uncertain"]
    b = new["good"] + new["uncertain"]
    delta = f"{(b - a) * 100 / n:+.1f} pp".replace("-", "\N{MINUS SIGN}")
    return (
        f"**Missing evidence matters.** The original had {old['uncertain']} uncertain or missing first grades "
        f"and the challenger had {new['uncertain']}. The signed rule counts them as bad. "
        f"In a sensitivity scenario where they all turned out useful, first choices would be "
        f"{a}/{n} versus {b}/{n} ({delta}). Sealed contradictions still count as bad."
    )


def sign_check(gained: int, lost: int) -> float:
    """Exact two-sided sign test, omitting tied person-weeks. A diagnostic only."""
    total = gained + lost
    tail = sum(math.comb(total, k) for k in range(min(gained, lost) + 1))
    return min(1.0, 2 * tail / 2**total)


def replication(data: Row) -> str:
    first = data["first"]
    a, b = first["baseline"], first["challenger"]
    n = first["slots"]
    move = first["good_share_change"]
    bounds = data["sensitivity"]
    t = data["transitions"]
    x = data["coverage"]
    nonties = move["better"] + move["worse"]
    prob = sign_check(move["better"], move["worse"])
    switches = "switch" if bounds["unsupported"] == 1 else "switches"

    low, high = (f"{bounds[k]:+d}".replace("-", "\N{MINUS SIGN}") for k in ("lower", "upper"))
    return (
        f"## Did reordering help on different jobs?\n\n"
        f"**{interpret(move)}.** The same {data['people']} fitting profiles faced different jobs. "
        "We removed every job previously drawn for that person. The original ranking was "
        "trained on the other folds. Within each list, combining search and skill ranks "
        "preserved every job and empty place. No reserved profiles entered this follow-up.\n\n"
        f"Useful first choices went from **{a['good']}/{n}** to **{b['good']}/{n}** "
        f"({shift(move)}). Both had {a['empty']} empty mornings. "
        f"Of the {bounds['switched']} mornings with a different first job, {t['gained']} gained a useful job and "
        f"{t['lost']} lost one. Over the week, {move['better']} people gained, "
        f"{move['worse']} lost and {move['tied']} tied.\n\n"
        f"**Small-sample check.** Only {nonties} profiles had a nonzero weekly change. "
        f"An exploratory two-sided sign test on those profiles gives p = {prob:.4f}, "
        "assuming independent and equally likely gains and losses. It ignores the size "
        "of each change. The paired bootstrap can only resample the weeks observed here. "
        "A fresh set of profiles is needed to test generalization.\n\n"
        f"The draw included {x['drawn']} distinct pairs. {x['graded']} received numeric grades. "
        f"Sealed contradictions numbered {x['plain']}, unavailable texts {x['unavailable']}, "
        f"uncertain answers {x['cannot_tell']} and exhausted retries {x['exhausted']}. "
        f"Unresolved grades affected {bounds['unsupported']} {switches}. Resolving them either way "
        f"allows a net change of {low} to {high} useful first choices. This range covers "
        "missing answers only. We did not pool this follow-up with the main comparison.\n\n"
        "[New-pair plan](NEW_PAIRS.md) · [Signed predictions](extra-lock.json) · "
        "[Follow-up report](extra/reports/report.json)"
    )


def render(report: Row, extra: Row, original: Row, followup: Row) -> str:
    check(report, extra)
    measurements = {m["id"]: m for m in original["metrics"] if m["label_source"] == "full"}

    def value(name: str) -> float:
        return measurements[name]["value"]

    def votes(code: str, grade: str) -> int:
        return int(value(f"judge.confusion.code_{code}.judge_{grade}"))

    cells = {
        "both_good": votes("good", "good"),
        "both_bad": votes("bad", "bad"),
        "code_good_only": votes("good", "bad"),
        "judge_good_only": votes("bad", "good"),
    }
    cells["compared"] = sum(cells.values())
    first = report["full"]["first"]
    move = first["good_share_change"]
    t = report["first_transitions"]
    a, b = first["baseline"]["good"], first["challenger"]["good"]
    n = report["mornings"]
    lines = [
        "# Did the first choice improve?",
        "",
        f"**{interpret(move)}.** The original training recipe put a useful job first on "
        f"**{a} of {n} mornings**. The challenger did so on **{b} of {n}**. "
        f"The paired change was **{shift(move)}**.",
        "",
        uncertainty_note(first),
        "",
        f"Both methods used the same {report['people']} reserved synthetic profiles, five reconstructed mornings "
        "and the same base checks. They can select different jobs as well as change their order before the send decision. "
        "A useful first job passes the sealed limits and earns a model grade of 2 or 3. "
        "An empty first slot earns no credit.",
        "",
        "**Practical choice.** Keep the release unchanged. The separate "
        "[order-only experiment](#did-reordering-help-on-different-jobs) is worth trying on new people. "
        "It cannot improve the number or quality of jobs sent by itself. The release uses a "
        "risk gate and shuffles the jobs shown. Neither study measures the order a visitor sees.",
        "",
        f"The challenger gained {t['gained']} mornings and lost {t['lost']}. "
        f"Across whole weeks, {move['better']} people gained, {move['worse']} lost and {move['tied']} tied. "
        f"The methods placed the same job first on {t['same_filled_job']} mornings. "
        f"Both had no choice on {t['both_empty']}.",
        "",
        "## What changed in the rankings",
        "",
        "| Measure | Original recipe | Challenger | Paired change and 95% interval |",
        "|---|---:|---:|---:|",
    ]
    for source, depth, field, metric, title in (
        ("full", "first", "good", "good_share_change", "Useful first choices"),
        ("full", "all", "good", "good_share_change", "Useful jobs in all slots"),
        ("full", "all", "bad", "bad_share_change", "Bad jobs in all slots"),
        ("full", "all", "bad_mornings", "bad_morning_change", "Mornings with any bad job"),
        ("code", "first", "good", "good_share_change", "Useful first choices by code alone"),
        ("code", "all", "good", "good_share_change", "Useful jobs by code alone"),
    ):
        row = report[source][depth]
        units = n if field == "bad_mornings" else row["slots"]
        lines.append(
            f"| {title} | {row['baseline'][field]}/{units} | {row['challenger'][field]}/{units} | {shift(row[metric])} |"
        )
    lines.extend(
        [
            "",
            "Changes are challenger minus original recipe in percentage points (pp). "
            "Intervals resample paired person-weeks. They describe uncertainty over profiles, "
            "with the same postings, days and judges. Only the first row is primary.",
            "",
            "## Where a different order could help",
            "",
            "| Whole morning | Useful first | Useful only later | Jobs but none useful | Empty |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for k, label in (("baseline", "Original recipe"), ("challenger", "Challenger")):
        x = extra["existing_slates"][k]
        lines.append(
            f"| {label} | {x['good_first']} | {x['good_later_only']} | {x['no_good_choice']} | {x['empty']} |"
        )
    lines.extend(
        [
            "",
            f"The original offered at least one useful job on "
            f"{sum(extra['existing_slates']['baseline'][k] for k in ('good_first', 'good_later_only'))} mornings. "
            f"The challenger did so on "
            f"{sum(extra['existing_slates']['challenger'][k] for k in ('good_first', 'good_later_only'))}. "
            "Only mornings with a useful job lower down could gain from reordering alone. "
            "Empty mornings and slates with no useful job require a change to which jobs are available or selected.",
            "",
            "| Checks on filled slots | System violations | Sealed contradictions | Uncertain or missing grades | Unknown checks |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for k, label in (("baseline", "Original recipe"), ("challenger", "Challenger")):
        x = report["full"]["all"][k]
        lines.append(
            f"| {label} | {report['guard_findings'][k]} | {x['plain']} | {x['uncertain']} | {int(report['unknowns'][k]['n_unknown'])} |"
        )
    lines.extend(
        [
            "",
            "The guard checks the facts available to the system. The sealed limits are independent. "
            "One job can have multiple unknown checks. The policy allows some unknowns with a warning.",
            "",
            "## Why the training target matters",
            "",
            f"The release filled {value('coverage'):.1%} of available places. Its model-judged bad-morning rate was "
            f"{value('bad_morning_rate'):.1%}, while {value('bad_share_sent'):.1%} of the jobs it sent were bad. "
            "An empty morning cannot contain a bad job. These measures have different denominators.",
            "",
            "The original model learns to predict a rule-based label. The judge weighs the person's words "
            "against the complete posting. The table compares those two answers for the same jobs, "
            "excluding automatic contradictions, missing grades and uncertain answers.",
            "",
            "| Source | Agree | Only code says useful | Only judge says useful |",
            "|---|---:|---:|---:|",
            agreement_row("Published base slates", cells),
            agreement_row("Fitting pool", report["agreement"]["fit"]),
            agreement_row("Reserved union", report["agreement"]["audit"]),
            "",
            "Disagreement alone cannot establish which label is closer to a person's preference. "
            "The published comparison used mixed recorders. The development study used only Astra High.",
            "",
            "## Candidate selection",
            "",
            f"The selected ranking was `{report['candidate']}`. The original recipe was refitted on the "
            f"{report['fitting_people']} fitting profiles. Five folds held out whole people. "
            "Normalized discounted gain at five (nDCG@5) rewards useful jobs higher in the ranking. "
            "Concordance is the fraction of useful versus bad pairs ordered correctly, with half credit for ties. "
            "The observed pool favors the methods that supplied the questions. It uses last-day features.",
            "",
            "| Method | nDCG@5 | Concordance |",
            "|---|---:|---:|",
        ]
    )
    for name, x in sorted(report["selection"].items(), key=lambda kv: (-kv[1]["ndcg5"], kv[0])):
        lines.append(f"| `{name}` | {x['ndcg5']:.3f} | {x['concordance']:.3f} |")
    opt = extra["fit_reordering"]
    lines.extend(
        [
            "",
            f"**Separate fitting-only check.** Keeping the same jobs and combining search and skill ranks "
            f"changed {opt['switched']} first choices in {opt['mornings']} mornings. "
            f"The possible change in useful first choices was {opt['lower']:+d} to {opt['upper']:+d}. "
            f"This range covers {opt['unsupported']} switches with incomplete grades. "
            "It measures missing information, not sampling uncertainty. This alternative was never tried on the reserved people.",
            "",
            replication(followup),
            "",
            "## Recording coverage for the main comparison",
            "",
            "| Pool | Distinct pairs | Judged numerically | Sealed contradictions | Unavailable text | Cannot tell | Exhausted retries |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for part, name in (("fit", "Fitting"), ("audit", "Reserved")):
        x = report["coverage"][part]
        lines.append(
            f"| {name} | {x['drawn']} | {x['graded']} | {x['plain']} | {x['unavailable']} | {x['cannot_tell']} | {x['exhausted']} |"
        )
    lines.extend(
        [
            "",
            "The union counts a pair once. Both rankings receive the same answer for any shared pair. "
            "Non-numeric outcomes count against any filled slot. No human labelled the comparisons. "
            "The original evaluation, risk calibration, send policy and [release results](../../docs/RESULTS.md) remain unchanged.",
            "",
            "[Study design](README.md) · [Order-only plan](HEADROOM.md) · [Ranking lock](lock.json) · "
            "[Study report](reports/report.json) · [Order analysis](headroom/reports/report.json)",
            "",
            "## Try the ordering on invented jobs",
            "",
            "Run `uv run --offline python -m evals.dev_preview` to see the original and proposed positions, "
            "the search rank and the skill rank. Lower sums go first, with the original order breaking ties. "
            "The [implementation](../../evals/dev_preview.py) returns new opening indices without changing "
            "the slate or reassigning its risk scores.",
            "",
            "Rebuild the reports from the repository root with the installed dependencies.",
            "",
            "```sh",
            "uv run --offline python -m evals.dev_study report",
            "uv run --offline python -m evals.dev_headroom",
            "uv run --offline python -m evals.dev_extra report",
            "uv run --offline python -m evals.dev_results",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    settings = load_settings()
    directory = settings.root / STUDY

    def read(folder):
        return json.loads((folder / "reports" / "report.json").read_text("utf-8"))

    result = render(
        read(directory),
        read(directory / "headroom"),
        read(settings.root),
        read(directory / "extra"),
    )
    write_file(directory / "RESULTS.md", result)
    print(result.splitlines()[2])


if __name__ == "__main__":
    main()
