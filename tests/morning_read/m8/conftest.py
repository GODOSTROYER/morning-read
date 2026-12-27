"""The full demo, served as in the first release's tests, and one way to act as a visitor."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest

from evals import build_judge_labels, build_labels
from morning_read import build_db
from morning_read.config import Settings
from morning_read.web import evidence
from morning_read.web.app import create_app
from morning_read.web.demo import Demo, load
from tests.morning_read.r1 import _world as first
from tests.morning_read.r1.conftest import REPORT, ROOT, Site, browser, serve

from . import _world

__all__ = ["browser"]

MANY = 100_000
"""Posts a minute for tests that are not about the limit."""


class Clock:
    """Time that a test moves."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture(scope="session")
def invented_demo() -> Demo:
    return _world.demo()


@pytest.fixture(scope="session")
def invented(invented_demo: Demo) -> Iterator[Site]:
    with serve(invented_demo, posts_a_minute=MANY) as url:
        yield Site("invented", url, _world.report(invented_demo), first.EVIDENCE)


@pytest.fixture(scope="session")
def committed_demo(tmp_path_factory: pytest.TempPathFactory) -> Demo:
    """What `make demo` serves: the database with code scores and recorded judge answers."""
    database = tmp_path_factory.mktemp("web") / "morning.sqlite"
    build_db.build(Settings(ROOT), database)
    build_labels.build(Settings(ROOT), database)
    build_judge_labels.build(Settings(ROOT), database)
    return load(Settings(ROOT), database)


@pytest.fixture(scope="session")
def committed(committed_demo: Demo) -> Iterator[Site]:
    report = json.loads(REPORT.read_text("utf-8")) if REPORT.is_file() else None
    with serve(committed_demo, posts_a_minute=MANY) as url:
        yield Site("committed", url, report, evidence.load(REPORT.parent))


@pytest.fixture(params=["invented", "committed"])
def site(request: pytest.FixtureRequest) -> Site:
    found: Site = request.getfixturevalue(request.param)
    return found


@dataclass
class Visitor:
    """Someone who uses the API as a program would, one person at a time."""

    client: Any
    person_id: str = "p0001"
    given: dict[str, Any] = field(default_factory=dict)

    def send(self, step: str = "edit", **body: Any) -> dict[str, Any]:
        answer = self.client.post(
            f"/api/morning/{self.person_id}/{step}", json={**self.given, **body}
        )
        assert answer.status_code == 200, answer.text
        found: dict[str, Any] = answer.json()
        self.given["visit"] = found["visit"]
        return found

    def say(self, message: str) -> dict[str, Any]:
        return self.send(message=message)


@pytest.fixture(scope="session")
def client(invented_demo: Demo) -> Any:
    from fastapi.testclient import TestClient

    return TestClient(create_app(invented_demo, posts_a_minute=MANY))


def app_client(demo: Demo, **given: Any) -> Any:
    from fastapi.testclient import TestClient

    return TestClient(create_app(demo, **given), raise_server_exceptions=False)


def visits(html: str) -> set[str]:
    return set(re.findall(r'visit=([^"&#]+)', html))


def form(client: httpx.Client | Any, path: str, body: Mapping[str, str]) -> Any:
    """What a browser does with a form: send it and follow where it leads."""
    return client.post(path, data=body, headers={"Accept": "text/html"}, follow_redirects=True)
