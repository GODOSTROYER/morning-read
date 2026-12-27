"""Render aggregate discovery evidence. No source rows are needed to reproduce the page."""

from typing import Any

STUDIES = {
    "tech_to_roles": "Tech → Roles",
    "tech_to_roles_supported": "Tech → Roles, shared titles only",
    "roles_to_tech": "Roles → Tech",
    "roles_to_tech_supported": "Roles → Tech, shared titles only",
    "onet": "O*NET task → sibling task",
}
METHODS = {
    "fixed": "Fixed first five",
    "bm25": "BM25",
    "semantic": "Local word vectors",
    "hybrid": "Rank fusion",
}


def pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.1%}"


def render(report: dict[str, Any]) -> str:
    lines = [
        "# Does the search travel across datasets?",
        "",
        "Generated from [report.json](reports/report.json). "
        "See the [protocol and sources](README.md) for reproduction and attribution.",
        "",
        "A hit means a retrieved duty has the same normalized title as the query, "
        "or the same occupation code for O*NET. Some good matches have a different title. "
        "Some jobs under the same title are unrelated. No one rated these suggestions.",
        "",
        "## What a remote requirement changes",
        "",
    ]
    r = report["remote"]
    lines.extend(
        [
            f"Across {r['rows']:,} synthetic postings and {r['queries']:,} distinct title searches, "
            f"{r['raw_unsafe_queries']:,} unfiltered lists contained at least one posting without "
            f"an explicit Yes for remote work ({r['raw_violations']:,} of {r['raw_slots']:,} slots).",
            "",
            f"Filtering before ranking filled {r['before_slots']:,} slots. Filtering just the first "
            f"five after ranking filled {r['after_slots']:,}. The earlier check filled more slots for "
            f"{r['more']:,} searches, the same for {r['same']:,} and fewer for {r['fewer']:,}. "
            f"It recovered {r['recovered']:,} otherwise empty lists. "
            f"The two guarded lists contained {r['before_violations']:,} and "
            f"{r['after_violations']:,} violations respectively.",
            "",
            "This compares a five-slot cutoff without backfill. Remote eligibility alone does not "
            "establish a location match or the value of an extra suggestion.",
            "",
            "## Can a duty find its title or occupation?",
            "",
            "The first sample in each direction includes absent labels and empty results. "
            "The second draws from titles present in both sources, before applying the sample cap. "
            "It can include queries outside the first sample. Never pool the two.",
            "",
        ]
    )
    for key, title in STUDIES.items():
        if key not in report["retrieval"]:
            continue
        item = report["retrieval"][key]
        metrics = item["metrics"]
        lines += [f"### {title}", ""]
        if not metrics:
            lines += ["No usable queries or candidate duties after exclusions.", ""]
            continue
        lines.extend(
            [
                f"{metrics['queries']:,} queries across {metrics['distinct_titles']:,} labels against "
                f"{item['counts']['gallery_selected']:,} candidate duties. The candidate set contains "
                f"the target label for {metrics['supported_queries']:,} queries.",
                "",
                "| Method | Hit at 1 | Hit at 5 | Supported at 5 | Macro at 5 | MRR at 5 | Empty | Wins / losses / ties |",
                "|---|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for method, label in METHODS.items():
            m = metrics["methods"][method]
            lines.append(
                f"| {label} | {pct(m['hit_at_1'])} | {pct(m['hit_at_5'])} | "
                f"{pct(m['supported_hit_at_5'])} | {pct(m['macro_hit_at_5'])} | "
                f"{m['mrr_at_5']:.3f} | {m['empty_queries']} | "
                f"{m['wins']} / {m['losses']} / {m['ties']} |"
            )
        fused = metrics["methods"]["hybrid"]
        clean = item.get("no_title_words")
        if key != "onet":
            if clean:
                lines += [
                    "",
                    f"After excluding queries with any remaining title words, "
                    f"{clean['supported_queries']:,} of {clean['queries']:,} labels are available. "
                    "Hit at five on this subset is "
                    + ", ".join(
                        f"{pct(clean['methods'][k]['hit_at_5'])} for {label}"
                        for k, label in METHODS.items()
                    )
                    + ".",
                ]
            else:
                lines.extend(["", "No queries remained after excluding every title word."])
        if fused["loo_delta_min"] is not None:
            lines.extend(
                [
                    "",
                    "Leaving out each label in turn, the difference in hit rate at five "
                    f"between rank fusion and BM25 ranges from {100 * fused['loo_delta_min']:+.2f} "
                    f"to {100 * fused['loo_delta_max']:+.2f} percentage points.",
                ]
            )
        lines += [""]
    y = report["experience"]
    lines.extend(
        [
            "Wins, losses and ties compare each query with BM25 at five. Supported divides by "
            "queries whose label exists. Macro gives each label equal weight. MRR averages "
            "the reciprocal of the first correct rank, with zero beyond fifth. A dash means "
            "there is no denominator. The leave-one-label-out range is a sensitivity check.",
            "",
            "## Structured experience minima",
            "",
            f"Of {y['rows']:,} Tech rows, {y['missing']:,} had no years value and "
            f"{y['ambiguous']:,} were ambiguous. There were {y['minimum_mismatches']:,} "
            f"disagreements with the independent field reader, {y['at_mismatches']:,} in "
            f"{y['at_checks']:,} checks at the minimum and {y['below_mismatches']:,} in "
            f"{y['below_checks']:,} checks one month below a positive minimum.",
            "",
            "These are boundary checks on a structured field. The datasets do not establish how "
            "well the system reads alternatives in prose, understands bilingual preferences, "
            "detects feed errors or helps a person find a useful job. Those need separate evidence.",
            "",
            "## Decision",
            "",
            "Keep the interactive example on its transparent word search. The comparison is "
            "diagnostic. Switching the shipped ranker would require independent assessments of "
            "actual duties under the same constraints on fresh, consented searches.",
        ]
    )
    return "\n".join(lines) + "\n"
