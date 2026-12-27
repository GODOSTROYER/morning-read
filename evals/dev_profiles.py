"""Fixed ranking on a separate draw of synthetic profiles, scored only by code."""

from __future__ import annotations

import json
from itertools import product
from pathlib import Path
from typing import Any

import numpy as np

from evals import build_labels, dev_compare, dev_preview, dev_rank, make_people, pipeline
from morning_read.config import Settings, load_settings
from morning_read.hashing import hash_json, number
from morning_read.model_client import write_file
from morning_read.schemas import Policy, SealedCard

SOURCE = "ee26a26e3d7e20103c7ac375f000850012c9e83a"
SEED = number("fresh-profiles", SOURCE)
SIZE = 1000
STUDY = Path("experiments/fresh-profiles")


def draw(settings: Settings, size: int, seed: int) -> tuple[list[SealedCard], list[str]]:
    """These w numbers are local indices. No original wide card is loaded or joined."""
    tables = make_people.load_tables(settings)
    companies = make_people.load_companies(settings)
    names = [f"{a} {b}" for a, b in product(tables["names"]["first"], tables["names"]["last"])]
    make_people.stream(seed, "names").shuffle(names)
    cells = make_people.cells(tables, {None: size})
    make_people.stream(seed, "wide").shuffle(cells)
    cards = [
        make_people.draw_card(seed, f"w{i:04d}", cell, names[i - 1], tables, companies)
        for i, cell in enumerate(cells, 1)
    ]
    return cards, [cell[2] for cell in cells]


def independent(policy: Policy) -> None:
    if policy.exposure.panel_cap_per_opening is not None:
        raise ValueError("a panel cap couples outcomes across people")


def paired(delta: np.ndarray, days: int, groups: list[tuple[str, str]]) -> dict[str, Any]:
    """Resample whole weeks within each of the generator's fixed design cells."""
    if delta.shape != (len(groups),) or not groups or days < 1:
        raise ValueError("need one weekly change and design cell per person")
    rng = np.random.default_rng(SEED)
    sums = np.zeros(10000)
    for group in sorted(set(groups)):
        changes = delta[[cell == group for cell in groups]]
        sums += rng.choice(changes, (len(sums), len(changes))).sum(axis=1)
    low, high = np.quantile(sums / (len(delta) * days), [0.025, 0.975])
    return {
        "difference": float(delta.mean() / days),
        "lower": float(low),
        "upper": float(high),
        "better": int((delta > 0).sum()),
        "worse": int((delta < 0).sum()),
        "tied": int((delta == 0).sum()),
    }


def summarize(
    a: np.ndarray,
    b: np.ndarray,
    bad: np.ndarray,
    hard: np.ndarray,
    bands: list[str],
    families: list[str] | None = None,
) -> dict[str, Any]:
    """Compare only the first positions. Every other job must still be there."""
    if (
        a.shape != b.shape
        or a.ndim != 3
        or a.shape[2] != 3
        or not all(np.issubdtype(x.dtype, np.signedinteger) for x in (a, b))
        or bad.ndim != 2
        or bad.shape != hard.shape
        or bad.dtype != bool
        or hard.dtype != bool
        or len(bands) != len(a)
        or len(bad) != len(a)
        or np.any(hard & ~bad)
        or np.any((a < -1) | (a >= bad.shape[1]))
        or not np.array_equal(a < 0, b < 0)
    ):
        raise ValueError("incompatible slots, labels or groups")
    ordered = np.sort(a)
    if not np.array_equal(ordered, np.sort(b)) or np.any(
        (np.diff(ordered, axis=2) == 0) & (ordered[:, :, :-1] >= 0)
    ):
        raise ValueError("every opening must appear once in the same morning")
    all_slots = [dev_compare.counts(x, bad, 3, plain=hard) for x in (a, b)]
    if any(not np.array_equal(values, all_slots[1][k]) for k, values in all_slots[0].items()):
        raise ValueError("whole-slate counts changed")
    i, d = np.nonzero(a[:, :, 0] >= 0)

    def hit(x: np.ndarray) -> np.ndarray:
        result = np.zeros(a.shape[:2], dtype=bool)
        result[i, d] = ~bad[i, x[i, d, 0]]
        return result

    old, new = hit(a), hit(b)
    delta = new.sum(axis=1) - old.sum(axis=1)
    groups = list(zip(["all"] * len(a) if families is None else families, bands, strict=True))

    def totals(mask: np.ndarray) -> dict[str, Any]:
        return {"mornings": old[mask].size, "good": [int(x[mask].sum()) for x in (old, new)]}

    return {
        **totals(np.ones(len(bands), dtype=bool)),
        "people": len(a),
        "empty": int((a[:, :, 0] < 0).sum()),
        "changed": int((a[:, :, 0] != b[:, :, 0]).sum()),
        "gained": int((new & ~old).sum()),
        "lost": int((old & ~new).sum()),
        "plain": [int(hard[i, x[i, d, 0]].sum()) for x in (a, b)],
        "all_good": int(all_slots[0]["good"].sum()),
        "change": paired(delta, a.shape[1], groups),
        "bands": {key: totals(np.asarray(bands) == key) for key in dict.fromkeys(bands)},
    }


def report(settings: Settings) -> dict[str, Any]:
    cards, bands = draw(settings, SIZE, SEED)
    fitting = dev_rank.load(settings, "fit")
    independent(fitting.base)
    ids = fitting.scene.panel.person_ids
    model = dev_rank.fit(fitting, dev_rank.labels(settings, fitting).bad, ids)
    scene = pipeline._card_scene(fitting.scene.corpus, cards)
    slates = dev_rank.predict(scene, fitting.base, model, "baseline")
    before = slates.openings.copy()
    after = dev_preview.order(slates)
    labels = build_labels.code_labels(settings, cards)
    if (
        tuple(c.person_id for c in cards) != scene.panel.person_ids
        or labels.person_ids != scene.panel.person_ids
        or labels.opening_ids != scene.corpus.opening_ids
        or not np.array_equal(before, slates.openings)
    ):
        raise ValueError("labels misaligned or original ordering overwritten")
    return {
        "source": "code with exact preferences",
        "inputs": {
            "seed": SEED,
            "base_commit": SOURCE,
            "training": fitting.scene.panel.input_hash,
            "corpus": scene.corpus.input_hash,
            "draw": hash_json([c.row() for c in cards]),
            "original": hash_json(before.tolist()),
            "reordered": hash_json(after.tolist()),
        },
        **summarize(
            before, after, labels.bad, labels.plainly_bad, bands, [c.role_family for c in cards]
        ),
    }


def render(row: dict[str, Any]) -> str:
    diff = row["change"]
    interpretation = "Inconclusive"
    if diff["lower"] > 0:
        interpretation = "More useful first choices by code"
    elif diff["upper"] < 0:
        interpretation = "Fewer useful first choices by code"
    n = row["mornings"]
    x, y = row["good"]
    change = f"{diff['difference'] * 100:+.2f} pp [{diff['lower'] * 100:+.2f}, {diff['upper'] * 100:+.2f}]"
    lines = [
        "# Does a different order help on fresh profiles?",
        "",
        f"**{interpretation}.** The original ordering placed a useful job first on **{x}/{n}** mornings. "
        f"Adding the search and skill ranks gave **{y}/{n}**. The change was **{change}**.",
        "",
        f"This test used {row['people']:,} newly generated profiles, with their exact preferences. "
        "The baseline was fitted to code labels. The earlier comparison used model judgements on conversations. "
        "This check measures a different outcome. Neither tells us what a human would choose.",
        "",
        f"Of {row['changed']} mornings with a different first choice, {row['gained']} gained a useful first job "
        f"and {row['lost']} lost one. Over the week, {diff['better']} profiles improved, {diff['worse']} declined "
        f"and {diff['tied']} tied. Both orders had {row['empty']} empty mornings.",
        "",
        f"First choices marked plainly bad by code went from {row['plain'][0]} to {row['plain'][1]}. "
        "That means a stated contradiction or falling more than a year short of every experience alternative. "
        f"Both orders contained the same {row['all_good']} useful choices across all positions. "
        "No job was added or removed. The send decision and the shuffled display were outside this test.",
        "",
        "| Experience in years | Original | Reordered | Change |",
        "|---|---:|---:|---:|",
    ]
    order = ["0-2", "3-6", "7-12", "13+"]
    for band, part in sorted(
        row["bands"].items(), key=lambda x: order.index(x[0]) if x[0] in order else len(order)
    ):
        a, b = part["good"]
        m = part["mornings"]
        lines.append(f"| {band} | {a}/{m} | {b}/{m} | {(b - a) * 100 / m:+.2f} pp |")
    lines.extend(
        [
            "",
            "The change is in percentage points (pp) per scheduled morning. Empty first places receive zero credit. "
            "The overall 95% interval resamples paired person-weeks within each role family and experience band. The band rows describe this draw only. "
            "Openings and dates were fixed. The interval leaves uncertainty about new employers and later dates unmeasured.",
            "",
            "[Plan and replay command](README.md) · [Report](reports/report.json) · [Earlier model comparisons](../dev-fit/RESULTS.md)",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    settings = load_settings()
    folder = settings.root / STUDY
    path = folder / "reports/report.json"
    write_file(path, json.dumps(report(settings), sort_keys=True, indent=2, allow_nan=False) + "\n")
    text = render(json.loads(path.read_text("utf-8")))
    write_file(folder / "RESULTS.md", text)
    print(text)


if __name__ == "__main__":
    main()
