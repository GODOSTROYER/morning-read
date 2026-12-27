"""Makes the files again that `mr remove` leaves out of date: `make after-removal`.

Before a scored run the risk model and the variances are fitted again. After one they stay as
scored, because a new fit would move a threshold after results were seen (owner decision of 25
December 2026, audit 2 finding 116). Which case it is comes from `evals/panel_use.jsonl`, so this
command cannot refit too late.

It does not run the simulation (`make sim`) or power by change (`python -m evals.selftest power`),
which take long. Before a scored run it names the second at the end, because both depend on the
postings. It never scores anyone of the 120 evaluation people.
"""

from __future__ import annotations

import subprocess
import sys

from evals.inputs import WIDE
from evals.selftest import POWER
from morning_read.config import load_settings
from morning_read.corpus import scored

Step = tuple[str, ...]


def later(*, scored: bool, power: bool) -> list[Step]:
    """Modules too long to run here, to run in the background. `power` says whether
    `reports/power_by_change.json` exists. After a scored run it stays as scored."""
    return [("evals.selftest", "power")] if power and not scored else []


def steps(*, scored: bool, wide: bool) -> list[Step]:
    """Modules to run, in order. `wide` says whether the wide panel has been measured before."""
    found: list[Step] = [
        ("morning_read.cli", "build-db"),
        ("evals.build_labels",),
        ("evals.fields_report",),
        ("evals.score", "dev", "--write"),
    ]
    if not scored:
        found += [("evals.pipeline", "fit-risk"), ("evals.pipeline", "variances")]
        found += [("evals.selftest", "wide")] if wide else []
    return found


def main() -> int:
    settings = load_settings()
    done = scored(settings)
    for step in steps(scored=done, wide=(settings.root / WIDE).is_file()):
        print(f"python -m {' '.join(step)}", flush=True)
        code = subprocess.run([sys.executable, "-m", *step], stdout=subprocess.DEVNULL).returncode
        if code:
            print("stopped: this step failed, and the ones after it did not run")
            return code
    print("kept as scored: the risk model and the variances" if done else "fitted again")
    power = (settings.root / POWER).is_file()
    if power and done:
        print(f"kept as scored: {POWER}")
    for step in later(scored=done, power=power):
        print(f"still to run, about 40 minutes, in the background: python -m {' '.join(step)}")
        print(f"then commit {POWER}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
