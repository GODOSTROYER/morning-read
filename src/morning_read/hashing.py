"""One canonical form for hashes and for order, shared by modules that may not import the model
client. `canonical_json` gives the same text as `model_client.canonical_json`; a test checks it.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> str:
    """Sorted keys, no spaces, no escaping of non-ASCII text."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def hash_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def hash_json(value: Any) -> str:
    return hash_text(canonical_json(value))


def number(*parts: object) -> int:
    """A 64-bit number fixed by its parts: for ties, shuffles and seeded choices.

    It depends on nothing else, so neither the order of people nor who else is in the panel can
    change it.
    """
    text = "|".join(map(str, parts))
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")
