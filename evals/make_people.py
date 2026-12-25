"""Draw the sealed cards of the invented people: `python -m evals.make_people`.

Writes `evals/truth/cards.jsonl` (240 people) and `evals/truth/wide.jsonl` (2,000 cards that
exist only as cards). Everything comes from `evals/truth/tables.yaml` and one seed, so the same
seed gives the same bytes. No posting, person or model is consulted.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Mapping, Sequence
from itertools import product
from pathlib import Path
from typing import Any

import yaml

from morning_read.config import SEED, Settings, load_settings
from morning_read.model_client import canonical_json, write_file
from morning_read.schemas import CANARY_CARD, SealedCard

TRUTH = Path("evals") / "truth"
WIDE_SIZE = 2000
Cell = tuple[str | None, str, str]
"""Split, role family and experience band."""


def load_tables(settings: Settings) -> dict[str, Any]:
    tables: dict[str, Any] = yaml.safe_load(
        (settings.root / TRUTH / "tables.yaml").read_text("utf-8")
    )
    return tables


def load_companies(settings: Settings) -> list[str]:
    boards = yaml.safe_load((settings.data / "boards.yaml").read_text("utf-8"))
    return sorted(row["company"] for rows in boards.values() for row in rows)


def stream(seed: int, *names: str) -> random.Random:
    """An independent source of draws per person and purpose, so that adding one moves no other."""
    return random.Random(":".join([str(seed), *names]))


def pick(rng: random.Random, shares: Mapping[Any, float]) -> Any:
    return rng.choices(list(shares), weights=list(shares.values()))[0]


def cells(tables: Mapping[str, Any], sizes: Mapping[str | None, int]) -> list[Cell]:
    """Every split holds the same mix of role family and experience band."""
    out: list[Cell] = []
    for split, size in sizes.items():
        for (family, share), band in product(
            tables["role_family"].items(), tables["experience_bands"]
        ):
            count = size * share * band["share"]
            if abs(count - round(count)) > 1e-9:
                raise ValueError(f"{size} people do not divide evenly over families and bands")
            out += [(split, family, band["id"])] * round(count)
    return out


def draw_card(
    seed: int,
    person_id: str,
    cell: Cell,
    name: str,
    tables: Mapping[str, Any],
    companies: Sequence[str],
) -> SealedCard:
    split, family, band_id = cell
    rng = stream(seed, "card", person_id)
    band = next(row for row in tables["experience_bands"] if row["id"] == band_id)
    years = rng.randint(round(band["low"] * 10), round(band["high"] * 10)) / 10

    home = pick(rng, tables["home_city"])
    if home == "other":
        home = rng.choice(tables["other_home_cities"])
    modes = pick(rng, {tuple(row["modes"]): row["share"] for row in tables["work_modes"]})
    remote_only = modes == ("remote",)
    office_share = sum(row["share"] for row in tables["work_modes"] if row["modes"] != ["remote"])
    relocation = not remote_only and rng.random() < tables["relocation"] / office_share
    cities = {home}
    if relocation:
        others = {c: w for c, w in tables["relocation_cities"].items() if c != home}
        for _ in range(pick(rng, tables["relocation_city_count"])):
            city = pick(rng, others)
            cities.add(city)
            del others[city]

    employment = ["full_time"]
    for kind, share in sorted(tables["employment_extra"][band_id].items()):
        if rng.random() < share:
            employment.append(kind)
    floor = None
    if rng.random() < tables["pay_floor_stated"]:
        floor = float(rng.choice(tables["pay_floor_lpa"][family][band_id]))

    skills = tables["skills"]
    total = pick(rng, skills["count"])
    own = rng.sample(skills[family][band_id], min(round(total / 3), len(skills[family][band_id])))
    core = rng.sample([s for s in skills[family]["core"] if s not in own], total - len(own))
    return SealedCard(
        person_id=person_id,
        split=split,  # type: ignore[arg-type]
        display_name=name,
        role_family=family,  # type: ignore[arg-type]
        years_experience=years,
        home_city=home,
        relocation=relocation,
        cities_ok=sorted(cities),
        work_modes_ok=sorted(modes),
        pay_floor_lpa=floor,
        employment_types_ok=sorted(employment),  # type: ignore[arg-type]
        stretch="stretch" if rng.random() < tables["stretch"] else "steady",
        excluded_companies=sorted(
            rng.sample(companies, pick(rng, tables["excluded_company_count"]))
        ),
        skills=sorted([*own, *core]),
        mentions_stretch=rng.random() < tables["mentions_stretch"],
        canary=CANARY_CARD,  # type: ignore[arg-type]
        synthetic=True,
    )


def make_cards(
    seed: int, tables: Mapping[str, Any], companies: Sequence[str]
) -> tuple[list[SealedCard], list[SealedCard]]:
    """The panel of 240 and the wide panel of 2,000."""
    names = [f"{a} {b}" for a, b in product(tables["names"]["first"], tables["names"]["last"])]
    stream(seed, "names").shuffle(names)
    panel, wide = cells(tables, tables["split"]), cells(tables, {None: WIDE_SIZE})
    stream(seed, "panel").shuffle(panel)
    stream(seed, "wide").shuffle(wide)
    ids = [f"p{n:04d}" for n in range(1, len(panel) + 1)]
    ids += [f"w{n:04d}" for n in range(1, len(wide) + 1)]
    cards = [
        draw_card(seed, person_id, cell, name, tables, companies)
        for person_id, cell, name in zip(ids, [*panel, *wide], names, strict=False)
    ]
    return cards[: len(panel)], cards[len(panel) :]


def to_jsonl(cards: Iterable[SealedCard]) -> str:
    return "".join(canonical_json(card.row()) + "\n" for card in cards)


def main() -> None:
    settings = load_settings()
    panel, wide = make_cards(SEED, load_tables(settings), load_companies(settings))
    write_file(settings.root / TRUTH / "cards.jsonl", to_jsonl(panel))
    write_file(settings.root / TRUTH / "wide.jsonl", to_jsonl(wide))
    print(f"cards: {len(panel)}  wide: {len(wide)}")


if __name__ == "__main__":
    main()
