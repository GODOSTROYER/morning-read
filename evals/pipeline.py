"""From committed files to runs and comparisons. Everything that scores a policy starts here.

    world = load_world(settings, ("dev", "calibrate"))
    lam = calibrate(world, world.policies["base"])
    found = compare_policies(world, "base", "stretch-1y", people="dev")
    wide = load_wide(settings)
    planted = compare_policies(wide, "base", "base", transforms=fault, lam=lam)

A `World` holds people, openings, labels, the risk model and the policies. Labels are plain
arrays by source: `code` is always there, and `with_labels` adds `full`. The fixed comparison
gives both runs the old policy's threshold; `recalibrate_policies` gives each its own.

Evaluation people cannot be loaded before `evals/GATE_FROZEN.json` exists. After that, whoever
scores them adds the line to `evals/panel_use.jsonl` (`evals.panel_use`). Nothing here does.

    python -m evals.pipeline fit-risk      # writes policies/risk@1.json from dev people
    python -m evals.pipeline variances     # writes evals/measured_variances.json
"""

from __future__ import annotations

import argparse
import tempfile
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Final, Literal

import numpy as np
import yaml

from evals import invented
from evals.build_labels import CARDS, FROZEN, WIDE, code_labels
from evals.card_prefs import card_events, load_cards
from evals.reference_checks import RuleBreak, rule_breaks
from evals.score import LabelTable, Rules, label_all, postings
from morning_read import build_db, db, engine, gate, replay, risk
from morning_read.config import SEED, Settings, load_settings
from morning_read.model_client import write_file
from morning_read.mornings import mornings, pools
from morning_read.policies import load_policies, policy_hash
from morning_read.schemas import Policy, SealedCard
from morning_read.text import Cities
from morning_read.world import Corpus, Scene, make_corpus, panel_from_events

Split = db.Split
DEV: Final[tuple[Split, ...]] = ("dev",)
People = str | Iterable[str] | None
"""A split by name, some person ids, or None for everyone in the world."""
PolicyRef = str | Policy
"""A policy, or the id of a shipped one."""

RISK_MODEL: Final = Path("policies") / "risk@1.json"
VERDICT_RULE: Final = Path("evals") / "verdict_rule.yaml"
VARIANCES: Final = Path("evals") / "measured_variances.json"
MODEL_DECIMALS: Final = 10
"""The model file is rounded, so that the last bits of a matrix library do not change it."""


class NotFrozen(RuntimeError):
    """Evaluation people were asked for before the check was frozen."""


class _Choose:
    """The type of `CHOOSE`, because None already means "hold everything"."""

    def __repr__(self) -> str:
        return "CHOOSE"


CHOOSE: Final = _Choose()
"""Take the old policy's threshold from the calibration people of this world."""
Lam = float | None | _Choose


@dataclass(frozen=True, eq=False)
class World:
    """People, openings and labels to run policies on. Arrays follow the order of `scene`."""

    name: Literal["recorded", "wide", "invented"]
    scene: Scene
    splits: Mapping[str, tuple[str, ...]]
    """Person ids by split, in order. Empty for the wide panel, which has no splits."""
    cards: Mapping[str, SealedCard]
    """Sealed truth by person id. Never pass one to the package."""
    labels: Mapping[str, replay.Labels]
    """`[people, openings]` by source, in the codes of `replay` (`GOOD`, `BAD`, ...)."""
    plainly_bad: replay.Bools
    """`[people, openings]`: plain violations by code, which `full` labels build on."""
    model: risk.RiskModel
    policies: Mapping[str, Policy]
    rule: Mapping[str, Any]
    """The content of `evals/verdict_rule.yaml`."""
    cities: Cities
    kept: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    """Thresholds of `base` that a result used before a posting was removed (`evals.inputs.kept`),
    by label source. These are not chosen again."""
    _slates: dict[str, engine.Slates] = field(default_factory=dict)

    def policy(self, which: PolicyRef) -> Policy:
        """A shipped policy by id. A policy passes through."""
        return self.policies[which] if isinstance(which, str) else which

    def ids(self, people: People = None) -> tuple[str, ...]:
        """Person ids of a split, of a given list, or of everyone."""
        if people is None:
            return self.scene.panel.person_ids
        if isinstance(people, str):
            if people not in self.splits:
                raise ValueError(f"this world has no {people!r} people")
            return self.splits[people]
        return tuple(people)

    def with_labels(self, source: str, table: replay.Labels) -> World:
        """The same world with one more label source."""
        if table.shape != self.plainly_bad.shape:
            raise ValueError("labels must be [people, openings] of the whole world")
        return replace(self, labels={**self.labels, source: table})


# --------------------------------------------------------------------------------------
# Worlds
# --------------------------------------------------------------------------------------


def load_world(
    settings: Settings,
    splits: Collection[Split] = ("dev", "calibrate"),
    *,
    model: risk.RiskModel | None = None,
) -> World:
    """The recorded people of `splits` on the frozen corpus, with code labels.

    Everything is read from committed files through a database in a temporary folder, so an old
    `data/build` cannot matter. The risk model is the committed file. While there is none, it is
    fitted on dev people here.
    """
    if "evaluate" in splits and not (settings.root / FROZEN).is_file():
        raise NotFrozen(f"evaluation people stay closed until {FROZEN} is committed")
    if model is None:
        model = (
            load_risk_model(settings)
            if (settings.root / RISK_MODEL).is_file()
            else fresh_risk_model(settings)
        )
    return _recorded(settings, splits, model)


def _recorded(settings: Settings, splits: Collection[Split], model: risk.RiskModel) -> World:
    with tempfile.TemporaryDirectory() as folder:
        path = build_db.build(settings, Path(folder) / "world.sqlite", splits).path
        database = db.connect(path)
        try:
            people = db.load_people(database)
            corpus = db.load_corpus(database, settings.data)
            read_on = db.meta(database)["capture_date"]
        finally:
            database.dispose()
    cards = [card for card in load_cards(settings.root / CARDS) if card.person_id in people]
    scene = Scene(corpus, panel_from_events(people, [read_on] * len(corpus.dates)))
    return _world("recorded", settings, scene, cards, code_labels(settings, cards), model)


def load_wide(settings: Settings, world: World | None = None) -> World:
    """The 2,000 generated people, with preferences and labels straight from their cards.

    It has no calibration people, so give comparisons the threshold of `base` from `load_world`.
    `world` lends its corpus and risk model. Without it both are loaded.
    """
    world = world or load_world(settings)
    cards = load_cards(settings.root / WIDE)
    scene = _card_scene(world.scene.corpus, cards)
    return _world("wide", settings, scene, cards, code_labels(settings, cards), world.model)


def invented_world(
    settings: Settings,
    *,
    dev: int = 16,
    calibrate: int = 24,
    evaluate: int = 32,
    openings: int = 160,
    seed: int = 3,
) -> World:
    """A small world with invented people, employers and postings, for tests and rehearsals.

    Its reference fields are the truth. Its merged fields are the same with a few reading
    errors. The risk model is fitted on its own dev people. The real rule and policies apply.
    With the default seed `stretch-1y` changes a few jobs, so a rehearsal has something to show.
    """
    sizes = {"dev": dev, "calibrate": calibrate, "evaluate": evaluate}
    made = invented.make(settings, sizes, openings, seed)
    cities = Cities.load(settings.data / "cities.yaml")
    corpus = make_corpus(
        made.openings,
        made.merged,
        mornings(invented.CAPTURED),
        pools(made.openings, invented.CAPTURED),
        cities.resolve,
    )
    labels = label_all(
        made.cards, postings(made.openings, made.reference), Rules.load(settings.data)
    )
    scene = _card_scene(corpus, made.cards)
    unfitted = risk.RiskModel("risk@1", 0.0, *(((0.0,) * len(risk.FEATURES),) * 3))
    world = _world("invented", settings, scene, made.cards, labels, unfitted)
    return replace(world, model=fit_risk(world))


def _card_scene(corpus: Corpus, cards: Sequence[SealedCard]) -> Scene:
    first = corpus.dates[0]
    events = {card.person_id: card_events(card, first) for card in cards}
    return Scene(corpus, panel_from_events(events, corpus.dates))


def _world(
    name: Literal["recorded", "wide", "invented"],
    settings: Settings,
    scene: Scene,
    cards: Sequence[SealedCard],
    table: LabelTable,
    model: risk.RiskModel,
) -> World:
    of_split: dict[str, list[str]] = {}
    for card in cards:
        if card.split is not None:
            of_split.setdefault(card.split, []).append(card.person_id)
    code, plain = in_scene_order(scene, table)
    return World(
        name=name,
        scene=scene,
        splits={split: tuple(sorted(ids)) for split, ids in sorted(of_split.items())},
        cards={card.person_id: card for card in cards},
        labels={"code": code},
        plainly_bad=plain,
        model=model,
        policies=load_policies(settings.policies),
        rule=load_rule(settings),
        cities=Cities.load(settings.data / "cities.yaml"),
    )


def in_scene_order(scene: Scene, table: LabelTable) -> tuple[replay.Labels, replay.Bools]:
    """Code labels and plain violations as arrays that match the scene, for exactly its pairs."""
    people, openings = scene.panel.person_ids, scene.corpus.opening_ids
    if set(table.person_ids) != set(people) or set(table.opening_ids) != set(openings):
        raise ValueError("the labels are about other people or openings")
    row = {person_id: n for n, person_id in enumerate(table.person_ids)}
    column = {opening_id: n for n, opening_id in enumerate(table.opening_ids)}
    where = np.ix_([row[p] for p in people], [column[o] for o in openings])
    code = np.where(table.bad[where], replay.BAD, replay.GOOD).astype(np.int8)
    return code, np.asarray(table.plainly_bad[where], dtype=np.bool_)


def load_rule(settings: Settings) -> dict[str, Any]:
    """The verdict rule file."""
    rule: dict[str, Any] = yaml.safe_load((settings.root / VERDICT_RULE).read_text("utf-8"))
    return rule


# --------------------------------------------------------------------------------------
# The risk model
# --------------------------------------------------------------------------------------


def fit_risk(world: World, people: People = "dev") -> risk.RiskModel:
    """Fit on dev people with their code labels, rounded as it is stored."""
    scene, base = world.scene, world.policies["base"]
    rows = engine.training_set(scene, base, world.ids(people), seed=SEED)
    bad = world.labels["code"][
        scene.panel.indices(rows.person_ids),
        [scene.corpus.index_of[opening_id] for opening_id in rows.opening_ids],
    ]
    found = risk.fit(rows.features, bad == replay.BAD, base.risk_model)

    def short(values: Iterable[float]) -> tuple[float, ...]:
        return tuple(round(value, MODEL_DECIMALS) for value in values)

    return risk.RiskModel(
        found.name, round(found.intercept, MODEL_DECIMALS),
        short(found.weights), short(found.mean), short(found.scale),
    )  # fmt: skip


def fresh_risk_model(settings: Settings) -> risk.RiskModel:
    """The model that the committed files give now, whatever `policies/risk@1.json` holds."""
    unfitted = risk.RiskModel("risk@1", 0.0, *(((0.0,) * len(risk.FEATURES),) * 3))
    return fit_risk(_recorded(settings, DEV, unfitted))


def load_risk_model(settings: Settings) -> risk.RiskModel:
    """The committed model."""
    return risk.RiskModel.from_json((settings.root / RISK_MODEL).read_text("utf-8"))


# --------------------------------------------------------------------------------------
# Thresholds and runs
# --------------------------------------------------------------------------------------


def slates(
    world: World, policy: PolicyRef, transforms: engine.Transforms | None = None
) -> engine.Slates:
    """Every slate of the whole world. They never depend on a threshold. Those of a policy
    without transforms are kept and used again."""
    policy = world.policy(policy)
    if transforms is not None:
        return engine.run_slates(world.scene, policy, world.model, transforms)
    key = policy_hash(policy)
    if key not in world._slates:
        world._slates[key] = engine.run_slates(world.scene, policy, world.model)
    return world._slates[key]


def calibrate(
    world: World,
    policy: PolicyRef,
    transforms: engine.Transforms | None = None,
    *,
    label_source: str = "code",
    alpha: float | None = None,
    people: People = "calibrate",
) -> float | None:
    """λ for one policy: conformal risk control on the calibration people.

    `alpha` is the policy's own unless given. `cannot_tell` and unlabelled count as bad. None
    means that no threshold qualifies, so everything is held.
    """
    policy = world.policy(policy)
    alpha = policy.gate.alpha if alpha is None else alpha
    if policy.id == "base" and transforms is None and people == "calibrate":
        used: Mapping[str, float | None] = world.kept.get(label_source, {}).get("risk", {})
        if level(alpha) in used:
            return used[level(alpha)]
    offered = slates(world, policy, transforms)
    who = world.scene.panel.indices(world.ids(people))
    bad = offered.lookup(world.labels[label_source] != replay.GOOD, False)
    return gate.choose_lambda(offered.risks[who], bad[who], alpha)


def level(alpha: float) -> str:
    """The name of a stated risk among stored thresholds."""
    return f"{alpha:.2f}"


def run_policy(
    world: World,
    policy: PolicyRef,
    transforms: engine.Transforms | None = None,
    *,
    lam: Lam = CHOOSE,
    label_source: str = "code",
    seed: int = SEED,
) -> engine.Run:
    """One policy on everyone in the world, because a panel cap acts on everyone at once.

    Without `lam` the threshold is this policy's own, without the transforms.
    """
    if isinstance(lam, _Choose):
        lam = calibrate(world, policy, label_source=label_source)
    return engine.decide(slates(world, policy, transforms), lam, seed=seed)


# --------------------------------------------------------------------------------------
# Comparisons
# --------------------------------------------------------------------------------------


def breaks(world: World, run: engine.Run, people: People = None) -> list[RuleBreak]:
    """Every send to `people` that breaks a rule, by the fixed reference checker.

    It reads the stored fields of `world`, so what a planted change did to them does not count.
    """
    panel, corpus = world.scene.panel, world.scene.corpus
    who = panel.indices(world.ids(people))
    sent = []
    for row, morning, slot in np.argwhere(run.sent[who]).tolist():
        person = int(who[row])
        opening = int(run.slates.openings[person, morning, slot])
        state = panel.views[int(panel.view_of[person, morning])].readings[0]
        sent.append((state, corpus.openings[opening], corpus.fields[opening]))
    return rule_breaks(sent, world.cities)


def compare_runs(
    world: World,
    old: engine.Run,
    new: engine.Run,
    *,
    people: People = None,
    label_source: str = "code",
    verdict: bool = True,
    seed: int = SEED,
    draws: int | None = None,
) -> replay.Comparison:
    """Compare two runs of this world for `people`. `verdict=False` is for exploring."""
    chosen = world.ids(people)
    return replay.compare(
        old,
        new,
        world.labels[label_source],
        label_source=label_source,
        rule=world.rule if verdict else None,
        seed=seed,
        rule_breaks=len(breaks(world, new, chosen)),
        person_ids=chosen,
        draws=draws,
    )


def compare_policies(
    world: World,
    old: PolicyRef,
    new: PolicyRef,
    *,
    people: People = None,
    label_source: str = "code",
    transforms: engine.Transforms | None = None,
    lam: Lam = CHOOSE,
    verdict: bool = True,
    seed: int = SEED,
    draws: int | None = None,
) -> replay.Comparison:
    """The fixed comparison: both policies at the old policy's threshold.

    `transforms` plant a change in the new run only. For a planted change, `old` and `new` are
    both `base`. A world without calibration people needs `lam`.
    """
    if isinstance(lam, _Choose):
        lam = calibrate(world, old, label_source=label_source)
    before = run_policy(world, old, lam=lam, seed=seed)
    after = run_policy(world, new, transforms, lam=lam, seed=seed)
    return compare_runs(
        world,
        before,
        after,
        people=people,
        label_source=label_source,
        verdict=verdict,
        seed=seed,
        draws=draws,
    )


def recalibrate_policies(
    world: World,
    old: PolicyRef,
    new: PolicyRef,
    *,
    people: People = "evaluate",
    label_source: str = "code",
    transforms: engine.Transforms | None = None,
    seed: int = SEED,
    draws: int = 2000,
) -> replay.Recalibrated:
    """The recalibrated comparison: each policy at its own threshold. It never has a verdict."""
    return replay.recalibrated(
        slates(world, old),
        slates(world, new, transforms),
        world.labels[label_source],
        calibrate=world.ids("calibrate"),
        evaluate=world.ids(people),
        seed=seed,
        draws=draws,
    )


# --------------------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> None:
    """After a posting was removed after a scored run, the committed files stay as scored (audit 2
    finding 116), so only `--out` is written."""
    from evals.inputs import removed_after_scoring
    from evals.variances import measure, to_json

    parser = argparse.ArgumentParser(prog="python -m evals.pipeline")
    parser.add_argument("command", choices=["fit-risk", "variances"])
    parser.add_argument("--out", type=Path, help="write here instead of the committed path")
    given = parser.parse_args(argv)
    settings = load_settings()
    path = RISK_MODEL if given.command == "fit-risk" else VARIANCES
    out = given.out or settings.root / path
    protected = {(settings.root / name).resolve() for name in (RISK_MODEL, VARIANCES)}
    if out.resolve() in protected and removed_after_scoring(settings.root, removal_only=False):
        raise SystemExit(
            f"not written: {path.as_posix()} stays as scored, because a posting was removed "
            "after a scored run (audit 2 finding 116). Give --out to see a fresh fit."
        )
    if given.command == "fit-risk":
        text = fresh_risk_model(settings).to_json()
    else:
        text = to_json(measure(load_world(settings)))
    write_file(out, text)
    print(f"{out}\n{text}", end="")


if __name__ == "__main__":
    main()
