"""Work items for the agents that read postings.

    python -m evals.posting_items read_posting
    python -m evals.posting_items reference_read     # both replicates
    python -m evals.posting_items adjudicate         # after both replicates are imported

Each writes `work/items/{task}.jsonl` for `mr packs`, and `fixtures/posting_refs.jsonl`, the
committed hashes from which a clone without posting text works out the same keys. All of it needs
the raw text. `adjudicate` takes `--allow-missing` once a read was given up after three tries.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from random import Random

from morning_read.config import SEED, Settings, load_settings
from morning_read.fields.build import load_postings, make_reader, save_refs
from morning_read.fields.read import Posting, adjudicate_refs, load_guide, posting_refs
from morning_read.model_client import FixtureMissing, hash_text
from morning_read.packs import WorkItem, write_items


def _shuffled(postings: Sequence[Posting], label: str) -> list[Posting]:
    """A seeded order of its own for each pass, so no two passes share a pack's postings."""
    order = list(postings)
    Random(f"{SEED} {label}").shuffle(order)
    return order


def read_items(
    settings: Settings, postings: Sequence[Posting], replicates: Sequence[int], label: str
) -> list[WorkItem]:
    guide = load_guide(settings.prompts)
    return [
        WorkItem(
            blocks={"posting_text": posting.block, "field_guide": guide},
            input_refs=posting_refs(
                posting.content_hash, hash_text(posting.block), hash_text(guide)
            ),
            replicate=replicate,
        )
        for replicate in replicates
        for posting in _shuffled(postings, f"{label} {replicate}")
    ]


def adjudicate_items(
    settings: Settings, postings: Sequence[Posting], allow_missing: bool = False
) -> tuple[list[WorkItem], dict[str, dict[str, str]]]:
    """An item for each posting on which the two reference reads differ, and its block hashes."""
    reader, guide = make_reader(settings), load_guide(settings.prompts)
    items, hashes = [], {}
    for posting in _shuffled(postings, "adjudicate"):
        try:
            one, other = reader.reference(posting, 0), reader.reference(posting, 1)
        except FixtureMissing:
            if not allow_missing:
                raise
            continue
        if not reader.disputed(one, other):
            continue
        shown = reader.read_blocks(posting, one, other)
        own = {name: hash_text(text) for name, text in shown.items()}
        refs = posting_refs(posting.content_hash, hash_text(posting.block), hash_text(guide))
        items.append(
            WorkItem(
                blocks={"posting_text": posting.block, "field_guide": guide, **shown},
                input_refs=adjudicate_refs(refs, own["read_a"], own["read_b"]),
            )
        )
        hashes[posting.content_hash] = own
    return items, hashes


def main(argv: Sequence[str]) -> int:
    settings = load_settings()
    task, flags = (argv[0] if argv else ""), set(argv[1:])
    if task not in ("read_posting", "reference_read", "adjudicate") or flags - {"--allow-missing"}:
        print(__doc__)
        return 2
    postings = load_postings(settings)
    if task == "adjudicate":
        items, hashes = adjudicate_items(settings, postings, "--allow-missing" in flags)
        save_refs(settings, postings, hashes)
    else:
        items = read_items(settings, postings, [0] if task == "read_posting" else [0, 1], task)
        save_refs(settings, postings)
    write_items(settings, task, items)
    print(f"{task}: {len(items)} items")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
