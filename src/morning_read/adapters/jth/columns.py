"""The column map: the one place that names the columns of the owner's file.

**Every name except the last two is an assumption.** The adapter was written without seeing the
files. The owner must compare this map with the real header, and correct it here, before any run.
"""

from __future__ import annotations

from typing import Final

COLUMNS: Final[dict[str, str]] = {
    "candidate": "candidate_id",  # assumed
    "job": "job_id",  # assumed
    "sent": "resume_sent_date",  # assumed: YYYY-MM-DD, the day the résumé went to the company
    "interview": "interview_date",  # assumed: the first interview with the company, blank if none
    "candidate_skills": "candidate_skills",  # assumed: separated by semicolons
    "job_skills": "job_skills",  # assumed: separated by semicolons
    "last_stage": "last_stage_reached",  # named in docs/EVAL_PLAN.md section 7
    "process_end": "end_of_process_date",  # named in docs/EVAL_PLAN.md section 7
}
"""Our name to the file's name. All must be present, so that a wrong file is refused."""

SKILL_SEPARATOR: Final = ";"

OUTCOMES: Final = ("interview", "last_stage", "process_end")
"""Filled in after the résumé was sent. Never an input, blank or not."""

PROTECTED_WORDS: Final = frozenset(
    {
        "sex",
        "gender",
        "nationality",
        "citizenship",
        "ethnicity",
        "race",
        "religion",
        "age",
        "birth",
        "birthdate",
        "dob",
    }
)
"""A column with one of these words in its name is never an input."""
