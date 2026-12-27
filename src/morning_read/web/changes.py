"""The result of one rule change, taken from the report, with the rows behind it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

import numpy as np

from morning_read.schemas import Comparison, LabelSource, SelfTestChange
from morning_read.web import words
from morning_read.web.demo import NEW, OLD, SECONDARY, SHIPPED, Demo, Ruled
from morning_read.web.evidence import ASSUMED
from morning_read.web.names import metric_title
from morning_read.web.report import (
    BY_CODE,
    NOT_YET,
    SOURCES,
    Figure,
    Number,
    Report,
    count,
    figure,
    find_comparison,
    find_metric,
    share,
)

TO_COME: Final = "To be judged by a model, until people grade"
P_HARM: Final = "P-value for harm"
P_WITHIN: Final = "P-value for harm within the margins"
ROWS: Final = "#gains-and-losses"
FIRST_SHOWN: Final = 8
SORTS: Final = {
    "size": "Biggest change",
    "bad": "Bad jobs",
    "good": "Good jobs",
    "name": "Name",
}


@dataclass(frozen=True)
class ChangedJob:
    opening_id: str
    title: str
    company: str
    morning: int | None
    added: bool | None
    """None when this copy cannot tell, because it has no model."""
    label: str | None


@dataclass(frozen=True)
class PersonRow:
    person_id: str
    name: str
    d_bad: Number
    d_good: Number
    jobs: tuple[ChangedJob, ...]
    source: str
    order: tuple[int, int]
    href: str
    """The morning on which the first changed job was sent."""


@dataclass(frozen=True)
class Group:
    key: str
    title: str
    first: tuple[PersonRow, ...]
    rest: tuple[PersonRow, ...]


@dataclass(frozen=True)
class Interval:
    """Where an effect lies on its line, in percent of the width."""

    figure: Figure
    title: str
    good_side: Literal["left", "right"]
    zero: float
    margin: float
    low: float
    high: float
    at: float
    without: tuple[tuple[str, Figure], ...]
    """The range of the effect when any one company, or any one morning, is left out."""


@dataclass(frozen=True)
class ChangeView:
    policy: str
    label_source: LabelSource
    other_source: LabelSource | None
    """The other way these jobs were scored, if the report has it."""
    other_result: str | None
    result: str
    meaning: str
    reason: str | None
    source: str
    margin_bad: Number | None
    margin_good: Number | None
    margin_bad_href: str
    margin_good_href: str
    coverage: Number | None
    effects: tuple[Interval, ...]
    recalibrated: tuple[tuple[str, Figure], ...]
    risk: tuple[tuple[str, Figure], ...]
    """What is said about the stated risk: bad mornings, bad jobs sent and places filled."""
    others: tuple[tuple[str, Figure], ...]
    groups: tuple[Group, ...]
    sort: str


JUDGED_FIRST: Final[tuple[LabelSource, ...]] = ("full", "code")


def judged(report: Report | None) -> bool:
    """Whether the model judge's result on the rule change is in the report."""
    return find_comparison(report, NEW, "full") is not None


def _comparison_href(report: Report | None, row: Comparison, metric: str, href: str) -> str:
    """When nobody changed jobs, link to the writer's metric instead of an empty list."""
    if row.people:
        return href
    found = find_metric(report, metric, row.label_source)
    return line_of(found[0].rpartition("/")[2]) if found else "/limits/figures"


def _fixed_effects(
    report: Report | None, at: str, row: Comparison, href: str
) -> tuple[tuple[str, Figure], ...]:
    effects = []
    for name, title in (("d_bad", "Bad jobs sent"), ("d_good", "Good jobs sent")):
        metric = getattr(row.fixed, name)
        target = _comparison_href(report, row, metric.id, href)
        effects.append((title, figure(f"{at}/fixed/{name}", metric, target, signed=True)))
    return tuple(effects)


def result(
    demo: Demo, sort: str, policy: str = NEW, wanted: str | None = None
) -> ChangeView | None:
    """One comparison with today's rule. None while the report has none.

    The judge's comparison is shown first where there is one, unless the other is `wanted`.
    """
    there = [one for s in JUDGED_FIRST if (one := find_comparison(demo.report, policy, s))]
    if not there:
        return None
    at, row = next((pair for pair in there if pair[1].label_source == wanted), there[0])
    source = row.label_source
    other = next((r for _, r in there if r.label_source != source), None)

    def fig(name: str, group: str = "fixed", href: str = ROWS, signed: bool = True) -> Figure:
        metric = getattr(getattr(row, group), name)
        target = _comparison_href(demo.report, row, metric.id, href)
        return figure(f"{at}/{group}/{name}", metric, target, signed=signed)

    def table(rule: str) -> str:
        """The rows of the mornings are counted as scored by code."""
        return f"/changes/mornings?rule={rule}" if source == "code" else ROWS

    def named(name: str, rule: str) -> Figure | None:
        found = find_metric(demo.report, metric_id(name, rule), source)
        if found is None:
            return None
        line = line_of(found[0].rpartition("/")[2])
        return figure(*found, table(rule) if source == "code" else line)

    def by_id(metric: str) -> Figure | None:
        return own_line(demo.report, metric, source)

    def without(effect: str) -> tuple[tuple[str, Figure], ...]:
        ranges = (
            (left_out, by_id(f"{effect}.without_one_{left_out}:{policy}"))
            for left_out in ("company", "morning")
        )
        return tuple((left_out, found) for left_out, found in ranges if found and found.low)

    this = words.RULES[policy][:1].lower() + words.RULES[policy][1:]
    reason = words.FIRED.get(row.rule_fired or "") or row.result_reason
    bad, good = row.margin_share_of_base.bad, row.margin_share_of_base.good
    meaning = words.VERDICT if row.role == "primary" else words.SECONDARY
    others = [
        ("Mornings with a bad job, today's rule", fig("bad_morning_old", href=table(OLD), signed=False)),
        (f"Mornings with a bad job, {this}", fig("bad_morning_new", href=table(policy), signed=False)),
        *(
            (f"{metric_title(name)}, {title}", named(name, rule))
            for name in ("bad_share_sent", "coverage", "empty_mornings")
            for rule, title in ((OLD, "today's rule"), (policy, this))
        ),
        ("Change in people with three empty mornings in a row", fig("d_empty3", href=table(policy))),
        (P_HARM, by_id(f"harm_p:{policy}")),
        (P_WITHIN, by_id(f"within_p:{policy}")),
    ]  # fmt: skip
    risk = [
        ("Mornings with a bad job", named("bad_morning_rate", OLD)),
        (metric_title("bad_share_sent"), named("bad_share_sent", OLD)),
        (metric_title("coverage"), named("coverage", OLD)),
    ]
    return ChangeView(
        policy=policy, label_source=source,
        other_source=other.label_source if other else None,
        other_result=other.result if other and policy == NEW else None,
        result=row.result, meaning=meaning.get(row.result, row.result), reason=reason,
        source=SOURCES[row.label_source],
        margin_bad=None if bad is None else share(f"{at}/margin_share_of_base/bad", bad),
        margin_good=None if good is None else share(f"{at}/margin_share_of_base/good", good),
        margin_bad_href=_comparison_href(demo.report, row, f"{OLD}.bad_sends_per_week", table(OLD)),
        margin_good_href=_comparison_href(demo.report, row, f"{OLD}.good_sends_per_week", table(OLD)),
        coverage=share(f"{at}/label_coverage", row.label_coverage) if row.people else None,
        effects=(
            _interval(fig("d_bad"), "Bad jobs sent", "left", words.MARGIN_BAD, without("d_bad")),
            _interval(fig("d_good"), "Good jobs sent", "right", words.MARGIN_GOOD, without("d_good")),
        ),
        recalibrated=(
            ("Bad jobs sent", fig("d_bad", "recalibrated")),
            ("Good jobs sent", fig("d_good", "recalibrated")),
        ),
        risk=tuple((title, found) for title, found in risk if found) if policy == NEW else (),
        others=tuple((title, found) for title, found in others if found is not None),
        groups=_groups(demo, at, row, sort, policy), sort=sort,
    )  # fmt: skip


@dataclass(frozen=True)
class Listed:
    """A secondary change in the list of them."""

    policy: str
    title: str
    means: str
    result: str | None
    source: str | None
    effects: tuple[tuple[str, Figure], ...]


def secondary(demo: Demo) -> tuple[Listed, ...]:
    rows = []
    for policy in SECONDARY:
        there = (find_comparison(demo.report, policy, source) for source in JUDGED_FIRST)
        found = next((one for one in there if one), None)
        effects: tuple[tuple[str, Figure], ...] = ()
        if found:
            at, row = found
            effects = _fixed_effects(demo.report, at, row, f"/changes/{policy}{ROWS}")
        rows.append(
            Listed(
                policy, words.RULES[policy], words.RULE_MEANS[policy],
                found[1].result if found else None,
                SOURCES[found[1].label_source] if found else None, effects,
            )
        )  # fmt: skip
    return tuple(rows)


def metric_id(name: str, policy: str) -> str:
    """Rows about today's rule carry the plain name. Others add the rule."""
    return name if policy == OLD else f"{name}:{policy}"


def rows_behind(metric: str, place: int, source: LabelSource) -> str:
    """Where a metric's rows are. Most have only their own line in the table of figures, and the
    rows of the mornings are counted as scored by code alone."""
    name, _, policy = metric.partition(":")
    if source == "code" and name in (
        "bad_morning_rate",
        "bad_share_sent",
        "coverage",
        "empty_mornings",
    ):
        return f"/changes/mornings?rule={policy if policy in SHIPPED else OLD}"
    return line_of(place)


def line_of(place: int | str) -> str:
    return f"/limits/figures#row-{place}"


def _interval(
    found: Figure, title: str, good_side: Literal["left", "right"], margin: float,
    without: tuple[tuple[str, Figure], ...],
) -> Interval:  # fmt: skip
    row = found.row
    points = [v for v in (row.value, row.low, row.high) if v is not None]
    reach = 1.15 * max([abs(margin), *map(abs, points)])

    def x(value: float | None) -> float:
        return round(50 + 50 * (value or 0.0) / reach, 2)

    return Interval(
        found, title, good_side, x(0), x(margin), x(row.low), x(row.high), x(row.value), without
    )


def _groups(demo: Demo, at: str, row: Comparison, sort: str, policy: str) -> tuple[Group, ...]:
    kinds: dict[str, list[PersonRow]] = {"worse": [], "better": [], "both": []}
    for place, person in enumerate(row.people):
        info = demo.people.get(person.person_id)
        here = f"{at}/people/{place}"
        jobs = tuple(
            _job(demo, person.person_id, o, policy, row.label_source) for o in person.changed
        )
        made = PersonRow(
            person.person_id,
            info.name if info else person.person_id,
            Number(f"{here}/d_bad", signed(person.d_bad)),
            Number(f"{here}/d_good", signed(person.d_good)),
            jobs,
            SOURCES[row.label_source],
            (person.d_bad, person.d_good),
            _morning_of(person.person_id, jobs, policy),
        )
        harm = person.d_bad > 0 or person.d_good < 0
        help_ = person.d_bad < 0 or person.d_good > 0
        kinds["both" if harm == help_ else "worse" if harm else "better"].append(made)

    def key(person: PersonRow) -> tuple[object, ...]:
        bad, good = person.order
        first = {"size": -abs(bad) - abs(good), "bad": -abs(bad), "good": -abs(good)}.get(sort, 0)
        return (first, person.name, person.person_id)

    titles = {"worse": "A worse morning", "better": "A better morning", "both": "Some of both"}
    return tuple(
        Group(name, titles[name], tuple(rows[:FIRST_SHOWN]), tuple(rows[FIRST_SHOWN:]))
        for name, found in kinds.items()
        for rows in [sorted(found, key=key)]
    )


def _morning_of(person_id: str, jobs: tuple[ChangedJob, ...], policy: str) -> str:
    for job in jobs:
        if job.morning is not None:
            rule = policy if job.added else OLD
            return f"/morning/{person_id}?day={job.morning}&rule={rule}"
    return f"/morning/{person_id}"


def signed(value: int) -> str:
    return f"{'\u2212' if value < 0 else '+' if value > 0 else ''}{abs(value)}"


def _job(
    demo: Demo, person_id: str, opening_id: str, policy: str, source: LabelSource
) -> ChangedJob:
    o = demo.corpus.index_of.get(opening_id)
    if o is None:
        return ChangedJob(opening_id, "A job no longer in this copy", "", None, None, None)
    job = demo.corpus.openings[o]
    old, new = demo.run_for(OLD, source), demo.run_for(policy, source)
    morning, added = None, None
    if old is not None and new is not None and person_id in demo.people:
        p = demo.scene.panel.index_of[person_id]
        before, after = int(old.first_sent[p, o]), int(new.first_sent[p, o])
        if (before < 0) != (after < 0):
            morning, added = max(before, after) + 1, after >= 0
    # The labels at hand are those by code.
    label = demo.labels.get((person_id, opening_id)) if source == "code" else None
    return ChangedJob(opening_id, job.title, job.company, morning, added, label)


# --------------------------------------------------------------------------------------
# The self-test and the four numbers
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SelfTestView:
    counts: tuple[tuple[str, Number, Number], ...]
    """What was counted, how many, and of how many."""
    changes: tuple[SelfTestChange, ...]


def selftest(report: Report | None) -> SelfTestView | None:
    found = report.selftest if report else None
    if found is None:
        return None

    def line(title: str, name: str, total: str) -> tuple[str, Number, Number]:
        return (
            title,
            count(f"/selftest/{name}", getattr(found, name)),
            count(f"/selftest/{total}", getattr(found, total)),
        )

    return SelfTestView(
        (
            line("Harmful changes caught because a rule was broken", "caught_by_rule", "n_harmful"),
            line("Harmful changes caught by statistics alone", "caught_by_statistics", "n_harmful"),
            line("Harmful changes wrongly let through", "harmful_shipped", "n_harmful"),
            line("Harmless changes wrongly blocked", "harmless_blocked", "n_harmless"),
        ),
        tuple(found.changes),
    )


@dataclass(frozen=True)
class Measured:
    """One of the four numbers. `figures` is empty while it has not been run."""

    number: int
    question: str
    source: str
    figures: tuple[tuple[str, Figure], ...]
    selftest: SelfTestView | None
    reason: str | None
    target: str
    conflict: str | None = None
    """What the page must say when the result contradicts the stated risk."""


PEOPLE: Final[tuple[tuple[LabelSource, str], ...]] = (
    ("human", "graded by people"),
    ("combined", "judged by a model and corrected with grades from people"),
)
"""EVAL_PLAN section 2.4: besides the judge's row, one from people alone and one combined."""


def _graded(
    report: Report | None, names: tuple[tuple[str, str], ...], *, signed: bool = False
) -> dict[LabelSource, tuple[tuple[str, Figure], ...]]:
    """The report's rows from people's grades that have a value. The writer puts the numbers
    drawn, returned and lost in each row's reason, which is shown beside it."""
    found: dict[LabelSource, tuple[tuple[str, Figure], ...]] = {}
    for source, said in PEOPLE:
        rows = tuple(
            (f"{title}, {said}", figure(at, row, line_of(at.rpartition("/")[2]), signed=signed))
            for name, title in names
            if (one := find_metric(report, name, source))
            for at, row in [one]
            if row.value is not None
        )
        if rows:
            found[source] = rows
    return found


def _sources(found: dict[LabelSource, tuple[tuple[str, Figure], ...]]) -> str:
    return ". ".join(SOURCES[source] for source, rows in found.items() if rows) or TO_COME


def conflict(report: Report | None) -> str | None:
    """EVAL_PLAN section 2.4: the combined 95% range for mornings with a bad job lies wholly above
    the stated 1 in 10."""
    found = find_metric(report, "bad_morning_rate", "combined")
    low = found[1].low if found else None
    if low is not None and low > words.STATED_LIMIT:
        return words.NOT_SUPPORTED
    judged = find_metric(report, "bad_morning_rate", "full")
    if judged is None:
        return None
    rate = judged[1]
    # The writer supplies the risk wording with its scope and coverage. Number 3
    # prints it directly, and /limits lists misses. Only a bare interval needs a note.
    if words.SCOPE in (rate.reason or "") or find_metric(report, "coverage", "full"):
        return None
    if rate.low is not None and rate.low > words.STATED_LIMIT:
        return words.JUDGE_NOT_SUPPORTED
    return None


def four_numbers(report: Report | None) -> tuple[Measured, ...]:
    """The numbers that test the claim, in the order of SPEC section 1."""
    simulated = tuple(
        (metric_title(name), found)
        for name in ("false_block", "false_ship_bad", "false_ship_good")
        if (found := own_line(report, name, "simulation"))
    )
    comparison = find_comparison(report, NEW, "full")
    full = find_metric(report, f"d_bad:{NEW}", "full")
    withheld = comparison is None and full is not None and full[1].status == "withheld"
    if withheld:
        comparison = find_comparison(report, NEW, "code")
    effects: tuple[tuple[str, Figure], ...] = ()
    if comparison is not None:
        at, row = comparison
        effects = _fixed_effects(report, at, row, f"/changes?source={row.label_source}{ROWS}")
    risk = own_line(report, "bad_morning_rate", "full")
    corrected = own_line(report, "bad_morning_rate.if_judge_errs", "full")
    observed = tuple(
        (title, found)
        for title, found in (
            ("Mornings with a bad job", risk),
            ("Allowing for the judge's mistakes", corrected),
        )
        if found and (found.value or (found is risk and found.row.status == "withheld"))
    )
    planted = selftest(report)
    third: dict[LabelSource, tuple[tuple[str, Figure], ...]] = {
        "full": observed,
        **_graded(report, (("bad_morning_rate", "Mornings with a bad job"),)),
    }
    fourth: dict[LabelSource, tuple[tuple[str, Figure], ...]] = {
        "code" if withheld else "full": effects,
        **_graded(
            report, ((f"d_bad:{NEW}", "Bad jobs sent"), (f"d_good:{NEW}", "Good jobs sent")),
            signed=True,
        ),
    }  # fmt: skip
    risk_rows = tuple(one for rows in third.values() for one in rows)
    effect_rows = tuple(one for rows in fourth.values() for one in rows)
    return (
        Measured(
            1, "Does the check catch changes planted to do harm?", BY_CODE, (), planted,
            None if planted else "No planted change has been put through the check yet.",
            "Target: at least 9 of 12 harmful changes blocked, none let through, and none of the "
            "6 harmless ones blocked.",
        ),
        Measured(
            2, "How often is its verdict wrong by chance?", ASSUMED,
            simulated, None, None if simulated else "Not in the report yet.",
            "Target: at most 7% of harmless changes blocked, and at most 5% shipped when the harm is "
            "exactly at one of two margins: 0.25 more bad jobs or 0.50 fewer good jobs per person "
            "each week. The third condition for shipping, on empty mornings, has no such target. "
            "The rates assume that every grade is correct.",
        ),
        Measured(
            3, "How many mornings contain a bad job?", _sources(third), risk_rows, None,
            None if risk_rows else _why_not(report, "bad_morning_rate"), words.STATED_RISK, conflict(report),
        ),
        Measured(
            4, "Does the looser rule help or hurt?",
            _sources(fourth), effect_rows, None,
            _why_not(report, f"d_bad:{NEW}") if withheld or not effect_rows else None,
            "No target: which way it goes is not known in advance.",
        ),
    )  # fmt: skip


def _why_not(report: Report | None, name: str) -> str:
    found = find_metric(report, name, "full")
    reason = found[1].reason if found else None
    known = reason if reason != NOT_YET else None
    return known or "The model judge has not graded any job yet."


def own_line(report: Report | None, name: str, source: LabelSource | None = None) -> Figure | None:
    found = find_metric(report, name, source)
    return figure(*found, line_of(found[0].rpartition("/")[2])) if found else None


# --------------------------------------------------------------------------------------
# The rows behind the counts: what each person was sent on each morning
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PersonWeek:
    person_id: str
    name: str
    sent: tuple[int, ...]
    bad: tuple[int, ...] | None
    """Of these, how many are bad as scored by code. None until the report has the comparison."""


def mornings(demo: Demo, rule: str) -> tuple[PersonWeek, ...] | None:
    """The 120 people tested, one line each. None while there is no model to rank with."""
    ruled: Ruled = demo.rule(rule)
    if ruled.run is None:
        return None
    # How these people's jobs were scored is published by the report, not before it.
    published = find_comparison(demo.report, NEW, "code") is not None
    ids, index = demo.corpus.opening_ids, demo.scene.panel.index_of
    lines = []
    for person in sorted(demo.people.values(), key=lambda p: p.person_id):
        if person.split != "evaluate":
            continue
        p = index[person.person_id]
        sent = ruled.run.sent[p]
        jobs = ruled.run.slates.openings[p]
        bad = [
            sum(
                demo.labels.get((person.person_id, ids[int(jobs[m, s])])) != "good"
                for s in np.flatnonzero(sent[m])
            )
            for m in range(len(sent))
        ]
        lines.append(
            PersonWeek(
                person.person_id, person.name, tuple(sent.sum(axis=1).tolist()),
                tuple(bad) if published else None,
            )
        )  # fmt: skip
    return tuple(lines)


def all_figures(report: Report | None) -> list[Figure]:
    """Every row of the report's table of metrics."""
    return [
        figure(f"/metrics/{place}", row, rows_behind(row.id, place, row.label_source))
        for place, row in enumerate(report.metrics if report else [])
    ]
