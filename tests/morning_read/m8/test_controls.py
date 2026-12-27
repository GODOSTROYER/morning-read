"""The five controls: effects and counts, never a verdict."""

from __future__ import annotations

import itertools
import os
import re
from pathlib import Path
from typing import Any

import pytest

from morning_read.policies import RISK_LEVELS
from morning_read.web import explore
from morning_read.web.demo import NEW, OLD, Demo
from tests.morning_read.r1._page import read
from tests.morning_read.r1.conftest import Site

from . import _world
from .conftest import app_client

ALL = [
    {"unknown": u, "experience": e, "risk": r, "daily": d, "repeat": w}
    for u, e, r, d, w in itertools.product(
        ("flag", "hold"), ("0", "1"), [f"{100 * level:.0f}" for level in RISK_LEVELS],
        ("1", "2", "3"), ("1", "14"),
    )
]  # fmt: skip
TODAY = {"unknown": "flag", "experience": "0", "risk": "10", "daily": "3", "repeat": "14"}
VERDICT = re.compile(r"SHIP|BLOCK|NOT ENOUGH EVIDENCE|NO CHANGE|Secondary:|\bverdict\b", re.I)
LABEL = "Exploratory: one of 120 combinations on the same people, not a release verdict"


def without_label(text: str) -> str:
    assert LABEL in text
    return text.replace(LABEL, "")


def test_no_combination_shows_a_verdict_word(client: Any, invented_demo: Demo) -> None:
    assert len(ALL) == 120
    chosen = ALL[::12] if os.environ.get("MR_FAST") == "1" else ALL
    for settings in chosen:
        found = client.post("/api/replay", json=settings)
        assert found.status_code == 200, found.text
        assert not VERDICT.search(without_label(found.text)), settings
        assert not {"verdict", "result"} & set(found.json())
        page = client.get("/changes/explore", params=settings).text
        assert not VERDICT.search(without_label(read(page).words)), settings
        rows = found.json()
        words = read(page).words
        assert f"{rows['not_judged']} of {rows['changed']} changed jobs not judged" in words
        applies = settings | {"risk": "10"} == TODAY
        assert ("stated risk does not apply" in words) != applies
        assert ("stated risk does not apply" in (rows["note"] or "")) != applies
        for name in ("bad_jobs", "good_jobs"):
            shown = re.findall(rf'data-explored="{name}/value">([^<]+)<', page)
            assert shown == [rows["effects"][name]["shown"]]


def test_the_effects_are_those_of_the_comparison(client: Any, invented_demo: Demo) -> None:
    """The looser rule through the controls sends what the policy file sends."""
    found = client.post("/api/replay", json=TODAY | {"experience": "1"}).json()
    old, new = invented_demo.ruled[OLD].run, invented_demo.ruled[NEW].run
    assert old is not None and new is not None
    tested = [p.person_id for p in invented_demo.people.values() if p.split == "evaluate"]
    who = invented_demo.scene.panel.indices(tested)
    moved = (old.first_sent[who] >= 0) != (new.first_sent[who] >= 0)
    assert found["changed"] == int(moved.sum()) > 0
    assert found["same_as"] == {"id": NEW, "href": "/changes"}
    assert found["sent"] == {"today": int(old.sent[who].sum()), "chosen": int(new.sent[who].sum())}
    same = client.post("/api/replay", json=TODAY).json()
    assert same["changed"] == 0 and same["same_as"]["id"] == OLD


def test_a_shipped_change_is_linked_and_others_are_not(client: Any) -> None:
    get = lambda s: client.get("/changes/explore", params=s).text  # noqa: E731
    main = lambda text: text[text.index("<main") :]  # noqa: E731
    assert 'href="/changes">See its page' in main(get(TODAY | {"experience": "1"}))
    assert "See its page" not in main(get(TODAY | {"unknown": "hold"}))


def test_jobs_nobody_judged_are_counted_and_give_no_score_before_the_report() -> None:
    demo = _world.demo(with_report=False)
    tested = {p.person_id for p in demo.people.values() if p.split == "evaluate"}
    demo.labels = {pair: label for pair, label in demo.labels.items() if pair[0] not in tested}
    client = app_client(demo)
    found = client.post("/api/replay", json=TODAY | {"unknown": "hold"}).json()
    assert found["changed"] == found["not_judged"] > 0
    assert found["effects"] is None and found["effects_note"] == "not yet run"
    page = read(client.get("/changes/explore", params=TODAY | {"unknown": "hold"}).text).words
    n = found["changed"]
    assert f"{n} of {n} changed jobs not judged" in page and "not yet run" in page


@pytest.mark.parametrize("wrong", [{"risk": "11"}, {"daily": "4"}, {"unknown": "<b>"}, {"repeat": ""}, {"experience": "0.5"}])  # fmt: skip
def test_other_settings_are_refused_plainly(client: Any, wrong: dict[str, str]) -> None:
    answer = client.post("/api/replay", json=TODAY | wrong)
    assert answer.status_code == 422 and "Choose" in answer.json()["message"]
    page = client.get("/changes/explore", params=TODAY | wrong)
    assert page.status_code == 200 and "Choose" in page.text and "<b>" not in page.text


def test_the_form_is_on_the_change_page(invented: Site) -> None:
    html = invented.get("/changes").text
    controls = html[html.index('id="controls"') :].split("</form>")[0]
    names = re.findall(r'<select id="[^"]+" name="([^"]+)"', controls)
    assert names == list(TODAY) == list(explore.CONTROLS)
    assert controls.count("<option") == 2 + 2 + 5 + 3 + 2


def test_the_risk_level_picks_its_own_limit_from_the_calibration_people(
    invented_demo: Demo,
) -> None:
    limits = [invented_demo.limit_at(level) for level in RISK_LEVELS]
    assert limits[1] == invented_demo.limit
    known = [-1.0 if limit is None else limit for limit in limits]
    assert known == sorted(known) and len(set(known)) > 1


def test_the_page_says_so_without_a_model() -> None:
    from tests.morning_read.r1 import _world as first

    client = app_client(first.demo(with_model=False, with_report=False))
    assert "not in this copy yet" in client.get("/changes/explore").text
    assert client.post("/api/replay", json=TODAY).status_code == 503
    assert client.get("/try").status_code == 200
    assert Path(explore.__file__).is_file()
