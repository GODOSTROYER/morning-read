"""The whole path from people, openings and labels to what the report says.

    python -m evals.run --reason "..."     # the scored run on the 120 evaluation people

`build` is the path itself. It takes a world and the people to report on, so tests and the dress
rehearsal run the same code on invented people. It scores the primary comparison twice where it
can: with `code` labels, and with `full` labels once the judge has answered and was good enough
on the planted pairs. Every metric of docs/EVAL_PLAN.md section 3 becomes a row with a value, or
a row that says why there is none.

The command refuses to start before the freeze, or with uncommitted inputs. It adds its lines to
`evals/panel_use.jsonl` before it shows anything. `make report` rebuilds the same files later
without a new line (`evals.report`).
"""

from __future__ import annotations

import argparse
import datetime as dt
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Any, Final, cast

import numpy as np

from evals import judge_quality, labels_sample, pipeline
from evals import metrics as m
from evals.judge_labels import Judge, SyntheticRefused, full_table
from evals.judged import (
    HUMAN_ROWS,
    JUDGE_BLANKS,
    JUDGED_BLANKS,
    blanks,
    collected,
    human_rows,
    judge_rows,
    judged_rows,
)
from evals.metrics import Rows, Sends
from evals.panel_use import Uncommitted, add_line, scored_commit
from evals.pipeline import World
from evals.reference_checks import rule_breaks
from evals.scored import NEW, OLD, PUBLISHED, Draws, Scored, bad_table, compared
from morning_read import engine, gate, replay, stats
from morning_read.checks import FIELD_OF
from morning_read.config import Settings, load_settings
from morning_read.corpus import read_lock
from morning_read.hashing import hash_text
from morning_read.labels import grades
from morning_read.labels.packet import PLANNED, Sample, key_path, write_sample
from morning_read.schemas import (
    Comparison,
    HumanGrade,
    LabelSource,
    MetricRow,
    PanelUse,
    PrefEvent,
    SelfTest,
)
from morning_read.web import example
from morning_read.web.report import OpeningExample
from morning_read.world import Scene, panel_from_events

NOT_YET: Final = "not yet run"
INVENTED: Final = "the postings are invented, so nothing can be said about real ones"
ALPHAS: Final = (0.05, 0.10, 0.15, 0.20, 0.30)
BANDS: Final = (("0-2", 0.0, 3.0), ("3-6", 3.0, 7.0), ("7-12", 7.0, 13.0), ("13+", 13.0, 99.0))
FAMILIES: Final = ("software", "data_ml", "product", "gtm")
APPETITES: Final = ("stated_stretch", "stated_steady", "not_stated")
DESCRIPTIVE: Final = "descriptive only: the group is small and no rule rests on it"
Variants = Mapping[str, Mapping[str, Sequence[PrefEvent]]]
"""By cue, then by person: what was read from their words with that cue added."""


@dataclass(frozen=True)
class Contents:
    """What a report holds. `synthetic` if anyone, any posting or any label was made up for a
    rehearsal; the writers of `evals.report` then keep it out of `reports/`."""

    metrics: tuple[MetricRow, ...]
    comparisons: tuple[Comparison, ...]
    synthetic: bool
    gates_failed: tuple[str, ...] = ()
    selftest: SelfTest | None = None
    opening_example: OpeningExample | None = None
    """The job that the first page opens on, chosen by `morning_read.web.example`."""
    sample: Sample | None = None
    """The slots for people's grades, drawn from the judged runs. Never part of the report."""


def contents(
    rows: Iterable[MetricRow],
    comparisons: Iterable[Comparison] = (),
    *,
    synthetic: bool,
    gates_failed: Iterable[str] = (),
    selftest: SelfTest | None = None,
    opening_example: OpeningExample | None = None,
    sample: Sample | None = None,
) -> Contents:
    """Rows in one fixed order. No id appears twice for a label source."""
    ordered = sorted(rows, key=lambda r: (r.id, r.label_source))
    twice = [k for k, n in Counter((r.id, r.label_source) for r in ordered).items() if n > 1]
    if twice:
        raise ValueError(f"more than one row for {twice}")
    return Contents(
        tuple(ordered), tuple(comparisons), synthetic, tuple(gates_failed), selftest, opening_example, sample,
    )  # fmt: skip


# --------------------------------------------------------------------------------------
# One label source
# --------------------------------------------------------------------------------------


def _systems(scored: Scored) -> dict[str, Sends]:
    """The gate, with no prefix, and the three simple ways of sending from the same slates."""
    slates = scored.old.slates
    who = slates.scene.panel.indices(scored.ids)
    openings = slates.openings[who]
    filled = openings >= 0
    similar = np.where(filled, slates.feature("bm25_percentile")[who], -np.inf)
    first = np.zeros_like(filled)
    first[:, :, 0] = True
    return {
        "": m.of_run(scored.old).only(who),
        "send_all.": Sends(openings, filled),
        "similarity_cutoff.": Sends(openings, filled & (similar > scored.cutoff)),
        "one_a_day.": Sends(openings, filled & first),
    }


def quality_rows(
    world: World, scored: Scored, draws: Draws, judged: tuple[int, int] | None
) -> Rows:
    """Morning quality (EVAL_PLAN 3.2), the stated risk, its curve and the stress test."""
    source, slates = scored.source, scored.old.slates
    who = world.scene.panel.indices(scored.ids)
    table = bad_table(world, source)[who]
    weights = m.resamples(len(who), draws.rates, draws.seed)
    systems = _systems(scored)
    rows = [
        found
        for prefix, sends in systems.items()
        for found in m.morning_rows(prefix, sends, sends.of(table), weights, source)
    ]
    after = m.of_run(scored.new).only(who)
    rows += m.morning_rows("", after, after.of(table), weights, source, suffix=f":{NEW}")
    by_id = {found.id: found for found in rows}
    good_sends = {
        prefix: int((sends.sent & ~sends.of(table)).sum()) for prefix, sends in systems.items()
    }
    rate, coverage = by_id["bad_morning_rate"], by_id["coverage"]
    if rate.value is not None and coverage.value is not None:
        told = judge_quality.stated_risk_wording(
            found_threshold=scored.old.lam is not None,
            coverage=coverage.value,
            observed=rate.value,
            low=cast(float, rate.low),
            high=cast(float, rate.high),
            gate_good_sends=good_sends[""],
            cutoff_good_sends=good_sends["similarity_cutoff."],
            good_kept=by_id["good_sends_kept"].value or 0.0,
            quality=judged,
        )
        missed = told["row"] in ("above", "not_supported")
        rows[rows.index(rate)] = rate.model_copy(
            update={"status": "missed" if missed else "ok", "reason": told["text"]}
        )

    rows.append(
        m.row(
            f"{OLD}.threshold", scored.old.lam, unit="risk", source=source,
            n=len(world.ids("calibrate")),
            status="ok" if scored.old.lam is not None else "not_run",
            reason="chosen on calibration people for a stated risk of 10%"
            if scored.old.lam is not None
            else "no threshold qualified, so everything is held",
        )
    )  # fmt: skip
    for alpha in ALPHAS:
        lam = pipeline.calibrate(world, OLD, label_source=source, alpha=alpha)
        sends = Sends(slates.openings[who], gate.passes(slates.risks[who], lam))
        rows += [
            found.model_copy(update={"baseline_id": None})
            for found in m.morning_rows(
                f"risk_curve.{100 * alpha:02.0f}.", sends, sends.of(table), weights, source
            )
            if not found.id.endswith("good_sends_kept")
        ]
    rows += _stress_rows(world, scored, draws)
    return rows + _group_rows(world, scored, systems[""], table, draws)


def _stress_rows(world: World, scored: Scored, draws: Draws) -> Rows:
    """λ from three mornings and half the employers, tried on the other two and the other half."""
    slates, panel, corpus = scored.old.slates, world.scene.panel, world.scene.corpus
    table = bad_table(world, scored.source)
    half = m.company_halves(corpus.companies, draws.seed)
    cal, who = panel.indices(world.ids("calibrate")), panel.indices(scored.ids)
    openings, risks = m.part_of(slates, slice(0, 3), half)
    bad = Sends(openings, openings >= 0).of(table)
    lam = gate.choose_lambda(risks[cal], bad[cal], slates.policy.gate.alpha)
    openings, risks = m.part_of(slates, slice(3, 5), ~half)
    sends = Sends(openings[who], gate.passes(risks[who], lam))
    weights = m.resamples(len(who), draws.rates, draws.seed)
    note = "on days and employers it had not seen; the stated risk does not cover this"
    kept = ("stress.bad_morning_rate", "stress.empty_mornings")
    return [
        found.model_copy(update={"baseline_id": None})
        for found in m.morning_rows(
            "stress.", sends, sends.of(table[who]), weights, scored.source, reason=note
        )
        if found.id in kept
    ]


def _group_rows(
    world: World, scored: Scored, sends: Sends, table: replay.Bools, draws: Draws
) -> Rows:
    cards = [world.cards[person_id] for person_id in scored.ids]
    groups = {
        f"by_role_family.{name}": [card.role_family == name for card in cards] for name in FAMILIES
    } | {
        f"by_experience.{name}": [low <= card.years_experience < high for card in cards]
        for name, low, high in BANDS
    }
    rows: Rows = []
    for name, members in groups.items():
        inside = np.flatnonzero(members)
        for metric in ("bad_morning_rate", "coverage"):
            if not len(inside):
                rows.append(_empty(f"{name}.{metric}", m.MORNINGS, scored.source))
                continue
            part = sends.only(inside)
            weights = m.resamples(len(inside), draws.rates, draws.seed)
            found = m.morning_rows(
                f"{name}.", part, part.of(table[inside]), weights, scored.source,
                reason=DESCRIPTIVE, baseline=None,
            )  # fmt: skip
            rows += [one for one in found if one.id == f"{name}.{metric}"]
    return rows


def _empty(name: str, unit: str, source: LabelSource) -> MetricRow:
    return m.row(
        name, None, n=0, unit=unit, source=source, status="not_run", reason="nobody is in it"
    )


# --------------------------------------------------------------------------------------
# The comparison
# --------------------------------------------------------------------------------------


def effect_rows(world: World, scored: Scored, draws: Draws) -> Rows:
    """Number 4: both effects, how they hold up, and the same with a threshold of its own.

    With uncertain labels the first coding is shown (`cannot_tell` bad, unlabelled at their worst
    for the new policy), and the reason gives the range over all of them.
    """
    source, found = scored.source, scored.found
    first, people = found.versions[0], len(scored.ids)
    put = partial(m.effect, people=people, source=source)

    def spread(name: str) -> str | None:
        if len(found.versions) == 1:
            return None
        values = [getattr(version, name).estimate for version in found.versions]
        return (
            "uncertain labels count against the new policy; read other ways the estimate runs "
            f"from {min(values):+.3f} to {max(values):+.3f}"
        )

    names = {
        "d_bad": m.JOBS, "d_good": m.JOBS, "d_empty3": m.PEOPLE,
        "bad_morning_new": m.MORNINGS, "bad_morning_old": m.MORNINGS,
    }  # fmt: skip
    rows = [
        put(f"{name}:{NEW}", getattr(first, name), unit=unit, reason=spread(name))
        for name, unit in names.items()
        if name != "d_empty3"
    ]
    # A difference of shares can be zero without being a share of zero.
    streaks = first.d_empty3
    rows.append(
        m.row(f"d_empty3:{NEW}", streaks.estimate, n=people, unit=names["d_empty3"], source=source,
              interval=streaks.interval(), method=streaks.method)
    )  # fmt: skip
    for name, ranges in (
        ("d_bad", (first.d_bad_without_one_company, first.d_bad_without_one_morning)),
        ("d_good", (first.d_good_without_one_company, first.d_good_without_one_morning)),
    ):
        estimate = getattr(first, name).estimate
        for left_out, between in zip(("company", "morning"), ranges, strict=True):
            rows.append(
                m.row(f"{name}.without_one_{left_out}:{NEW}", estimate, n=people, unit=m.JOBS,
                      source=source, interval=between, method=f"leave_one_{left_out}_out",
                      reason=f"the range when any one {left_out} is left out")
            )  # fmt: skip
    own = "each policy with its own threshold; this row has no verdict"
    rows += [
        put(f"recalibrated.{name}:{NEW}", getattr(scored.again, name), unit=m.JOBS, reason=own)
        for name in ("d_bad", "d_good")
    ]
    floor = world.rule["label_coverage_floor"]
    enough = found.label_coverage >= floor
    rows.append(
        m.count(
            f"label_coverage:{NEW}", cast(Any, found.label_coverage), n=len(found.changes),
            unit="share of changed jobs", source=source, status="ok" if enough else "missed",
            why=f"{found.unlabelled_changes} of {len(found.changes)} changed jobs have no label; "
            f"a verdict needs {floor:.0%}",
        )
    )  # fmt: skip
    bad, good = _base_per_week(world, scored)
    for name, value in (("bad", bad), ("good", good)):
        rows.append(m.count(f"{OLD}.{name}_sends_per_week", cast(Any, value), n=people, unit=m.JOBS,
                            source=source, why="the scale for the margins"))  # fmt: skip
    return rows + _appetite_rows(world, scored, draws)


def _base_per_week(world: World, scored: Scored) -> tuple[float, float]:
    who = world.scene.panel.indices(scored.ids)
    sends = m.of_run(scored.old).only(who)
    bad = sends.of(bad_table(world, scored.source)[who])
    return (
        float((sends.sent & bad).sum()) / len(who),
        float((sends.sent & ~bad).sum()) / len(who),
    )


def _appetite_rows(world: World, scored: Scored, draws: Draws) -> Rows:
    first = scored.found.versions[0]
    cards = [world.cards[person_id] for person_id in scored.ids]
    said = ["not_stated" if not c.mentions_stretch else f"stated_{c.stretch}" for c in cards]
    rows: Rows = []
    for appetite in APPETITES:
        inside = np.flatnonzero([one == appetite for one in said])
        for name, by_company in (("d_bad", first.bad_by_company), ("d_good", first.good_by_company)):  # fmt: skip
            full = f"by_appetite.{appetite}.{name}:{NEW}"
            if not len(inside):
                rows.append(_empty(full, m.JOBS, scored.source))
                continue
            found = stats.bootstrap_people(
                by_company[inside].sum(axis=1), m.resamples(len(inside), draws.rates, draws.seed)
            )
            rows.append(m.effect(full, found, people=len(inside), unit=m.JOBS,
                                 source=scored.source, reason=DESCRIPTIVE))  # fmt: skip
    return rows


def comparison_record(
    world: World, scored: Scored, rows: Iterable[MetricRow], role: str = "primary"
) -> Comparison:
    """The comparison in the shape that the pages read. `rows` are those of `effect_rows`."""
    found, by_id = scored.found, {r.id.removesuffix(f":{NEW}"): r for r in rows}
    verdict, first = found.verdict, found.versions[0]
    if verdict is None:
        raise ValueError("an exploratory comparison never goes into the report")
    bad, good = _base_per_week(world, scored)
    moved: dict[str, list[str]] = {}
    for change in found.changes:
        moved.setdefault(change.person_id, []).append(change.opening_id)
    ship = world.rule["ship"]
    return Comparison.model_validate(
        {
            "new": NEW, "old": OLD, "role": role, "label_source": scored.source,
            "result": verdict.result, "result_reason": verdict.reason or None,
            "rule_fired": verdict.rule_fired, "label_coverage": found.label_coverage,
            "versions": [
                {"cannot_tell": v.cannot_tell, "unlabelled": v.unlabelled, "result": v.result}
                for v in verdict.versions
            ],
            "fixed": {
                name: by_id[name].row()
                for name in ("d_bad", "d_good", "d_empty3", "bad_morning_new", "bad_morning_old")
            },
            "recalibrated": {n: by_id[f"recalibrated.{n}"].row() for n in ("d_bad", "d_good")},
            "margin_share_of_base": {
                "bad": stats.margin_share(ship["d_bad"]["at_most"], bad),
                "good": stats.margin_share(ship["d_good"]["at_least"], good),
            },
            "people": [
                {
                    "person_id": person_id,
                    "d_bad": round(float(first.bad_by_company[p].sum())),
                    "d_good": round(float(first.good_by_company[p].sum())),
                    "changed": sorted(moved[person_id]),
                }
                for p, person_id in enumerate(found.person_ids)
                if person_id in moved
            ],
        }
    )  # fmt: skip


# --------------------------------------------------------------------------------------
# What code alone can say
# --------------------------------------------------------------------------------------


def code_rows(
    world: World, scored: Scored, draws: Draws, variants: Variants | None
) -> tuple[Rows, list[str]]:
    """The rows that rest on code labels or on none, whatever chose the threshold. Returns the
    engineering gates that failed as well."""
    who = world.scene.panel.indices(scored.ids)
    weights = m.resamples(len(who), draws.rates, draws.seed)
    good, plain = world.labels["code"][who] == replay.GOOD, world.plainly_bad[who]
    corpus = world.scene.corpus
    rows: Rows = []
    for prefix, sends in _systems(scored).items():
        rows += m.false_silence_rows(prefix, sends, good, corpus.live, weights)
    search = m.search_only(world.scene, who)
    base, new = (m.of_run(run).only(who) for run in (scored.old, scored.new))
    broken = {
        "": len(pipeline.breaks(world, scored.old, scored.ids)),
        f":{NEW}": len(pipeline.breaks(world, scored.new, scored.ids)),
        "search_only.": len(_search_breaks(world, who, search)),
    }
    for system, sends in (("", base), (f":{NEW}", new), ("search_only.", search)):
        own = system == "search_only."

        def named(name: str, system: str = system) -> str:
            return name + system if system.startswith(":") else system + name

        rows.append(
            m.ratio(
                named("violations_sent"),
                (sends.sent & sends.of(plain)).sum(axis=(1, 2)).astype(np.float64),
                sends.sent.sum(axis=(1, 2)).astype(np.float64), weights, unit=m.SENDS,
                source="code", baseline=None if own else "search_only.violations_sent",
            )
        )  # fmt: skip
        wrong = broken[system]
        rows.append(
            m.share(
                named("rule_breaks"), wrong, int(sends.sent.sum()), unit=m.SENDS, source="none",
                baseline=None if own else "search_only.rule_breaks",
                **({} if own or not wrong else {"status": "missed", "reason": "must be 0"}),
            )
        )  # fmt: skip
    failed = [f"rule_breaks{p}" for p in ("", f":{NEW}") if broken[p]]

    twice = pipeline.compare_policies(
        world, OLD, OLD, people=scored.ids, lam=scored.old.lam, verdict=False, draws=1,
        seed=draws.seed,
    )  # fmt: skip
    still = not twice.changes
    rows.append(
        m.count("same_policy_twice", len(twice.changes), n=len(who), unit="changed jobs",
                source="code", why="a policy against itself must change nothing",
                status="ok" if still else "missed")
    )  # fmt: skip
    complete, sent = _traced(scored.old, who)
    rows.append(m.share("trace_completeness", complete, sent, unit=m.SENDS, source="none",
                        status="ok" if complete == sent else "missed",
                        reason="every stated fact must lead to its words or its listing field"))  # fmt: skip
    if complete != sent:
        failed.append("trace_completeness")
    if not still:
        failed.append("same_policy_twice")

    lost = replay.losses_by_stage(scored.old, world.labels["code"] == replay.GOOD, scored.ids)
    total = _good_never_sent(scored.old, good, who)
    why = "every good job that was open this week and never sent, counted once"
    rows += [
        m.count(f"loss_by_stage.{stage}", number, n=total, unit="good jobs", source="code", why=why)
        for stage, number in lost.items()
    ]
    rows.append(m.count("loss_by_stage", total, n=total, unit="good jobs", source="code", why=why))
    if sum(lost.values()) != total:
        failed.append("loss_by_stage")

    top, places = m.top_share(scored.old.slates.openings[who])
    rows.append(
        m.count("exposure.top_10_share", cast(Any, top / places if places else 0.0), n=places,
                unit="share of slate places", source="none", why="every slate place was counted")
    )  # fmt: skip
    rows += [
        m.row(f"exposure.good_sends_lost.cap_{cap}", None, unit="good jobs", source="code",
              status="not_run", reason="comes with the secondary policies, after the first release")
        for cap in ("none", "12", "6", "3")
    ]  # fmt: skip
    rows.append(m.row("closed_when_sent", None, unit=m.SENDS, source="none", status="not_run",
                      reason="Not measurable here: the mornings are rebuilt from one capture"))  # fmt: skip
    rows.append(_cue_row(world, scored.old, variants))
    return rows, failed


def _search_breaks(world: World, who: m.Ints, search: Sends) -> list[Any]:
    panel, corpus = world.scene.panel, world.scene.corpus
    sent = []
    for row, morning, slot in np.argwhere(search.sent).tolist():
        opening = int(search.openings[row, morning, slot])
        state = panel.views[int(panel.view_of[who[row], morning])].readings[0]
        sent.append((state, corpus.openings[opening], corpus.fields[opening]))
    return rule_breaks(sent, world.cities)


def _good_never_sent(run: engine.Run, good: replay.Bools, who: m.Ints) -> int:
    """Counted from the pools and the sends, not from the stages that it checks."""
    return int((good & run.slates.scene.corpus.live.any(axis=0) & (run.first_sent[who] < 0)).sum())


def _traced(run: engine.Run, who: m.Ints) -> tuple[int, int]:
    """Sends whose every stated fact leads to a stored phrase that still has its hash, or to a
    named listing field."""
    corpus = run.slates.scene.corpus
    sends = m.of_run(run).only(who)
    sent = sends.openings[sends.sent].tolist()

    def leads(opening: int) -> bool:
        for name in FIELD_OF.values():
            found = corpus.fields[opening].get(name)
            if found is None or found.state != "stated":
                continue
            words = found.span is not None and hash_text(found.span) == found.span_hash
            if not words and found.ats_field is None:
                return False
        return True

    ok = {opening: leads(opening) for opening in set(sent)}
    return sum(ok[opening] for opening in sent), len(sent)


def _cue_row(world: World, run: engine.Run, variants: Variants | None) -> MetricRow:
    """Fairness: do words that survive redaction change any decision of the matcher?"""
    name, unit = "cues.decisions_changed", "share of people with a cue added"
    if variants is None:
        return m.row(name, None, unit=unit, source="none", status="not_run", reason=NOT_YET)
    changed = total = 0
    for of_person in variants.values():
        scene = Scene(world.scene.corpus, panel_from_events(of_person, _read_on(world, of_person)))
        again = engine.run(scene, run.slates.policy, world.model, run.lam, seed=run.seed)
        for person_id in of_person:
            p, q = scene.panel.index_of[person_id], world.scene.panel.index_of[person_id]
            total += 1
            changed += _decisions(again, p) != _decisions(run, q)
    return m.share(name, changed, total, unit=unit, source="none",
                   reason="four texts of a person are not independent, so the interval is narrow")  # fmt: skip


def _read_on(world: World, events: Mapping[str, Sequence[PrefEvent]]) -> list[str]:
    """Recorded words are read at the capture date on every morning (`evals.pipeline`)."""
    return [world.scene.corpus.dates[-1]] * len(world.scene.corpus.dates)


def _decisions(run: engine.Run, person: int) -> tuple[Any, ...]:
    asked = [
        int(rows.opening[row]) if row >= 0 else -1
        for rows, row in zip(run.slates.mornings, run.ask_row[person].tolist(), strict=True)
    ]
    return (run.slates.openings[person].tolist(), run.sent[person].tolist(), asked)


# --------------------------------------------------------------------------------------
# All of it
# --------------------------------------------------------------------------------------


def build(
    world: World,
    people: pipeline.People,
    *,
    corpus_kind: str,
    judge: Judge | None = None,
    human: Sequence[HumanGrade] = (),
    variants: Variants | None = None,
    others: Iterable[MetricRow] = (),
    selftest: SelfTest | None = None,
    draws: Draws = PUBLISHED,
) -> Contents:
    """The report on `people`, a split or a list of ids. `others` are rows from elsewhere.

    With invented postings, or no judge, numbers 3 and 4 are `not_run` and all results are
    scored by code.
    """
    ids = world.ids(people)
    by_code = compared(world, ids, "code", draws)
    quality, effects = quality_rows(world, by_code, draws, None), effect_rows(world, by_code, draws)
    comparisons = [comparison_record(world, by_code, effects)] if by_code.found.verdict else []
    rows = [*others, *quality, *effects]
    main = by_code

    sample = None

    row = None if judge is None else judge_quality.quality_row(*judge.quality)
    if judge is None or corpus_kind == "invented":
        why = INVENTED if corpus_kind == "invented" else NOT_YET
        rows += m.blank([*quality, *effects], "full", "not_run", why)
        rows += blanks({**JUDGE_BLANKS, **JUDGED_BLANKS}, ("full",), "not_run", why)
        rows += blanks(HUMAN_ROWS, ("human", "combined"), "not_run",
                        why if why == INVENTED else f"{why}; human labels 0 of {PLANNED} planned")  # fmt: skip
    elif row == "withheld":
        why = str(judge_quality.consequence(*judge.quality)["text"])
        rows += [*judge_rows(judge), *m.blank([*quality, *effects], "full", "withheld", why)]
        rows += blanks(JUDGED_BLANKS, ("full",), "withheld", why)
        rows += blanks(HUMAN_ROWS, ("human", "combined"), "withheld", why)
    else:
        judged = world.with_labels("full", full_table(world, judge))
        main = compared(judged, ids, "full", draws)
        full_quality = quality_rows(judged, main, draws, judge.quality)
        full_effects = effect_rows(judged, main, draws)
        rows += [*full_quality, *judge_rows(judge), *judged_rows(judged, main, judge, draws)]
        rows += human_rows(judged, main, human, draws)
        sample = labels_sample.from_runs(
            main.old, main.new, main.found, synthetic=world.name == "invented" or judge.synthetic
        )
        if row == "allowed":
            rows += full_effects
            if main.found.verdict:
                comparisons.append(comparison_record(judged, main, full_effects))
        else:
            why = str(judge_quality.consequence(*judge.quality)["text"])
            rows += m.blank(full_effects, "full", "withheld", why)
    labelled = collected(human)
    rows.append(m.count("human_labels", labelled, n=PLANNED, unit="labels", source="none",
                        why=f"human labels {labelled} of {PLANNED} planned"))  # fmt: skip
    more, failed = code_rows(world, main, draws, variants)
    synthetic = world.name == "invented" or any(r.synthetic for r in human)
    synthetic = synthetic or (judge is not None and judge.synthetic)
    opens = example.choose(
        world.scene, ids, by_code.old.slates.codes, by_code.new.slates.codes,
        (by_code.old, by_code.new),
    )  # fmt: skip
    return contents(
        [*rows, *more],
        comparisons,
        synthetic=synthetic,
        gates_failed=failed,
        selftest=selftest,
        opening_example=opens,
        sample=sample,
    )


# --------------------------------------------------------------------------------------
# The scored run
# --------------------------------------------------------------------------------------

SCORED: Final = (
    "data/cities.yaml",
    "data/colleges.yaml",
    "data/frozen",
    "data/skills.yaml",
    "evals/GATE_FROZEN.json",
    "evals/build_labels.py",
    "evals/card_prefs.py",
    "evals/fit_policy.md",
    "evals/judge_items.py",
    "evals/judge_quality.py",
    "evals/judged.py",
    "evals/judge_labels.py",
    "evals/labels_sample.py",
    "evals/metrics.py",
    "evals/pipeline.py",
    "evals/planted.jsonl",
    "evals/reference_checks.py",
    "evals/run.py",
    "evals/score.py",
    "evals/scored.py",
    "evals/truth",
    "evals/verdict_rule.yaml",
    "evals/human",
    "fixtures/judge_fit",
    "fixtures/read_person",
    "policies",
    *(
        f"src/morning_read/{name}.py"
        for name in (
            "build_db", "checks", "engine", "exposure", "gate", "hashing", "mornings", "policies",
            "replay", "risk", "search", "stats", "text", "world",
        )
    ),
    "src/morning_read/fields",
    "src/morning_read/prefs",
    "src/morning_read/web/example.py",
)  # fmt: skip
"""What decides the numbers. A change to any of them makes the next report a new scored run."""


class NotReady(RuntimeError):
    """An input exists that this path cannot use yet."""


def load_judge(settings: Settings) -> Judge | None:
    """The recorded judge, or None before any judging."""
    if not any((settings.fixtures / "judge_fit").glob("*.jsonl")):
        return None
    raise NotReady(
        "the judge has answered, but nothing rebuilds its question lists for groups 2 to 10 yet"
    )


def load_variants(settings: Settings) -> Variants:
    """What was read from each text with a cue added, by cue and by original person."""
    from evals import score_prefs
    from morning_read.build_db import person_events
    from morning_read.model_client import read_jsonl
    from morning_read.schemas import Person
    from morning_read.text import Cities, load_colleges

    reader = score_prefs._reader(settings, Cities.load(settings.data / "cities.yaml"))
    colleges = load_colleges(settings.data / "colleges.yaml")
    found: dict[str, dict[str, Sequence[PrefEvent]]] = {}
    for line in read_jsonl(settings.frozen / "people.jsonl"):
        person = Person.model_validate(line)
        if person.variant_of is not None and person.cue is not None:
            events = person_events(reader, person, colleges)
            renamed = [e.model_copy(update={"person_id": person.variant_of}) for e in events]
            found.setdefault(person.cue, {})[person.variant_of] = tuple(renamed)
    return found


def evaluation(settings: Settings) -> Contents:
    """The report on the 120 evaluation people, from committed files. Whoever calls this for a
    new result owes a line in `evals/panel_use.jsonl`."""
    from evals import components

    world = pipeline.load_world(settings, ("dev", "calibrate", "evaluate"))
    return build(
        world,
        "evaluate",
        corpus_kind=read_lock(settings).corpus_kind,
        judge=load_judge(settings),
        human=grades.load(settings),
        variants=load_variants(settings),
        others=components.rows(settings),
        selftest=components.selftest(settings),
    )


def keep_sample(settings: Settings, made: Contents) -> str:
    """Store the draw for `mr labels export`, once, after a run that the judge has graded. The
    draw is a function of the runs and the seed, so a later report finds the same slots."""
    if made.sample is None:
        return "no sample for human grades: the judge has not graded, or may not be used"
    if made.sample.synthetic:
        raise SyntheticRefused("slots of made-up people are never given to a rater")
    if key_path(settings).exists() or grades.load(settings):
        return "the sample for human grades is already in use and stays as it is"
    return f"sample for human grades: {write_sample(settings, made.sample)}"


def main(argv: Sequence[str] | None = None) -> int:
    from evals import report

    parser = argparse.ArgumentParser(description="Score the 120 evaluation people once more.")
    parser.add_argument("--reason", required=True, help="why these people are looked at again")
    parser.add_argument("--date", help="default: today, UTC")
    asked = parser.parse_args(argv)
    settings = load_settings()
    try:
        if not (settings.root / pipeline.FROZEN).is_file():
            raise pipeline.NotFrozen(f"{pipeline.FROZEN} does not exist yet")
        commit = scored_commit(settings.root, SCORED)
        made = evaluation(settings)
    except (NotReady, Uncommitted, pipeline.NotFrozen) as error:
        print(f"not ready: {error}")
        return 1
    date = asked.date or dt.datetime.now(dt.UTC).date().isoformat()
    scored = {
        found.label_source
        for found in made.metrics
        if found.id == "bad_morning_rate" and found.value is not None
    }
    for source in sorted(scored):
        add_line(
            settings.root,
            PanelUse(date=date, commit=commit, policy=NEW, label_source=source,
                     reason=asked.reason),
        )  # before anything is shown: whoever sees it has used the people  # fmt: skip
    report.write(settings, made)
    print(keep_sample(settings, made))
    print(report.targets(made))
    for name in made.gates_failed:
        print(f"GATE FAILED: {name}")
    return 1 if made.gates_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
