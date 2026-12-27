"""The stress test itself: calibration first, then the stop rule, then the test block."""

from __future__ import annotations

import datetime as dt
import json
import math
from collections.abc import Callable, Sequence
from pathlib import Path
from statistics import NormalDist
from typing import Any

import numpy as np

from morning_read.stats import (
    Effect,
    Floats,
    Ints,
    bootstrap_people,
    bootstrap_ratio,
    resample_counts,
    risk_control_index,
)

from .features import FEATURES, JOB_RATE, POLICIES, Policies, Scored, feature_table
from .rows import Process, load, split

SHARES = (10, 30, 50, 100)
DECIDING_SHARE = 30
"""The stop rule and the detectable difference look at the interview rate at this % sent."""
LIMIT = 0.25
"""At most this share of a job's processes sent with no interview recorded, averaged over jobs."""
GRID = np.linspace(0.0, 1.0, 201)
POWER = 0.80
DRAWS = 2000

NOTICE = """\
JTH dataset: licence notice
- Licence: CC BY-NC 4.0. The files are not part of this project and are never downloaded by it.
- The dataset's own terms: non-commercial research and teaching only, and no attempt to
  re-identify people or companies.
- MR_ACCEPT_JTH_NC=1 records that you acknowledge these terms. It is not permission.
- Results may not be used in a job application without the authors' written agreement, and then
  only in a separate research repository. Never commit the data or anything derived from it."""

CAVEATS = """\
This is a stress test, never a guarantee: the process drifts over time.
A missing interview may be a withdrawal or an unrecorded event, not a company's no.
Skills are taken as they stand in the file; the file may have been edited after the sent date."""


def labels(rows: Sequence[Process]) -> Floats:
    return np.array([row.interviewed for row in rows], dtype=np.float64)


def places(order: Floats, percent: int) -> Floats:
    """How much of each row is sent when the top ``percent`` is. Ties share what is left."""
    count = -(-percent * len(order) // 100)
    cut = np.sort(order)[::-1][count - 1]
    above, level = order > cut, order == cut
    return np.asarray(above + level * (count - above.sum()) / level.sum(), dtype=np.float64)


def _job_index(rows: Sequence[Process]) -> Ints:
    names = {job: i for i, job in enumerate(sorted({row.job for row in rows}))}
    return np.array([names[row.job] for row in rows], dtype=np.int64)


def limit_losses(chance: Floats, y: Floats, job: Ints) -> Floats:
    """``[jobs, grid]``: share of a job's processes sent without an interview, strict to loose."""
    sent = (1.0 - chance)[:, None] <= GRID[None, :] + 1e-12
    lost = sent * (1.0 - y)[:, None]
    sums = np.zeros((job.max() + 1, len(GRID)))
    np.add.at(sums, job, lost)
    return np.asarray(sums / np.bincount(job)[:, None], dtype=np.float64)


def _shown(effect: Effect) -> dict[str, float]:
    low, high = effect.interval()
    return {"estimate": effect.estimate, "low": low, "high": high}


def measure(
    rows: Sequence[Process], scored: dict[str, Scored], draws: int, seed: int
) -> dict[str, dict[str, Any]]:
    """Interview rate at each share sent and Brier score. Intervals resample jobs.

    The rows sent are chosen once; a resample does not choose them again.
    """
    y, job = labels(rows), _job_index(rows)
    jobs = int(job.max()) + 1
    picks = resample_counts(jobs, draws, seed)

    def ratio(top: Floats, bottom: Floats) -> dict[str, float]:
        tops = np.bincount(job, weights=top, minlength=jobs)
        bottoms = np.bincount(job, weights=bottom, minlength=jobs)
        return _shown(bootstrap_ratio(tops, bottoms, picks))

    found: dict[str, dict[str, Any]] = {}
    for name, policy in scored.items():
        sent = {share: places(policy.order, share) for share in SHARES}
        found[name] = {
            "interview_rate": {str(s): ratio(w * y, w) for s, w in sent.items()},
            "brier": ratio((policy.chance - y) ** 2, np.ones(len(y))),
        }
    return found


def past_rate_wins(calibration: dict[str, dict[str, Any]]) -> bool:
    """No policy has a higher interview rate at 30% sent. A tie goes to the simpler past rate."""
    rates = {
        name: found["interview_rate"][str(DECIDING_SHARE)]["estimate"]
        for name, found in calibration.items()
    }
    return bool(rates[JOB_RATE] >= max(rates.values()) - 1e-12)


def same_job_correlation(rows: Sequence[Process]) -> float:
    """How alike outcomes of one job are (one-way ANOVA), in [0, 1]. 1 if it cannot be told."""
    y, job = labels(rows), _job_index(rows)
    sizes = np.bincount(job).astype(np.float64)
    n, k = len(y), len(sizes)
    if k < 2 or n == k:
        return 1.0
    means = np.bincount(job, weights=y) / sizes
    between = float(np.sum(sizes * (means - y.mean()) ** 2)) / (k - 1)
    within = float(np.sum((y - means[job]) ** 2)) / (n - k)
    typical = (n - float(np.sum(sizes**2)) / n) / (k - 1)
    total = between + (typical - 1) * within
    return min(1.0, max(0.0, (between - within) / total)) if total > 0 else 1.0


def detectable_difference(earlier: Sequence[Process], test: Sequence[Process]) -> float:
    """Smallest gap between two policies' interview rates at 30% sent found 4 times in 5.

    It reads outcomes of earlier blocks only; of the test block, only how many rows each job
    has. It treats the two groups of sent rows as separate, which errs on the large side.
    """
    y = labels(earlier)
    rate = (float(y.sum()) + 1) / (len(y) + 2)
    sizes = np.bincount(_job_index(test)).astype(np.float64)
    typical = float(np.sum(sizes**2) / np.sum(sizes))
    clustering = 1 + (typical - 1) * same_job_correlation(earlier)
    sent = -(-DECIDING_SHARE * len(test) // 100)
    z = NormalDist().inv_cdf(0.975) + NormalDist().inv_cdf(POWER)
    return min(1.0, z * math.sqrt(2 * rate * (1 - rate) * clustering / sent))


def _table(found: dict[str, dict[str, Any]]) -> list[str]:
    def cell(value: dict[str, float]) -> str:
        return f"{value['estimate']:.3f} [{value['low']:.3f}, {value['high']:.3f}]"

    lines = [f"  {'':20}" + "".join(f"{f'{s}% sent':>23}" for s in SHARES) + f"{'Brier':>23}"]
    for name, row in found.items():
        cells = [*row["interview_rate"].values(), row["brier"]]
        lines.append(f"  {name:20}" + "".join(f"{cell(value):>23}" for value in cells))
    return lines


def _private(out: Path) -> Path:
    out = out.resolve()
    if out.parts[-2:] != ("reports", "private"):
        raise ValueError(f"results go only to reports/private/, not {out}")
    return out


def run(
    data: Path,
    out: Path,
    seed: int,
    say: Callable[[str], None],
    as_of: dt.date | None = None,
    draws: int = DRAWS,
) -> dict[str, Any]:
    """Run the stress test. ``out`` must be a ``reports/private`` folder."""
    out = _private(out)
    said: list[str] = []

    def tell(text: str) -> None:
        said.append(text)
        say(text)

    loaded = load(data, {name for f in FEATURES for name in f.columns}, as_of)
    blocks = split(loaded.processes)
    everything = loaded.processes
    counts = {
        "rows in the file": loaded.rows,
        "eligible": len(everything),
        "train": len(blocks.train),
        "calibrate": len(blocks.calibrate),
        "test": len(blocks.test),
        "jobs in test": len({row.job for row in blocks.test}),
    }
    dropped = {**loaded.dropped, **blocks.dropped}
    smallest = detectable_difference([*blocks.train, *blocks.calibrate], blocks.test)
    tell(CAVEATS)
    tell(f"the file is taken to end on {dt.date.fromordinal(loaded.as_of)}")
    tell("\n".join(f"{name}: {number}" for name, number in counts.items()))
    tell("\n".join(f"left out, {reason}: {number}" for reason, number in dropped.items()))
    tell(
        f"smallest detectable difference in interview rate at {DECIDING_SHARE}% sent, "
        f"allowing for rows of one job being alike: {smallest:.3f}"
    )

    policies = Policies(feature_table(FEATURES, blocks.train, everything), labels(blocks.train))
    scored = policies.score(feature_table(FEATURES, blocks.calibrate, everything))
    calibration = measure(blocks.calibrate, scored, draws, seed)
    tell("\n".join(["Calibration block, interview rate [95% interval]:", *_table(calibration)]))
    y, job = labels(blocks.calibrate), _job_index(blocks.calibrate)
    chosen = {}
    for name in POLICIES:
        losses = limit_losses(scored[name].chance, y, job)
        totals = losses.sum(axis=0, keepdims=True)
        chosen[name] = int(risk_control_index(totals, len(losses), LIMIT)[0])
    result: dict[str, Any] = {
        "kind": "stress test, never a guarantee",
        "file_ends": dt.date.fromordinal(loaded.as_of).isoformat(),
        "counts": counts,
        "left_out": dropped,
        "smallest_detectable_difference": smallest,
        "calibration": calibration,
        "stopped": past_rate_wins(calibration),
    }
    if result["stopped"]:
        tell(
            "Stopped: on the calibration block no policy beats the job's past rate at "
            f"{DECIDING_SHARE}% sent. The test block was not scored."
        )
    else:
        tested = policies.score(feature_table(FEATURES, blocks.test, everything))
        result["test"] = measure(blocks.test, tested, draws, seed)
        tell("\n".join(["Test block, interview rate [95% interval]:", *_table(result["test"])]))
        result["limit"] = _limit(blocks.test, tested, chosen, draws, seed)
        tell(
            f"No-interview limit stated on the calibration block: {LIMIT:.2f} "
            "(sent with no interview recorded, share of a job's processes, average job)"
        )
        for name, row in result["limit"].items():
            tell(
                f"  {name:20} test block {row['estimate']:.3f} [{row['low']:.3f}, "
                f"{row['high']:.3f}], sending {row['share_sent']:.0%}"
            )
    out.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False)
    (out / "jth.json").write_text(text + "\n", "utf-8")
    (out / "jth.txt").write_text("\n".join(said) + "\n", "utf-8")
    return result


def _limit(
    rows: Sequence[Process],
    scored: dict[str, Scored],
    chosen: dict[str, int],
    draws: int,
    seed: int,
) -> dict[str, dict[str, float]]:
    """What the cut-offs chosen on the calibration block do on the test block. -1 sends nothing."""
    y, job = labels(rows), _job_index(rows)
    picks = resample_counts(int(job.max()) + 1, draws, seed)
    found = {}
    for name, index in chosen.items():
        chance = scored[name].chance
        losses = limit_losses(chance, y, job)[:, index] if index >= 0 else np.zeros(picks.shape[1])
        sent = 1.0 - chance <= GRID[index] + 1e-12 if index >= 0 else np.zeros(len(y))
        found[name] = {
            **_shown(bootstrap_people(losses, picks)),
            "stated": LIMIT,
            "share_sent": float(np.mean(sent)),
        }
    return found
