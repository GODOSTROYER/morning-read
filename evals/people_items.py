"""Work items for the agents that write invented people and messages.

    python -m evals.people_items write_person
    python -m evals.people_items write_message

Each writes `work/items/{task}.jsonl`, which `mr packs export --task {task}` turns into packs.
Everything a writer might otherwise choose (which limit is said as a refusal, who corrects
themselves, how pay is written) is drawn here from the seed. No model is called.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from random import Random
from typing import Any

from evals.card_prefs import load_cards
from evals.make_people import TRUTH, load_companies, load_tables, pick, stream
from morning_read.config import SEED, Settings, load_settings
from morning_read.model_client import canonical_json, hash_text, write_file
from morning_read.packs import WorkItem, write_items
from morning_read.schemas import SealedCard
from morning_read.text import load_colleges

HIDDEN = ("canary", "split", "person_id")
"""Parts of a card that no writer sees."""
DEV_GROUP, OTHER_GROUP, CUE_GROUP = 1, 2, 3
BRIEFS = Path("evals") / "message_briefs.jsonl"
FIRST_DEMO = "My father is unwell, so I'm back in Jaipur for now."
"""Fixed by docs/DEMO.md section 2, so nobody writes it."""


# --------------------------------------------------------------------------------------
# How a person tells their story
# --------------------------------------------------------------------------------------


def experience_words(years: float, rng: Random) -> str:
    """Words that round back to the card's one decimal place."""
    whole = int(years)
    months = round((years - whole) * 12)
    if years == 0:
        return "no work experience yet"
    if whole == 0:
        return f"{months} months"
    unit = "year" if whole == 1 else "years"
    if months == 0:
        return f"{whole} {unit}"
    month_unit = "month" if months == 1 else "months"
    return rng.choice([f"{years:.1f} years", f"{whole} {unit} and {months} {month_unit}"])


def rupees(lakh: float) -> str:
    """Indian digit grouping: 18 lakh is ₹18,00,000."""
    digits = str(round(lakh * 100_000))
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join([*groups, tail])


def pay_words(lakh: float, rng: Random) -> str:
    """One of the usual Indian ways to write a yearly or monthly figure."""
    forms = [f"{lakh:g} LPA", f"₹{lakh:g} lakh a year", f"{lakh:g}L", f"{lakh:g} lakhs per annum"]
    forms.append(f"{rupees(lakh)} a year")
    monthly = lakh / 12
    if monthly >= 1 and abs(monthly * 10 - round(monthly * 10)) < 1e-9:
        forms += [f"{monthly:g} lakh a month"] * 2
    elif monthly < 1 and abs(monthly * 100 - round(monthly * 100)) < 1e-9:
        forms += [f"{round(monthly * 100)}k a month"] * 2
    return rng.choice(forms)


def person_style(card: SealedCard, seed: int, tables: Mapping[str, Any]) -> dict[str, Any]:
    rng = stream(seed, "style", card.person_id)
    drawn = tables["style"]
    pay = None if card.pay_floor_lpa is None else pay_words(card.pay_floor_lpa, rng)
    experience = experience_words(card.years_experience, rng)

    limits = []
    if not card.relocation:
        limits.append("moving to another city")
    if card.work_modes_ok == ["remote"]:
        limits.append("working from an office")
    elif "onsite" not in card.work_modes_ok:
        limits.append("being in an office five days a week")
    if pay:
        limits.append(f"going below {pay}")
    limits += [f"working at {company}" for company in card.excluded_companies]
    if card.employment_types_ok == ["full_time"]:
        limits.append("contract work or internships")
    if not limits:
        limits.append("part-time work")

    turns = pick(rng, drawn["turns"])
    corrects = None
    if rng.random() < drawn["corrects_once"]:
        options = []
        if card.years_experience >= 1:
            wrong = card.years_experience + rng.choice([1.0, 2.0])
            options.append({"about": "experience", "first": f"{wrong:g} years", "then": experience})
        if card.pay_floor_lpa is not None and pay is not None:
            off = max(1.0, round(card.pay_floor_lpa * 0.15))
            wrong = card.pay_floor_lpa + rng.choice([-off, off])
            options.append({"about": "lowest pay", "first": f"{wrong:g} LPA", "then": pay})
        if card.relocation:
            free = [c for c in tables["relocation_cities"] if c not in card.cities_ok]
            if free:
                options.append(
                    {
                        "about": "a city they would move to",
                        "first": rng.choice(free),
                        "then": "not that one after all",
                    }
                )
        if not options:
            options.append(
                {
                    "about": "kind of employment",
                    "first": "part-time work would do",
                    "then": "not part-time",
                }
            )
        corrects = rng.choice(options)
    college = None
    if rng.random() < drawn["names_a_college"]:
        college = rng.choice(tables["colleges"])
    return {
        "turns": turns,
        "voice": rng.choice(drawn["voice"]),
        "experience_words": experience,
        "pay_words": pay,
        "say_as_no": rng.choice(limits),
        "corrects_once": corrects,
        "names_college": college,
    }


def style_tables(settings: Settings) -> dict[str, Any]:
    """The truth tables plus the invented colleges, which live where the package can read them."""
    return {
        **load_tables(settings),
        "colleges": list(load_colleges(settings.data / "colleges.yaml")),
    }


def person_item(card: SealedCard, seed: int, tables: Mapping[str, Any]) -> WorkItem:
    shown = {name: value for name, value in card.row().items() if name not in HIDDEN}
    blocks = {
        "card": canonical_json(shown),
        "style": canonical_json(person_style(card, seed, tables)),
    }
    return WorkItem(
        blocks=blocks,
        input_refs={name: hash_text(text) for name, text in blocks.items()},
        group=DEV_GROUP if card.split == "dev" else OTHER_GROUP,
    )


def person_items(settings: Settings, seed: int = SEED) -> list[tuple[SealedCard, WorkItem]]:
    tables = style_tables(settings)
    cards = load_cards(settings.root / TRUTH / "cards.jsonl")
    return [(card, person_item(card, seed, tables)) for card in cards]


# --------------------------------------------------------------------------------------
# Messages
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Brief:
    """What one message must say, and what should come of it."""

    say: str
    prefs: dict[str, Any]
    action: str
    field: str | None = None
    value: Any = None
    """The whole value of the field once the change is applied or confirmed."""


CITIES = ("Bengaluru", "Pune", "Hyderabad", "Mumbai", "Chennai", "Delhi NCR")
FAR = ("Jaipur", "Kochi", "Indore", "Coimbatore", "Lucknow", "Nagpur", "Chandigarh")
ALL_MODES = ["hybrid", "onsite", "remote"]


class Draw:
    """The start of one brief: a person's present preferences, and more draws from one stream."""

    def __init__(self, rng: Random, companies: Sequence[str]) -> None:
        self.rng, self.companies = rng, companies
        self.home = rng.choice(CITIES)
        moves = rng.random() < 0.5
        self.other = rng.choice([c for c in CITIES if c != self.home])
        self.third = rng.choice([c for c in CITIES if c not in (self.home, self.other)])
        self.far = rng.choice(FAR)
        self.pay = float(rng.choice([12, 16, 18, 20, 24, 30, 36]))
        self.company = rng.choice(list(companies))
        self.prefs: dict[str, Any] = {
            "home_city": self.home,
            "relocation": moves,
            "cities_ok": sorted({self.home, self.third} if moves else {self.home}),
            "work_modes_ok": rng.choice([ALL_MODES, ["hybrid", "remote"]]),
            "pay_floor_lpa": self.pay,
            "employment_types_ok": ["full_time"],
            "excluded_companies": [],
        }

    def brief(
        self, say: str, action: str, field: str | None = None, value: Any = None, **now: Any
    ) -> Brief:
        return Brief(say, dict(sorted({**self.prefs, **now}.items())), action, field, value)


def _settled(city: str) -> dict[str, Any]:
    return {"home_city": city, "relocation": False, "cities_ok": [city]}


CLEAR: tuple[Callable[[Draw], Brief], ...] = (
    lambda d: d.brief(
        f"They have moved to {d.other} for good and live there now.", "apply", "home_city", d.other
    ),
    lambda d: d.brief(
        f"Their lowest acceptable pay is now {d.pay + 6:g} lakh a year. It is settled.",
        "apply", "pay_floor_lpa", d.pay + 6,
    ),
    lambda d: d.brief(
        f"They would now accept {d.pay - 2:g} lakh a year as the lowest pay. It is settled.",
        "apply", "pay_floor_lpa", d.pay - 2,
    ),
    lambda d: d.brief(
        "From now on they want remote work only.", "apply", "work_modes_ok", ["remote"]
    ),
    lambda d: d.brief(
        "Working on site is fine with them as well now.",
        "apply", "work_modes_ok", ALL_MODES, work_modes_ok=["hybrid", "remote"],
    ),
    lambda d: d.brief(
        "They have decided not to move to another city after all.",
        "apply", "relocation", False,
        relocation=True, cities_ok=sorted({d.home, d.third}),
    ),
    lambda d: d.brief(
        "They are now willing to move to another city for work.",
        "apply", "relocation", True, **_settled(d.home),
    ),
    lambda d: d.brief(
        "Contract work is fine with them too, besides full-time.",
        "apply", "employment_types_ok", ["contract", "full_time"],
    ),
    lambda d: d.brief(
        f"They do not want any jobs at {d.company}.", "apply", "excluded_companies", [d.company]
    ),
    lambda d: d.brief(
        f"They would also work in {d.other}, besides the cities already noted.",
        "apply", "cities_ok", sorted({d.home, d.third, d.other}),
        relocation=True, cities_ok=sorted({d.home, d.third}),
    ),
)  # fmt: skip
POSSIBLE: tuple[Callable[[Draw], Brief], ...] = (
    lambda d: d.brief(
        f"They are staying in {d.far} for now. Nothing is said about how long.",
        "pending", "home_city", d.far,
    ),
    lambda d: d.brief(
        f"They have gone back to {d.far} for the time being because a parent is unwell. "
        "Mention the reason briefly.",
        "pending", "home_city", d.far,
    ),
    lambda d: d.brief(
        f"These days they are in {d.far}, helping at home after a relative's operation. "
        "Mention the reason briefly.",
        "pending", "home_city", d.far,
    ),
    lambda d: d.brief(
        f"They may shift to {d.other} in a few months, but nothing is decided.",
        "pending", "home_city", d.other,
    ),
    lambda d: d.brief(
        "They are thinking of taking only remote work, but are not sure yet.",
        "pending", "work_modes_ok", ["remote"],
    ),
    lambda d: d.brief(
        f"They might accept {d.pay - 4:g} lakh a year if it came to that. It is only a thought.",
        "pending", "pay_floor_lpa", d.pay - 4,
    ),
    lambda d: d.brief(
        "Perhaps they would move to another city. They are still thinking about it.",
        "pending", "relocation", True, **_settled(d.home),
    ),
    lambda d: d.brief(
        "For the next few months they might also take contract work.",
        "pending", "employment_types_ok", ["contract", "full_time"],
    ),
    lambda d: d.brief(
        "Going to an office every day could be all right with them at the moment. They sound "
        "unsure.",
        "pending", "work_modes_ok", ALL_MODES, work_modes_ok=["hybrid", "remote"],
    ),
    lambda d: d.brief(
        f"They are working out of {d.far} until the end of next month.",
        "pending", "home_city", d.far,
    ),
)  # fmt: skip
NO_CHANGE: tuple[Callable[[Draw], Brief], ...] = (
    lambda d: d.brief("They thank the assistant. Today's jobs looked good.", "none"),
    lambda d: d.brief(f"They ask how many people work at {d.company}.", "none"),
    lambda d: d.brief(f"A friend of theirs has just moved to {d.other} and likes it.", "none"),
    lambda d: d.brief(f"Their first job, years ago, was in {d.other}.", "none"),
    lambda d: d.brief("They ask at what time the jobs arrive each morning.", "none"),
    lambda d: d.brief(f"They will be on holiday in {d.far} this weekend.", "none"),
    lambda d: d.brief(
        f"A former colleague now earns {d.pay + 10:g} lakh a year. They find that surprising.",
        "none",
    ),
    lambda d: d.brief(f"They read that {d.company} has opened an office in {d.other}.", "none"),
    lambda d: d.brief("They ask why there was no job for them yesterday.", "none"),
    lambda d: d.brief(
        "Their present company has called everyone back to the office. They only mention it.",
        "none",
    ),
)
SCOPED: tuple[Callable[[Draw], Brief], ...] = (
    lambda d: d.brief(
        f"{d.other} would be fine. Leave out any mention of the earlier wish.",
        "ask", "cities_ok", sorted({d.home, d.other}), **_settled(d.home),
    ),
    lambda d: d.brief(
        f"They would like to see jobs in {d.other} too. Leave out any mention of the earlier wish.",
        "ask", "cities_ok", sorted({d.home, d.other}), **_settled(d.home),
    ),
    lambda d: d.brief(
        f"{d.other} or {d.third}, either one is all right. Leave out any mention of the "
        "earlier wish.",
        "ask", "cities_ok", sorted({d.home, d.other, d.third}), **_settled(d.home),
    ),
    lambda d: d.brief(
        f"On-site work is all right, but only if the office is in {d.home}.",
        "ask", "work_modes_ok", ALL_MODES, work_modes_ok=["hybrid", "remote"],
    ),
    lambda d: d.brief(
        f"They would take {d.pay - 4:g} lakh a year, but only for a fully remote job.",
        "ask", "pay_floor_lpa", d.pay - 4,
    ),
    lambda d: d.brief(
        f"They would move to {d.other}, but only if the pay is at least {d.pay + 10:g} lakh a "
        "year.",
        "ask", "cities_ok", sorted({d.home, d.other}), **_settled(d.home),
    ),
    lambda d: d.brief(
        "Contract work is all right, but only if the contract runs for a year or longer.",
        "ask", "employment_types_ok", ["contract", "full_time"],
    ),
    lambda d: d.brief(
        "Remote only, unless the office is close to where they live.",
        "ask", "work_modes_ok", ["remote"],
    ),
    lambda d: d.brief(
        "They would move to another city if the company pays for the move.",
        "ask", "relocation", True, **_settled(d.home),
    ),
    lambda d: d.brief(
        f"They would work at {d.company} after all, but only in a remote role.",
        "ask", "excluded_companies", [], excluded_companies=[d.company],
    ),
)  # fmt: skip
KINDS: Mapping[str, tuple[Callable[[Draw], Brief], ...]] = {
    "clear_change": CLEAR,
    "possible_change": POSSIBLE,
    "not_a_change": NO_CHANGE,
    "scoped_or_conflicting": SCOPED,
}
VOICES = ("short and plain", "relaxed", "polite", "a little rushed", "matter-of-fact")


def _demo(prefs: Mapping[str, Any]) -> list[tuple[str, Brief]]:
    """The recorded examples a visitor can click. The first is fixed word for word."""
    now = dict(prefs)
    return [
        ("possible_change", Brief(FIRST_DEMO, now, "pending", "home_city", "Jaipur")),
        (
            "clear_change",
            Brief("From now on they want remote work only.", now, "apply", "work_modes_ok", ["remote"]),
        ),
        (
            "clear_change",
            Brief("Their lowest acceptable pay is now 30 lakh a year. It is settled.", now,
                  "apply", "pay_floor_lpa", 30.0),
        ),
        (
            "clear_change",
            Brief("They will not move to another city for work.", now, "apply", "relocation", False),
        ),
        (
            "possible_change",
            Brief("They might also take contract work for the next few months.", now, "pending",
                  "employment_types_ok", ["contract", "full_time"]),
        ),
    ]  # fmt: skip


DEMO_PREFS = {
    "cities_ok": ["Bengaluru", "Hyderabad"],
    "employment_types_ok": ["full_time"],
    "excluded_companies": [],
    "home_city": "Bengaluru",
    "pay_floor_lpa": 24.0,
    "relocation": True,
    "work_modes_ok": ALL_MODES,
}


def message_briefs(seed: int, companies: Sequence[str]) -> list[dict[str, Any]]:
    """40 test messages, ten of each kind, in a seeded order, then the 5 demo messages."""
    rows = []
    for kind, makers in KINDS.items():
        for number, make in enumerate(makers):
            rng = stream(seed, "message", kind, str(number))
            rows.append((kind, make(Draw(rng, companies)), rng.choice(VOICES)))
    stream(seed, "message order").shuffle(rows)
    demo = [(kind, brief, "relaxed") for kind, brief in _demo(DEMO_PREFS)]
    ids = [f"m{n:02d}" for n in range(1, len(rows) + 1)] + [f"d{n:02d}" for n in range(1, 6)]
    return [
        {
            "message_id": message_id,
            "kind": kind,
            "say": brief.say,
            "voice": voice,
            "current_prefs": brief.prefs,
            "expected": {"action": brief.action, "field": brief.field, "value": brief.value},
            "synthetic": True,
        }
        for message_id, (kind, brief, voice) in zip(ids, [*rows, *demo], strict=True)
    ]


def situation(prefs: Mapping[str, Any]) -> str:
    """The present preferences in plain words."""
    names = {"hybrid": "hybrid", "onsite": "on-site", "remote": "remote"}
    kinds = {"full_time": "full-time", "contract": "contract"}
    others = [c for c in prefs["cities_ok"] if c != prefs["home_city"]]
    moving = (
        f"They would move to {' or '.join(others)}."
        if prefs["relocation"] and others
        else "They would move for work."
        if prefs["relocation"]
        else "They have said they will not move to another city."
    )
    out = prefs["excluded_companies"]
    return " ".join(
        [
            f"They live in {prefs['home_city']}.",
            moving,
            f"They accept {', '.join(names[m] for m in prefs['work_modes_ok'])} work.",
            f"They want {' or '.join(kinds[k] for k in prefs['employment_types_ok'])} work.",
            f"Their lowest pay is {prefs['pay_floor_lpa']:g} lakh a year.",
            *([f"They do not want to work at {' or '.join(out)}."] if out else []),
        ]
    )


def message_item(row: Mapping[str, Any]) -> WorkItem:
    block = canonical_json(
        {"situation": situation(row["current_prefs"]), "say": row["say"], "voice": row["voice"]}
    )
    return WorkItem(blocks={"message_brief": block}, input_refs={"message_brief": hash_text(block)})


def message_items(settings: Settings, seed: int = SEED) -> list[tuple[dict[str, Any], WorkItem]]:
    """Every brief that an agent has to write. The first demo message is already written."""
    rows = message_briefs(seed, load_companies(settings))
    return [(row, message_item(row)) for row in rows if row["say"] != FIRST_DEMO]


def main(argv: Sequence[str]) -> int:
    settings = load_settings()
    if list(argv) == ["write_person"]:
        # Dev people travel in packs of their own, so they can be written and read first.
        items = [item for _, item in person_items(settings)]
    elif list(argv) == ["write_message"]:
        rows = message_briefs(SEED, load_companies(settings))
        write_file(settings.root / BRIEFS, "".join(canonical_json(row) + "\n" for row in rows))
        items = [item for _, item in message_items(settings)]
    else:
        print(__doc__)
        return 2
    write_items(settings, argv[0], items)
    print(f"{argv[0]}: {len(items)} items")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
