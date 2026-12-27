"""The whole path from people, openings and labels to what the report says.

    python -m evals.run --reason "..."     # the scored run on the 120 evaluation people

`build` is the path itself. It takes a world and the people to report on, so tests and the dress
rehearsal run the same code on invented people. It scores the primary comparison twice where it
can: with `code` labels, and with `full` labels once the judge has answered and was good enough
on the planted pairs. Every metric of docs/EVAL_PLAN.md section 3 becomes a row with a value, or
a row that says why there is none.

The command refuses to start before the freeze, with a closed file that has changed since, with
a self-test made from other inputs, or with uncommitted inputs. It adds its lines to
`evals/panel_use.jsonl` before it shows anything. `make report` rebuilds the same files later
without a new line (`evals.report`).
"""

from __future__ import annotations

import argparse
import datetime as dt
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Final, cast

import numpy as np

from evals import inputs, judge_plan, judge_quality, labels_sample, pipeline, secondary
from evals import metrics as m
from evals.effects import DESCRIPTIVE, comparison_record, effect_rows, empty
from evals.freeze import FROZEN
from evals.judge_labels import PLANTED_GROUP, Judge, SyntheticRefused, judged_world
from evals.judge_labels import NotReady as NotReady
from evals.judge_plan import load_judge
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
from morning_read import engine, gate, replay
from morning_read.checks import FIELD_OF
from morning_read.config import Settings, load_settings
from morning_read.corpus import read_lock
from morning_read.hashing import hash_text
from morning_read.labels import grades
from morning_read.labels.packet import (
    PLANNED,
    Sample,
    key_path,
    read_sample,
    sample_path,
    write_sample,
)
from morning_read.model_client import fixture_key
from morning_read.recordings import RecordingStore
from morning_read.schemas import (
    Comparison,
    HumanGrade,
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
REMOVED: Final = "removed_after_scoring"
AS_BEFORE_REMOVAL: Final = (
    "removed at the employer's request after the evaluation people were first scored; the risk "
    "model, the self-test on planted changes and every threshold that a result had used are as "
    "they were before the removal, because choosing them again would move a threshold after "
    "results were seen"
)
"""The reason of the row `removed_after_scoring`, for every place that shows the results."""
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
    thresholds: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    """Every threshold that was used, by label source: kept if a posting is removed later."""
    input_hashes: Mapping[str, str] | None = None
    """What a scored run was made from, at the time its thresholds were first used."""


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


def thresholds(world: World, scored: Scored) -> dict[str, Any]:
    """The threshold for each stated risk, and the cut-off of the simple baseline."""
    risks = {
        pipeline.level(alpha): pipeline.calibrate(
            world, OLD, label_source=scored.source, alpha=alpha
        )
        for alpha in ALPHAS
    }
    return {"risk": risks, "similarity_cutoff": scored.cutoff}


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
                rows.append(empty(f"{name}.{metric}", m.MORNINGS, scored.source))
                continue
            part = sends.only(inside)
            weights = m.resamples(len(inside), draws.rates, draws.seed)
            found = m.morning_rows(
                f"{name}.", part, part.of(table[inside]), weights, scored.source,
                reason=DESCRIPTIVE, baseline=None,
            )  # fmt: skip
            rows += [one for one in found if one.id == f"{name}.{metric}"]
    return rows


# --------------------------------------------------------------------------------------
# What code alone can say
# --------------------------------------------------------------------------------------


def code_rows(
    world: World,
    scored: Scored,
    draws: Draws,
    variants: Variants | None,
    *,
    by_code: Scored | None = None,
) -> tuple[Rows, list[str]]:
    """The rows that rest on code labels or on none, whatever chose the threshold. Returns the
    engineering gates that failed as well.

    `by_code` is the run at the threshold chosen with code labels, when `scored` used another.
    Rule breaks must then be 0 at both thresholds, and their rows say which count is which."""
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
    at_code = (
        {}
        if by_code is None
        else {
            "": len(pipeline.breaks(world, by_code.old, by_code.ids)),
            f":{NEW}": len(pipeline.breaks(world, by_code.new, by_code.ids)),
        }
    )
    for system, sends in (("", base), (f":{NEW}", new), ("search_only.", search)):
        own = system == "search_only."

        def named(name: str, system: str = system) -> str:
            return name + system if system.startswith(":") else system + name

        told: dict[str, Any] = {}
        if not own and broken[system]:
            told = {"status": "missed", "reason": "must be 0"}
        if system in at_code:
            counts = (
                f"at the threshold chosen with {scored.source} labels: {broken[system]}; "
                f"at the threshold chosen with code labels: {at_code[system]}"
            )
            either = broken[system] or at_code[system]
            told = (
                {"status": "missed", "reason": f"must be 0 at both thresholds; {counts}"}
                if either
                else {"reason": counts}
            )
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
                baseline=None if own else "search_only.rule_breaks", **told,
            )
        )  # fmt: skip
    failed = [f"rule_breaks{p}" for p in ("", f":{NEW}") if broken[p]]
    failed += [f"rule_breaks{p} (code threshold)" for p, n in at_code.items() if n]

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
    rows += secondary.cap_rows(world, scored.ids, seed=draws.seed)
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
    drawn: Sample | None = None,
    variants: Variants | None = None,
    others: Iterable[MetricRow] = (),
    selftest: SelfTest | None = None,
    draws: Draws = PUBLISHED,
) -> Contents:
    """The report on `people`, a split or a list of ids. `others` are rows from elsewhere.

    `drawn` is the stored draw that `human` grades belong to. Without it the draw is made again
    from the runs, which is the same one as long as nothing decided differently.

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
    judged = world
    used = {"code": thresholds(world, by_code)}

    row = None if judge is None else judge_quality.quality_row(*judge.quality)
    explanation = (
        NOT_YET
        if judge is None
        else str(judge_quality.clear_set_quality(judge.planted, judge.planted_answers)["text"])
    )
    if judge is None or corpus_kind == "invented":
        why = INVENTED if corpus_kind == "invented" else NOT_YET
        rows += m.blank([*quality, *effects], "full", "not_run", why)
        rows += blanks({**JUDGE_BLANKS, **JUDGED_BLANKS}, ("full",), "not_run", why)
        rows += blanks(HUMAN_ROWS, ("human", "combined"), "not_run",
                        why if why == INVENTED else f"{why}; human labels 0 of {PLANNED} planned")  # fmt: skip
    elif row == "withheld":
        why = explanation
        rows += [*judge_rows(judge), *m.blank([*quality, *effects], "full", "withheld", why)]
        rows += blanks(JUDGED_BLANKS, ("full",), "withheld", why)
        rows += blanks(HUMAN_ROWS, ("human", "combined"), "withheld", why)
    else:
        judged = judged_world(world, judge)
        main = compared(judged, ids, "full", draws)
        used["full"] = thresholds(judged, main)
        full_quality = quality_rows(judged, main, draws, judge.quality)
        full_effects = effect_rows(judged, main, draws)
        rows += [*full_quality, *judge_rows(judge), *judged_rows(judged, main, judge, draws)]
        rows += human_rows(judged, main, human, draws, drawn)
        sample = labels_sample.from_runs(
            main.old, main.new, main.found, synthetic=world.name == "invented" or judge.synthetic
        )
        if row == "allowed":
            rows += full_effects
            if main.found.verdict:
                comparisons.append(comparison_record(judged, main, full_effects))
        else:
            why = explanation
            rows += m.blank(full_effects, "full", "withheld", why)
    labelled = collected(human)
    rows.append(m.count("human_labels", labelled, n=PLANNED, unit="labels", source="none",
                        why=f"human labels {labelled} of {PLANNED} planned"))  # fmt: skip
    more, failed = code_rows(
        world, main, draws, variants, by_code=None if main is by_code else by_code
    )
    judged_too = judged if judged is not world and row == "allowed" else None
    others_found = secondary.build(world, judged_too, ids, draws)
    more += others_found.rows
    failed += others_found.failed
    comparisons += others_found.comparisons
    if judged_too is None:
        status: Any = "not_run" if judge is None or corpus_kind == "invented" else "withheld"
        why = INVENTED if corpus_kind == "invented" else explanation
        more += m.blank(others_found.judgeable, "full", status, why)
    synthetic = world.name == "invented" or any(r.synthetic for r in human)
    synthetic = synthetic or (judge is not None and judge.synthetic)
    opens = example.choose(
        world.scene, ids, by_code.old.slates.codes, by_code.new.slates.codes,
        (by_code.old, by_code.new),
    )  # fmt: skip
    made = contents(
        [*rows, *more],
        comparisons,
        synthetic=synthetic,
        gates_failed=failed,
        selftest=selftest,
        opening_example=opens,
        sample=sample,
    )
    return replace(made, thresholds=used)


# --------------------------------------------------------------------------------------
# The scored run
# --------------------------------------------------------------------------------------

SCORED: Final = inputs.SCORED
"""What decides the numbers. A change to any of them makes the next report a new scored run."""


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


def recording_rows(settings: Settings) -> Rows:
    """Count the current plan's answers, including retries under their actual recorder."""
    from morning_read.cli import newest_prompt

    if not judge_plan.answered(settings):
        return []
    plan = judge_plan.load(settings)
    prompt = newest_prompt(settings, "judge_fit")
    store = RecordingStore(settings.fixtures)
    total: Counter[str] = Counter()
    planted: Counter[str] = Counter()
    graded: dict[tuple[str, str, int], str] = {}
    for one in plan.asked:
        key = fixture_key("judge_fit", prompt, plan.refs(one), one.replicate)
        found = store.find("judge_fit", key)
        who = "missing" if found is None else found.recorded_by
        total[who] += 1
        if one.group == PLANTED_GROUP:
            planted[who] += 1
        # As in repeat_agreement, "cannot tell" is an answer but has no numeric grade.
        if found is not None and found.response["grade"] is not None:
            graded[one.person_id, one.opening_id, one.replicate] = who

    if not total["codex-subagent"]:
        return []  # unchanged for earlier reports
    # Run history identifies the subagents. The legacy fixture's target_model is a target.
    labels = {
        "claude-code-subagent": ("opus", "Claude Opus 5.5 (medium)"),
        "codex-subagent": ("astra", "GPT-6.3 Astra (high)"),
        "missing": ("missing", "missing"),
    }
    if total.keys() - labels.keys():
        raise NotReady("the judge plan has an unrecognised recorder")
    rows = [
        m.count(
            f"judge.recordings.{scope}.{name}",
            counts[who],
            n=counts.total(),
            source="none",
            unit=f"{unit}, {label}",
            why="Every planned question counts once, including repeats.",
        )
        for scope, unit, counts in (
            ("all_questions", "All questions", total),
            ("planted_pairs", "Planted pairs", planted),
        )
        for who, (name, label) in labels.items()
    ]
    crossed = [
        who != graded[p, job, 0]
        for (p, job, repeat), who in graded.items()
        if repeat and (p, job, 0) in graded
    ]
    note = "Repeat agreement counts only pairs with two numeric grades."
    if total["claude-code-subagent"]:
        note += (
            " The shuffled run was interrupted. Astra subagents took over from Opus for remaining "
            "packs and retries. Pooling their answers does not show they are interchangeable. "
            "The correction assumes errors on planted pairs carry over to job slates with a "
            "different mix of recorders."
        )
    rows.append(
        m.count(
            "judge.recordings.cross_recorder",
            sum(crossed),
            n=len(crossed),
            source="none",
            unit="Graded repeats with different recorders",
            why=note,
        )
    )
    return rows


def evaluation(settings: Settings) -> Contents:
    """The report on the 120 evaluation people, from committed files. Whoever calls this for a
    new result owes a line in `evals/panel_use.jsonl`."""
    from evals import components

    kept = inputs.kept(settings.root)
    human = grades.load(settings)
    drawn = load_draw(settings) if human else None
    world = pipeline.load_world(settings, ("dev", "calibrate", "evaluate"))
    if kept is not None:
        world = replace(world, kept=kept.thresholds)
    made = build(
        world,
        "evaluate",
        corpus_kind=read_lock(settings).corpus_kind,
        judge=load_judge(settings),
        human=human,
        drawn=drawn,
        variants=load_variants(settings),
        others=[*components.rows(settings), *recording_rows(settings)],
        selftest=components.selftest(settings),
    )
    made = replace(made, input_hashes=inputs.hashes(settings.root, SCORED))
    return made if kept is None else after_removal(made, kept)


def after_removal(made: Contents, kept: inputs.Kept) -> Contents:
    """With the note for readers, and with what the next report needs to keep the same
    thresholds: those not used this time, and the state of the inputs before the removal."""
    note = m.count(
        REMOVED, len(kept.removed), unit="postings", source="none", why=AS_BEFORE_REMOVAL
    )
    return replace(
        made,
        metrics=tuple(sorted([*made.metrics, note], key=lambda r: (r.id, r.label_source))),
        thresholds={**kept.thresholds, **made.thresholds},
        input_hashes={
            **{
                name: value
                for name, value in (made.input_hashes or {}).items()
                if not inputs.listed(name, inputs.CORE)
            },
            **kept.input_hashes,
        },
    )


def with_uses(settings: Settings, made: Contents) -> Contents:
    """With the number of scorings on record. A scored run writes its own lines first."""
    from evals import components

    rows = [*made.metrics, components.evaluation_runs(settings)]
    return replace(made, metrics=tuple(sorted(rows, key=lambda r: (r.id, r.label_source))))


def load_draw(settings: Settings) -> Sample:
    """The draw that the stored grades belong to. It is never made again."""
    if not sample_path(settings).is_file():
        raise NotReady(
            "there are grades from people but no evals/label_sample.json to say what was drawn; "
            "restore that file from git"
        )
    return read_sample(settings)


def keep_sample(settings: Settings, made: Contents) -> str:
    """Store the draw for `mr labels export`, once, after a run that the judge has graded. A
    stored draw stays, whatever later runs would have drawn."""
    if made.sample is None:
        return "no sample for human grades: the judge has not graded, or may not be used"
    if made.sample.synthetic:
        raise SyntheticRefused("slots of made-up people are never given to a rater")
    path = sample_path(settings)
    if path.is_file() and read_sample(settings) != made.sample:
        return (
            f"{path} was drawn from earlier runs and stays as it is, because it records what was "
            "drawn. Slots that no longer fit the jobs sent now count as lost, never as good. "
            "See 'After a removal' in docs/HANDOVER.md"
        )
    if key_path(settings).exists() or grades.load(settings):
        return "the sample for human grades is already in use and stays as it is"
    return f"sample for human grades: {write_sample(settings, made.sample)}"


def uses(made: Contents) -> set[tuple[str, str]]:
    """Every published policy and label source, even when no Holm label was possible."""
    used = {(found.label_source, found.new) for found in made.comparisons}
    for row in made.metrics:
        if row.value is None or row.label_source in ("none", "simulation"):
            continue
        _, split, policy = row.id.rpartition(":")
        if row.id == "bad_morning_rate":
            used.add((row.label_source, NEW))
        elif split and policy in (NEW, *secondary.SECONDARY):
            used.add((row.label_source, policy))
    return used


def main(argv: Sequence[str] | None = None) -> int:
    from evals import report

    parser = argparse.ArgumentParser(description="Score the 120 evaluation people once more.")
    parser.add_argument("--reason", required=True, help="why these people are looked at again")
    parser.add_argument("--date", help="default: today, UTC")
    asked = parser.parse_args(argv)
    settings = load_settings()
    try:
        if not (settings.root / FROZEN).is_file():
            raise pipeline.NotFrozen(f"{FROZEN} does not exist yet")
        inputs.check(settings.root)
        commit = scored_commit(settings.root, SCORED)
        inputs.check_sample(settings.root)
        made = evaluation(settings)
    except (NotReady, Uncommitted, pipeline.NotFrozen, inputs.Refused) as error:
        print(f"not ready: {error}")
        return 1
    date = asked.date or dt.datetime.now(dt.UTC).date().isoformat()
    for source, policy in sorted(uses(made)):
        add_line(
            settings.root,
            PanelUse(date=date, commit=commit, policy=policy, label_source=source,
                     reason=asked.reason),
        )  # before anything is shown: whoever sees it has used the people  # fmt: skip
    made = with_uses(settings, made)
    report.write(settings, made)
    print(keep_sample(settings, made))
    print(report.targets(made))
    for name in made.gates_failed:
        print(f"GATE FAILED: {name}")
    return 1 if made.gates_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
