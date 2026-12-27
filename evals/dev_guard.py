"""Optional audit for ranking experiments on development scenes, before the risk gate."""

from dataclasses import dataclass
from typing import Literal

import numpy as np

from morning_read.checks import CHECKS, DEPENDS, FAIL, PASS, UNKNOWN
from morning_read.engine import SLOTS, Scene, Slates
from morning_read.schemas import CheckName, Policy


@dataclass(frozen=True)
class GuardFinding:
    person_id: str
    morning: int
    slot: int
    opening_id: str
    check: CheckName
    reason: Literal["fail", "pending", "unknown_hold", "unknown_to_pass"]


def audit_slates(scene: Scene, policy: Policy, candidate: Slates) -> tuple[GuardFinding, ...]:
    """Compare filled slots with original system checks, using one-based mornings and slots.

    Supply the original scene and unchanged policy separately from the proposed slates.
    A held unknown declared as a pass has two findings. An ASK outside the slate has none.
    This checks admissions and erased unknowns only. It never scores fit or decides a release.
    """
    panel, corpus = scene.panel, scene.corpus
    proposed = candidate.scene
    slots = candidate.openings
    if candidate.policy != policy:
        raise ValueError("a ranking experiment requires the same policy")
    if (
        proposed.panel.person_ids != panel.person_ids
        or not np.array_equal(proposed.panel.view_of, panel.view_of)
        or proposed.corpus.opening_ids != corpus.opening_ids
        or proposed.corpus.dates != corpus.dates
        or slots.shape != (len(panel.person_ids), len(corpus.dates), SLOTS)
        or not np.issubdtype(slots.dtype, np.integer)
        or np.any((slots < -1) | (slots >= len(corpus.opening_ids)))
    ):
        raise ValueError("slate indices must match the original scene")

    # A candidate can share the original scene's cached check arrays. Start with an empty memo.
    original = Scene(corpus, panel).check_codes(policy)
    for name in CHECKS:
        if name not in candidate.codes or candidate.codes[name].shape != original[name].shape:
            raise ValueError(f"missing or misaligned check table for {name}")

    findings = []
    for person, morning, slot in np.argwhere(slots >= 0).tolist():
        view = panel.view_of[person, morning]
        opening = slots[person, morning, slot]
        key = (panel.person_ids[person], morning + 1, slot + 1, corpus.opening_ids[opening])
        for name in CHECKS:
            code = original[name][view, opening]
            if code == FAIL:
                findings.append(GuardFinding(*key, name, "fail"))
            elif code == DEPENDS:
                findings.append(GuardFinding(*key, name, "pending"))
            elif code == UNKNOWN:
                if getattr(policy.checks, name).on_unknown == "hold":
                    findings.append(GuardFinding(*key, name, "unknown_hold"))
                if candidate.codes[name][view, opening] == PASS:
                    findings.append(GuardFinding(*key, name, "unknown_to_pass"))
    return tuple(findings)
