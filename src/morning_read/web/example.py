"""Which job the first page opens on: chosen by code, not by taste (docs/DEMO.md section 1).

The report writer calls `choose` and records the answer. The page uses the recorded one, unless
that job has closed or changed since: then the choice is made again when the demo starts.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import numpy as np

from morning_read import engine
from morning_read.checks import FAIL, PASS, Codes
from morning_read.engine import Run
from morning_read.schemas import CheckName, Experience
from morning_read.web.report import OpeningExample
from morning_read.world import Corpus, Scene

CodesByCheck = Mapping[CheckName, Codes]


def open_ended(corpus: Corpus, opening: int) -> bool:
    """Whether the posting states a minimum for the whole job and no ceiling."""
    value = corpus.postings[opening].stated("experience_years")
    if value is None:
        return False
    asked = Experience.model_validate(value)
    return asked.scope == "overall" and any(
        a.min is not None and a.max is None for a in asked.alternatives
    )


def choose(
    scene: Scene,
    person_ids: Iterable[str],
    old: CodesByCheck,
    new: CodesByCheck,
    runs: tuple[Run, Run] | None = None,
    sightings: Mapping[str, str] | None = None,
) -> OpeningExample | None:
    """The job a looser experience rule sends and the old one does not.

    Of these, the one seen open most recently, then the lowest event id. If there is none, the
    first person for whom the two rules read the years differently, with `decision_changed` false.
    `runs` are the old and the new one. Without them only the second way is open.
    A job that `sightings` has as gone or changed since the capture is passed over.
    """
    corpus, panel = scene.corpus, scene.panel
    people = sorted(set(person_ids) & set(panel.person_ids))
    last = len(corpus.dates) - 1

    def usable(o: int) -> bool:
        return not moved_on(sightings or {}, corpus.opening_ids[o])

    wanted = [o for o in range(len(corpus.openings)) if usable(o) and open_ended(corpus, o)]
    freed = (old["experience"] == FAIL) & (new["experience"] == PASS)

    if runs is not None:
        before, after = runs[0].first_sent, runs[1].first_sent
        pairs = {
            (person_id, corpus.opening_ids[o]): int(after[p, o])
            for person_id in people
            for p in [panel.index_of[person_id]]
            for o in wanted
            if before[p, o] < 0 <= after[p, o] and freed[panel.view_of[p, after[p, o]], o]
        }
        if pairs:
            newest = max(seen(corpus, opening_id) for _, opening_id in pairs)
            pairs = {k: m for k, m in pairs.items() if seen(corpus, k[1]) == newest}
            rows = engine.ledger(runs[1], "code", lambda _: None, {p for p, _ in pairs}).events
            found = min(
                (row.event_id, row.person_id, row.opening_id, row.morning)
                for row in rows
                if pairs.get((row.person_id, row.opening_id)) == row.morning - 1
            )
            return OpeningExample(
                event_id=found[0], person_id=found[1], opening_id=found[2], morning=found[3],
                decision_changed=True,
            )  # fmt: skip

    for person_id in people:
        view = panel.view_of[panel.index_of[person_id], last]
        open_now = [o for o in wanted if freed[view, o] and corpus.live[last, o]]
        if open_now:
            newest = max(seen(corpus, corpus.opening_ids[o]) for o in open_now)
            o = next(o for o in open_now if seen(corpus, corpus.opening_ids[o]) == newest)
            first = int(np.flatnonzero(corpus.live[:, o])[0])
            return OpeningExample(
                person_id=person_id, opening_id=corpus.opening_ids[o], morning=first + 1,
                decision_changed=False,
            )  # fmt: skip
    return None


def moved_on(sightings: Mapping[str, str], opening_id: str) -> bool:
    return sightings.get(opening_id) in ("gone", "changed")


def seen(corpus: Corpus, opening_id: str) -> str:
    return corpus.openings[corpus.index_of[opening_id]].last_seen_live_at
