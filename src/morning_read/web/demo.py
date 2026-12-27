"""What the pages look at: the stored corpus and people, and each rule run over them once.

Everything is worked out when the app starts, from the database, the policies and the committed
model. A request only looks things up.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Final, Literal

import sqlalchemy as sa

from morning_read import db, engine
from morning_read.checks import Codes
from morning_read.config import SEED, Settings
from morning_read.engine import Run
from morning_read.exposure import Bools, Floats
from morning_read.fields.rules import RulesReader
from morning_read.gate import choose_lambda
from morning_read.hashing import hash_json
from morning_read.mornings import refetch_status
from morning_read.policies import load_policies, policy_hash
from morning_read.prefs.state import Preferences, PrefState, current_state
from morning_read.replay import GOOD, label_table
from morning_read.risk import RiskModel
from morning_read.schemas import CheckName, DecisionEvent, LabelSource, Policy, PrefEvent
from morning_read.web import evidence, example
from morning_read.web.report import OpeningExample, Report, find_metric, load_report
from morning_read.world import Corpus, Scene, panel_from_events

OLD: Final = "base"
NEW: Final = "stretch-1y"
SECONDARY: Final = ("stretch-1y-opt-in", "pay-unstated-holds", "panel-cap-12")
"""The three other changes. Their results never carry a verdict."""
SHIPPED: Final = (OLD, NEW, *SECONDARY)
NO_MODEL: Final = (
    "The ranking model or the labels that set its risk limit are not in this copy yet, so no list "
    "of jobs can be worked out. What follows needs neither."
)

Labels = Mapping[tuple[str, str], str]


@dataclass(frozen=True)
class PersonInfo:
    person_id: str
    name: str
    split: Literal["dev", "calibrate", "evaluate"]


@dataclass(frozen=True, eq=False)
class Ruled:
    """One policy over some people. `run` is None while there is no model to rank with."""

    policy: Policy
    codes: Mapping[CheckName, Codes]
    run: Run | None


@dataclass(frozen=True, eq=False)
class Week:
    """One person's five mornings under each rule."""

    person: PersonInfo
    state: PrefState
    prefs: Mapping[str, PrefEvent]
    """The person's preference events by id, for quotes."""
    scene: Scene
    row: int
    """The person's place in `scene.panel`."""
    ruled: Mapping[str, Ruled]
    """The two rules of the primary comparison, and one more if it was asked for."""
    events: Mapping[str, Mapping[tuple[int, str], DecisionEvent]]
    """By policy, then by morning (1 to 5) and opening."""


@dataclass(eq=False)
class Demo:
    corpus: Corpus
    stored: Mapping[str, tuple[PrefEvent, ...]]
    people: Mapping[str, PersonInfo]
    capture_date: str
    corpus_kind: str
    policies: Mapping[str, Policy]
    model: RiskModel | None = None
    report: Report | None = None
    labels: Labels = field(default_factory=dict)
    """`good`, `bad` or `cannot_tell` as scored by code, by person and opening."""
    judged: frozenset[tuple[str, str]] = field(default_factory=frozenset, kw_only=True)
    """Pairs with a recorded answer from the judge, including `cannot_tell`."""
    evidence: evidence.Files = field(default_factory=dict)
    """Published measurements that are not in the report."""
    sightings: Mapping[str, str] = field(default_factory=dict)
    """By opening, what the last `mr refetch` found: `live`, `gone` or `changed`."""
    reader: RulesReader = field(kw_only=True)
    """Reads what a visitor pastes. Its table of cities also serves typed messages."""
    messages: Mapping[str, db.MessageAnswer] = field(default_factory=dict, kw_only=True)
    """Example messages that a model read in advance, by `db.message_key`."""
    _weeks: dict[tuple[str, str], Week] = field(default_factory=dict)
    _others: dict[str, Ruled] = field(default_factory=dict)
    _graded: dict[tuple[str, str], Run | None] = field(default_factory=dict)
    """By rule and label source, the runs with the limit that those grades set."""
    _limits: dict[float, float | None] = field(default_factory=dict)

    @cached_property
    def preferences(self) -> Preferences:
        return Preferences(self.stored)

    @cached_property
    def scene(self) -> Scene:
        dates = [self.capture_date] * len(self.corpus.dates)
        return Scene(self.corpus, panel_from_events(self.stored, dates))

    @cached_property
    def ruled(self) -> dict[str, Ruled]:
        return {name: self._rule(self.scene, self.policies[name]) for name in (OLD, NEW)}

    def _rule(self, scene: Scene, policy: Policy) -> Ruled:
        run = None
        if self.model is not None and self.labels:
            run = engine.run(scene, policy, self.model, self.limit, seed=SEED)
        return Ruled(policy, scene.check_codes(policy), run)

    def rule(self, name: str) -> Ruled:
        """One published rule over everybody. The secondary ones are run when first asked for."""
        if name in self.ruled:
            return self.ruled[name]
        if name not in self._others:
            self._others[name] = self._rule(self.scene, self.policies[name])
        return self._others[name]

    def run_for(self, name: str, source: LabelSource) -> Run | None:
        """The run behind a comparison: with the risk limit that its own grades set, which the
        report carries. None if this copy cannot tell."""
        if source == "code" or self.model is None:
            return self.rule(name).run
        key = (name, source)
        if key not in self._graded:
            found = find_metric(self.report, f"{OLD}.threshold", source)
            limit = found[1].value if found else None
            self._graded[key] = (
                None
                if limit is None
                else engine.run(self.scene, self.policies[name], self.model, limit, seed=SEED)
            )
        return self._graded[key]

    @cached_property
    def limit(self) -> float | None:
        """The highest risk that may be sent, for every published rule: today's rule sets it on the
        calibration people, as the fixed comparison does (EVAL_PLAN 5.3). None sends nothing."""
        return self.limit_at(self.policies[OLD].gate.alpha)

    def limit_at(self, stated_risk: float) -> float | None:
        """The limit that today's rule would get for another stated risk."""
        if self.model is None or not self.labels:
            raise ValueError("a risk limit needs the ranking model and labels")
        if self.report:
            # A removal must not change a scored threshold. A stored null holds every job.
            level = f"{stated_risk:.2f}"
            earlier = self.report.selftest.scored if self.report.selftest else None
            for scored in (self.report.scored, earlier):
                used = scored.thresholds.get("code") if scored else None
                if used and level in used.risk:
                    return used.risk[level]
        if stated_risk not in self._limits:
            offered, bad = self._offered
            self._limits[stated_risk] = choose_lambda(offered, bad, stated_risk)
        return self._limits[stated_risk]

    @cached_property
    def _offered(self) -> tuple[Floats, Bools]:
        """The risk of what today's rule offers the calibration people, and whether it is bad."""
        assert self.model is not None
        offered = engine.run_slates(self.scene, self.policies[OLD], self.model)
        bad = offered.lookup(label_table(self.scene, self.labels) != GOOD, False)
        people = [p.person_id for p in self.people.values() if p.split == "calibrate"]
        who = self.scene.panel.indices(sorted(people))
        return offered.risks[who], bad[who]

    @cached_property
    def opening_example(self) -> OpeningExample | None:
        """The recorded choice. Made here by the same rule if there is none or its job is gone."""
        given = self.report.opening_example if self.report else None
        if (
            given
            and given.person_id in self.people
            and given.opening_id in self.corpus.index_of
            and not example.moved_on(self.sightings, given.opening_id)
        ):
            return given
        tested = [p.person_id for p in self.people.values() if p.split == "evaluate"]
        old, new = self.ruled[OLD], self.ruled[NEW]
        runs = (old.run, new.run) if old.run and new.run else None
        return example.choose(self.scene, tested, old.codes, new.codes, runs, self.sightings)

    @cached_property
    def build_hash(self) -> str:
        """Changes when anything a page is made from changes."""
        parts = [
            self.corpus.input_hash, self.scene.panel.input_hash,
            self.model.to_json() if self.model else None,
            self.limit if self.model and self.labels else None,
            {name: policy_hash(policy) for name, policy in sorted(self.policies.items())},
            self.report.model_dump(mode="json") if self.report else None, self.evidence,
            dict(self.sightings), sorted(self.judged),
        ]  # fmt: skip
        return hash_json(parts).removeprefix("sha256:")[:16]

    def week(self, person_id: str, rule: str = NEW) -> Week:
        """Someone's week as stored. Kept after the first request. `rule` is a published rule that
        the week must cover beside today's and the looser one."""
        key = (person_id, "" if rule in self.ruled else rule)
        if key not in self._weeks:
            ruled = self.ruled if rule in self.ruled else {**self.ruled, rule: self.rule(rule)}
            events = self.preferences.events(person_id)
            self._weeks[key] = self._week(person_id, events, self.scene, ruled)
        return self._weeks[key]

    def week_from(
        self, person_id: str, events: Sequence[PrefEvent], corpus: Corpus | None = None
    ) -> Week:
        """The same week with other preference events, or with other jobs. Worked out for this
        person alone and kept by nobody but the caller."""
        dates = [self.capture_date] * len(self.corpus.dates)
        panel = panel_from_events({person_id: events}, dates)
        scene = self.scene.with_panel(panel) if corpus is None else Scene(corpus, panel)
        ruled = {name: self._rule(scene, self.policies[name]) for name in (OLD, NEW)}
        return self._week(person_id, events, scene, ruled)

    def _week(
        self,
        person_id: str,
        events: Sequence[PrefEvent],
        scene: Scene,
        ruled: Mapping[str, Ruled],
    ) -> Week:
        return Week(
            self.people[person_id],
            current_state(events, person_id, self.capture_date),
            {event.event_id: event for event in events},
            scene,
            scene.panel.index_of[person_id],
            ruled,
            {
                name: {
                    (row.morning, row.opening_id): row
                    for row in engine.ledger(r.run, "code", lambda _: None, [person_id]).events
                }
                if r.run
                else {}
                for name, r in ruled.items()
            },
        )

    def warm(self) -> None:
        """Do the slow work before the first visitor."""
        _ = self.ruled, self.opening_example, self.build_hash


def load(settings: Settings, database: Path | None = None) -> Demo:
    path = database or settings.database
    if not path.is_file():
        raise ValueError(f"{path} does not exist yet; run `mr build-db` first")
    connection = db.connect(path)
    try:
        about = db.meta(connection)
        with connection.connect() as rows:
            people = {
                row["person_id"]: PersonInfo(row["person_id"], row["display_name"], row["split"])
                for row in rows.execute(sa.select(db.PERSON)).mappings()
            }
        corpus = db.load_corpus(connection, settings.data)
        stored = db.load_people(connection)
        labels = db.load_labels(connection, "code")
        judged = frozenset(db.load_labels(connection, "judge"))
        recorded = [db.find_message(connection, text) for text in db.example_messages(connection)]
    finally:
        connection.dispose()
    policies = load_policies(settings.policies)
    model_file = settings.policies / f"{policies[OLD].risk_model}.json"
    return Demo(
        corpus, stored, people, about["capture_date"], about["corpus_kind"], policies,
        RiskModel.from_json(model_file.read_text("utf-8")) if model_file.is_file() else None,
        load_report(settings.reports / "report.json"),
        labels, evidence.load(settings.reports), refetch_status(settings.data),
        reader=RulesReader.load(settings.data), judged=judged,
        messages={db.message_key(found.text): found for found in recorded if found},
    )  # fmt: skip
