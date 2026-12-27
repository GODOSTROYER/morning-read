"""Replay one seeker's observations with fixed constraints and no persistent storage."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Event:
    """An observation with caller-verified identity, evidence and fresh eligibility checks.

    Use the employer's application post ID, never a shared requisition number.
    Pass () when all checks pass and None when eligibility remains unresolved.
    """

    day: int
    employer: str
    post_id: str | None
    board: str
    title: str
    quote: str
    blockers: tuple[str, ...] | None
    dismissed: bool = False
    status: Literal["open", "closed", "outage", "reopened"] = "open"
    redirected_from: str | None = None


@dataclass(frozen=True)
class Decision:
    event: Event
    previous: Event | None
    action: Literal[
        "dismissed",
        "repeat",
        "blocked",
        "unknown",
        "closed",
        "outage",
        "new",
        "changed",
        "reopened",
    ]
    reason: str

    @property
    def confidence(self) -> Literal["confirmed", "uncertain"]:
        """Identity confidence only."""
        return "uncertain" if self.event.post_id is None else "confirmed"

    @property
    def visible(self) -> bool:
        return self.action in ("new", "changed", "reopened")


@dataclass
class _Opening:
    # Keep the original dismissal through mirror edits and incomplete observations.
    evidence: Event | None = None
    reopened: bool = False

    def observe(self, event: Event) -> Decision:
        prior = self.evidence
        if event.status == "outage":
            return Decision(
                event, prior, "outage", "The feed is unavailable. History stays intact."
            )
        if event.status == "closed":
            self.evidence = event
            self.reopened = False
            return Decision(event, prior, "closed", "The employer confirmed the closure.")
        # A mirror can repeat yesterday's reopening notice. Require a fresh
        # confirmed closure before another notice can lift a dismissal.
        reopening = event.status == "reopened" and not self.reopened
        if reopening:
            self.reopened = True
        elif prior and prior.status == "closed":
            return Decision(event, prior, "closed", "Waiting for an explicit reopening.")
        if event.dismissed:
            self.evidence = event
            return Decision(event, prior, "dismissed", "You dismissed this posting.")

        if reopening or prior is None or (not prior.dismissed and prior.blockers is None):
            self.evidence = event
        if event.blockers is None:
            return Decision(event, prior, "unknown", "Eligibility still needs confirmation.")
        if event.blockers:
            if (
                prior
                and prior.dismissed
                and not reopening
                and set(prior.blockers or ()) == set(event.blockers)
            ):
                return Decision(event, prior, "repeat", "The same blockers still apply.")
            return Decision(
                event, prior, "blocked", f"Still blocked by {', '.join(event.blockers)}."
            )
        if reopening:
            return Decision(
                event, prior, "reopened", "The employer reopened the post and all checks pass."
            )
        if prior and prior.blockers:
            self.evidence = event
            return Decision(
                event,
                prior,
                "changed",
                f"All checks pass after clearing {', '.join(prior.blockers)}.",
            )
        if prior and (prior.dismissed or prior.blockers == ()):
            reason = "The dismissal still applies." if prior.dismissed else "Already shown."
            return Decision(event, prior, "repeat", reason)
        reason = "First eligible sighting." if event.post_id else "Kept separate without a post ID."
        return Decision(event, prior, "new", reason)


def _opening(event: Event, known: dict[tuple[str, str], _Opening]) -> _Opening:
    if type(event.day) is not int or event.day < 1:
        raise ValueError("Use a positive day number.")
    if event.status not in ("open", "closed", "outage", "reopened") or (
        event.dismissed and event.status in ("closed", "outage")
    ):
        raise ValueError("Invalid posting status or dismissal.")
    values = (event.employer, event.board, event.title, event.quote, *(event.blockers or ()))
    if not all(value.strip() for value in values):
        raise ValueError("Supply nonblank evidence and identifiers.")
    if event.post_id is None:
        if event.redirected_from is not None:
            raise ValueError("A verified redirect needs a destination.")
        return _Opening()
    if not event.post_id.strip():
        raise ValueError("Use None for an unknown post ID.")
    key = (event.employer, event.post_id)
    if event.redirected_from is not None:
        old = known.get((event.employer, event.redirected_from))
        if old is None or event.post_id == event.redirected_from or known.get(key, old) is not old:
            raise ValueError("Expected a verified move from a known post to an unambiguous ID.")
        known[key] = old
    return known.setdefault(key, _Opening())


def replay(events: Iterable[Event]) -> tuple[Decision, ...]:
    """Decide in observation order, retaining input order within each day."""
    known: dict[tuple[str, str], _Opening] = {}
    return tuple(
        _opening(event, known).observe(event) for event in sorted(events, key=lambda item: item.day)
    )
