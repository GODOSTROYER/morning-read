"""An edited morning as JSON, with the same words as its page."""

from __future__ import annotations

from typing import Any

from morning_read.web.editing import Reply
from morning_read.web.morning import Ask, Card, MorningView


def morning_json(view: MorningView, reply: Reply) -> dict[str, Any]:
    ask = view.ask
    return {
        "read_by": reply.read_by,
        "note": reply.note,
        "changed": list(reply.changed),
        "waiting": list(reply.waiting),
        "already_known": list(reply.already),
        "not_understood": list(reply.not_understood),
        "only_the_start_was_read": reply.cut,
        "reason_dropped": reply.reason_dropped,
        "problems": list(reply.problems),
        "jobs": [_job(card) for card in view.sent],
        "gone": [_job(card, "why") for card in reply.gone],
        "new": [_job(card) for card in reply.new],
        "closest": _job(view.closest) if view.closest else None,
        "question": _question(ask) if ask and ask.aloud else None,
        "possible": _question(ask) if ask and not ask.aloud else None,
        "held_for_answer": view.waiting,
        "known": [
            {"label": fact.label, "value": fact.value, "sources": list(fact.quotes)}
            for fact in view.known
        ],
    }


def _job(card: Card, reason: str = "reason") -> dict[str, Any]:
    return {
        "opening_id": card.opening.opening_id,
        "title": card.opening.title,
        "company": card.opening.company,
        reason: card.outcome.reason,
        "check_this": card.outcome.check_this,
    }


def _question(ask: Ask) -> dict[str, str]:
    return {
        "id": ask.question.event_id, "text": ask.question.text, "yes": ask.yes, "no": ask.no,
    }  # fmt: skip
