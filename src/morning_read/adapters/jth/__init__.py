"""Opt-in stress test of the gating method on recorded hiring outcomes (EVAL_PLAN section 7).

The question: when a résumé is sent to a company, is an interview recorded within 60 days?

**Before any run the owner must confirm the column names in `columns.py` against the real
files.** This was written without seeing them. Only `last_stage_reached` and
`end_of_process_date` are known names; every other one, the ``;`` between skills and the shape
(one CSV, one row per process) are assumptions.

Nothing here fetches anything. Results go only to `reports/private/`, which git ignores.
"""

from .report import NOTICE, run

__all__ = ["NOTICE", "run"]
