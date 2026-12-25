"""How long a visitor waits: the 95th percentile of 50 runs, on the committed corpus."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import Any

from morning_read.web.demo import Demo

from .conftest import MANY, Visitor, app_client
from .test_controls import ALL
from .test_try import POSTING

RUNS = 10 if os.environ.get("MR_FAST") == "1" else 50


def slowest_of_most(work: Callable[[int], Any]) -> float:
    taken = []
    for n in range(RUNS):
        start = time.perf_counter()
        work(n)
        taken.append(time.perf_counter() - start)
    return sorted(taken)[max(0, -(-95 * RUNS // 100) - 1)]


def test_the_controls_answer_in_five_seconds(committed_demo: Demo) -> None:
    client = app_client(committed_demo, posts_a_minute=MANY)

    def one(n: int) -> None:
        assert client.post("/api/replay", json=ALL[(n * 37) % 120]).status_code == 200

    assert slowest_of_most(one) < 5


def test_an_edit_answers_in_one_second(committed_demo: Demo) -> None:
    client = app_client(committed_demo, posts_a_minute=MANY)
    ids = sorted(committed_demo.people)

    def one(n: int) -> None:
        said = ["I can't move cities", "Kochi", "remote only", "Pune also works"][n % 4]
        Visitor(client, ids[n * 4 % len(ids)]).say(said)

    assert slowest_of_most(one) < 1


def test_a_paste_answers_in_five_seconds(committed_demo: Demo) -> None:
    client = app_client(committed_demo, posts_a_minute=MANY)

    def one(n: int) -> None:
        body = {"person": sorted(committed_demo.people)[n], "text": POSTING}
        assert client.post("/api/try", json=body).status_code == 200

    assert slowest_of_most(one) < 5
