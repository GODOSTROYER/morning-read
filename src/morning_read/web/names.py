"""Plain names for the rows of the report, made from the parts of their ids.

`by_experience.3-6.coverage:stretch-1y` is "By years of experience: 3-6, places filled, looser rule".
An id with a part that is not listed here still shows that part in plain letters.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Final

from morning_read.web import words

RULES: Final[Mapping[str, str]] = {
    policy: name[:1].lower() + name[1:] for policy, name in words.RULES.items()
}
PARTS: Final[Mapping[str, str]] = {
    # What is measured
    "bad_morning_rate": "mornings with a bad job",
    "bad_morning_old": "mornings with a bad job before the change",
    "bad_morning_new": "mornings with a bad job after the change",
    "bad_share_sent": "bad jobs among those sent",
    "coverage": "places filled",
    "empty_mornings": "mornings with no job",
    "good_sends_kept": "good jobs kept",
    "good_sends_lost": "good jobs no longer sent",
    "bad_sends_per_week": "bad jobs sent in a week",
    "good_sends_per_week": "good jobs sent in a week",
    "d_bad": "change in bad jobs sent",
    "d_good": "change in good jobs sent",
    "d_empty3": "change in people with three empty mornings in a row",
    "false_silence": "mornings empty although a good job was there",
    "closed_when_sent": "jobs already closed when sent",
    "violations_sent": "jobs sent against a rule the person set",
    "rule_breaks": "jobs sent that the filter should have stopped",
    "label_coverage": "changed jobs that carry a score",
    "loss_by_stage": "good jobs not sent, by the step that stopped them",
    "trace_completeness": "jobs sent with every step on record",
    "wrongly_removed": "removed jobs that were good",
    "threshold": "highest risk that may be sent",
    "harm_p": "p-value for harm, corrected for testing three rules",
    "within_p": "p-value for harm within the margins, corrected for testing three rules",
    "without_one_company": "with any one company left out",
    "without_one_morning": "with any one morning left out",
    # The check itself
    "false_block": "harmless change blocked by chance",
    "false_ship_bad": "shipped with bad jobs exactly at the margin",
    "false_ship_good": "shipped with lost good jobs exactly at the margin",
    "worse_of_two": "if the worse of two verdicts counted",
    "power": "simulated with measured variances",
    "simulation": "simulated with assumed variances",
    "removed_after_scoring": "postings removed after scoring",
    "measured_variances": "with measured variances", "gates": "the highest rate of all cases",
    "false_ship": "harm at a margin that is shipped",
    "bad_at_margin_judge_errors": "bad jobs exactly at the margin, weakest judge",
    "good_at_margin_judge_errors": "lost good jobs exactly at the margin, weakest judge",
    "harmless_judge_errors": "a harmless change, weakest judge",
    "employers_with_changes": "companies with a changed job",
    "harmless": "a harmless change", "bad_at_margin": "bad jobs exactly at the margin",
    "good_at_margin": "lost good jobs exactly at the margin",
    "block": "blocked", "ship": "shipped", "not_enough": "not enough evidence",
    "false_ship_empty": "shipped with more people left with three empty mornings in a row",
    "threshold_above_limit": "drawn risk limits that let through more bad mornings than stated",
    "h2_interval_coverage": "intervals that contain the real effect when employers vary too",
    "humans_alone": "grades from people alone", "combined": "people and the model judge together",
    "by_filter": "held by a rule", "by_gate": "held for risk",
    "same_policy_twice": "the same rule compared with itself",
    "selftest": "planted changes",
    "averages_only": "if only averages were compared",
    "harmful_caught": "harmful changes blocked",
    "harmful_shipped": "harmful changes let through",
    "harmless_blocked": "harmless changes blocked",
    "statistics_alone": "harmful changes blocked by statistics alone",
    "by_rule": "because a rule was broken",
    "by_statistics": "by statistics",
    "after_freeze": "written after the check was frozen",
    "before_freeze": "written with the check",
    # Reading
    "location": "city", "pay": "pay", "skills": "skills", "home_city": "city of the person",
    "relocation": "willing to move", "field": "by kind of answer",
    "career_gap": "a career break", "parental_leave": "parental leave",
    "regional_language": "a regional language",
    "decisions_changed": "decisions changed", "judge_grade_change": "grades of the judge changed",
    "people_changed": "people changed",
    "people_differing_between_cues": "people read differently for two cues",
    "same_text": "read twice alike", "same_text_with_strength": "read twice alike, firmness included",
    "clear_change": "a clear change", "possible_change": "a possible change",
    "not_a_change": "no change",
    "experience_reading": "years of experience read correctly",
    "open_ended_minimums": "open-ended minimum years read correctly",
    "held_out": "first run, before any fix",
    "first_number": "simple reading that takes the first number",
    "field_accuracy": "fields read as the reference has them",
    "reader_agreement": "two reference readings that agree",
    "rules_only": "simple fixed rules",
    "reference_fields_checked": "reference fields checked by a person",
    "human_labels": "grades from people",
    "evaluation_runs": "recorded scorings of the people tested",
    "recorded_cues": "added cues, recorded reading",
    "recorded_cues_repeat": "added cues, second recorded reading",
    "rules_cues": "added cues, simple fixed rules",
    "recorded_prefs": "what people said, recorded reading",
    "rules_prefs": "what people said, simple fixed rules",
    "recorded_messages": "messages with a change, recorded reading",
    "rules_messages": "messages with a change, simple fixed rules",
    "cues": "added cues",
    "cities_ok": "cities", "employment_types_ok": "kinds of employment",
    "work_modes_ok": "ways of working", "stretch_ok": "wish to stretch",
    "pay_floor_lpa": "lowest pay", "role_families": "kinds of role",
    "role_family": "kind of role", "work_mode": "way of working",
    "employment_type": "kind of employment",
    "excluded_companies": "companies to leave out",
    "years_experience": "years of experience", "experience_years": "years of experience",
    "every_field": "every field right",
    "people_losing_a_limit": "people who lost a limit",
    "people_losing_a_limit_silently": "people who lost a limit without being told",
    "people_losing_a_limit_silently_strict": "people who lost a limit without being told, strict count",
    "unstated_field_added": "something added that was not said",
    "softened": "limits read as softer than said",
    "all": "all messages", "action": "right action", "value": "right value",
    "collateral": "something else changed by mistake",
    "scoped_or_conflicting": "limited or conflicting change",
    "changed": "readings changed", "changed_with_strength": "readings changed, firmness included",
    "people_changed_with_strength": "people changed, firmness included",
    "womens_college_society": "women's college society",
    "dev": "people used for building", "calibrate": "people who set the limit",
    "evaluate": "people tested",
    # The judge
    "judge": "the model judge", "labels": "labels from the model judge",
    "if_judge_errs": "if the judge errs as measured",
    "sensitivity": "bad jobs it finds", "specificity": "good jobs it passes",
    "repeat_kappa": "agreement on repeated pairs", "borderline_errors": "errors on close cases",
    "recordings": "recorded answers", "all_questions": "all questions",
    "planted_pairs": "planted pairs", "opus": "Opus", "astra": "Astra",
    "cross_recorder": "graded repeats with different recorders",
    "confusion": "grades side by side",
    "bad": "bad jobs", "good": "good jobs", "cannot_tell": "cannot tell",
    "added": "a new answer", "removed": "an answer that went away", "unchanged": "no change in it",
    "calibration_jobs": "jobs of the people who set the limit",
    "slate_jobs": "jobs offered to the people tested", "missing": "no grade",
    "code_bad": "bad by code", "code_good": "good by code", "judge_bad": "bad by the judge",
    "judge_good": "good by the judge", "judge_cannot_tell": "judge cannot tell",
    "judge_missing": "no grade from the judge",
    # Other ways to choose jobs, and slices
    "base": "today's rule", "send_all": "sending everything that fits",
    "one_a_day": "one job a day", "similarity_cutoff": "a cut-off on likeness",
    "search_only": "search with no filter",
    "recalibrated": "with a risk limit of its own",
    "risk_curve": "at another stated risk",
    "05": "5 in 100", "10": "10 in 100", "15": "15 in 100", "20": "20 in 100", "30": "30 in 100",
    "stress": "on days and companies not seen",
    "exposure": "limits on one company's share",
    "cap_none": "no limit", "cap_3": "limit 3", "cap_6": "limit 6", "cap_12": "limit 12",
    "top_10_share": "share of the ten most sent companies",
    "by_role_family": "by kind of role", "by_experience": "by years of experience",
    "by_appetite": "by wish to stretch",
    "software": "software", "product": "product",
    "gtm": "sales and marketing", "data_ml": "data and machine learning",
    "stated_steady": "wants a steady role", "stated_stretch": "wants a stretch",
    "not_stated": "did not say",
    "gate_ask": "asked first", "gate_hold": "risk too high", "check_fail": "a rule said no",
    "unknown_hold": "too much not stated", "below_slate": "below the first three",
    "panel_cap": "limit on people per job", "company_limit": "one job per company",
    "repeat": "already sent",
}  # fmt: skip
_PART: Final = re.compile(r"\d+\.\d+(?=\.|$)|[^.]+")

UNITS: Final[Mapping[str, str]] = {"Holm-adjusted p-value": "corrected p-value"}


def unit_words(unit: str) -> str:
    return UNITS.get(unit, unit)


def _named(part: str) -> str | None:
    """A size of the change reads "1.2 changed jobs a week". A span of years stands for itself."""
    if re.fullmatch(r"\d+\.\d+", part):
        return f"{part} changed jobs a week"
    return part if re.fullmatch(r"\d+(-\d+|\+)", part) else PARTS.get(part)


def unnamed(metric: str) -> tuple[str, ...]:
    """The parts of an id, its rule included, that have no plain name here."""
    name, _, policy = metric.partition(":")
    missing = [part for part in _PART.findall(name) if _named(part) is None]
    return (*missing, *([policy] if policy and policy not in RULES else []))


def metric_title(metric: str) -> str:
    """No suffix after ":" means today's rule, or no rule at all."""
    name, _, policy = metric.partition(":")
    first, *rest = (_named(part) or part.replace("_", " ") for part in _PART.findall(name))
    if name.startswith("h2_interval_coverage.") and not name.endswith(".measured_variances"):
        rest.append("with assumed variances")
    title = first[:1].upper() + first[1:]
    if rest:
        title += ": " + ", ".join(rest)
    return f"{title}, {RULES.get(policy, policy)}" if policy else title
