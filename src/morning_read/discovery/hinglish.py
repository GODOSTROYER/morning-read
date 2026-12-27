"""Read a single hybrid work preference using a closed list of complete clauses."""

import re
from dataclasses import dataclass
from typing import Literal

from morning_read.prefs.rules import parse_message
from morning_read.text import Cities

type Decision = Literal["allow", "exclude", "ask"]
type Baseline = Literal["add", "remove", "none"]


@dataclass(frozen=True)
class HybridReading:
    decision: Decision
    explanation: str
    baseline: Baseline | None
    baseline_unread: bool | None

    def allows_hybrid(self, previous: bool, confirmation: bool | None = None) -> bool:
        """Resolve an unclear reading only with an explicit answer about hybrid work."""
        if not isinstance(previous, bool) or not isinstance(confirmation, bool | None):
            raise TypeError("Hybrid settings require yes or no.")
        if self.decision == "ask":
            return previous if confirmation is None else confirmation
        return self.decision == "allow"


_ASK = HybridReading("ask", "Should hybrid jobs be included?", None, None)
_ALIASES = {"नहीं": "nahi", "है": "hai", "nahin": "nahi", "nhi": "nahi"}

# Match the whole predicate so a trailing refusal cannot leave a positive prefix active.
_PHRASES: tuple[tuple[str, Decision, str], ...] = (
    (
        r"(?:possible|theek|thik|ok|okay) hai|chalega|is possible",
        "allow",
        "Hybrid work is possible.",
    ),
    (
        r"(?:possible|theek|thik|ok|okay) nahi hai|nahi chalega|is not possible",
        "exclude",
        "The speaker rules out hybrid work.",
    ),
    (
        r"se (?:koi )?(?:problem|issue|dikkat) nahi hai",
        "allow",
        "The speaker says hybrid work poses no problem.",
    ),
    (r"se (?:problem|issue|dikkat) hai", "exclude", "Hybrid work poses a problem."),
)


def _baseline(text: str) -> tuple[Baseline, bool]:
    """Compare the released reader on this short phrase without loading a city file."""
    cities = Cities({"countries": {}, "cities": {}})
    # The event schema requires a placeholder ID and date. No profile is looked up.
    reading = parse_message(text, "p0001", "2026-01-01", cities)
    for event in reading.events:
        if (
            event.field == "work_modes_ok"
            and event.value == ["hybrid"]
            and event.status == "active"
            and event.op in ("add", "remove")
        ):
            return event.op, bool(reading.not_understood)
    return "none", bool(reading.not_understood)


def parse_hybrid(text: str) -> HybridReading:
    """Ask on any unrecognized wording. Only compare rules on supported statements."""
    if len(text) > 120 or len(text.splitlines()) != 1:
        return _ASK
    clause = re.sub(r"[.!।]$", "", text.strip().lower())
    words = " ".join(_ALIASES.get(word, word) for word in clause.split())
    match = re.fullmatch(r"(?:mere liye )?hybrid (.+)", words)
    if match:
        for pattern, decision, explanation in _PHRASES:
            if re.fullmatch(pattern, match[1]):
                return HybridReading(decision, explanation, *_baseline(text))
    return _ASK
