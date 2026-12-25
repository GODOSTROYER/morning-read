"""The contract for planted changes: what a module must export, where it goes, and `check`."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from evals import selftest
from evals.faults import HOOKS, BadModule, Context, load, registry
from morning_read import engine
from morning_read.config import load_settings
from morning_read.schemas import SelfTestChange

from ._engine_world import BASE, ROOT, model, small_scene

CONTRACT = (ROOT / "evals" / "planted_changes.md").read_text("utf-8")
EXAMPLE = re.search(r"```python\n(.*?)```", CONTRACT, re.S)
assert EXAMPLE is not None
GOOD = EXAMPLE[1]
CONTEXT = Context(small_scene(), BASE, 1)


def write(folder: Path, text: str, name: str = "my_change.py") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(text, "utf-8")
    return path


def test_the_example_in_the_contract_keeps_the_contract(tmp_path: Path) -> None:
    change = load(write(tmp_path, GOOD), after_freeze=True)
    made = change.transforms(CONTEXT)
    assert (change.id, change.kind, change.hooks, change.after_freeze) == ("my-change", "harmful", ("risk",), True)  # fmt: skip
    assert made.name == "my-change" and made.risk is not None


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('ID = "my-change"', 'ID = "other"', "file name"),
        ('KIND = "harmful"', 'KIND = "bad"', "KIND"),
        ('HOOKS = ("risk",)', 'HOOKS = ("gate",)', "HOOKS"),
        ('HOOKS = ("risk",)', 'HOOKS = "risk"', "HOOKS"),
        ('DESCRIPTION = "What it does, in one line"', "", "DESCRIPTION"),
        ("def make(context)", "def build(context)", "make is missing"),
        ('KIND = "harmful"', 'KIND = "harmful"\nUSES_CODE_LABELS = True', "sealed truth"),
    ],
)
def test_a_module_that_breaks_the_contract_is_refused(
    tmp_path: Path, old: str, new: str, message: str
) -> None:
    assert old in GOOD
    with pytest.raises(BadModule, match=message):
        load(write(tmp_path, GOOD.replace(old, new)), after_freeze=True)


@pytest.mark.parametrize(
    ("old", "new"),
    [("Transforms(ID,", 'Transforms("x",'), ("risk=risk)", "risk=risk, fields=dict)")],
)
def test_the_name_and_the_hooks_must_match(tmp_path: Path, old: str, new: str) -> None:
    change = load(write(tmp_path, GOOD.replace(old, new)), after_freeze=True)
    with pytest.raises(BadModule):
        change.transforms(CONTEXT)


def test_the_folder_decides_what_counts_as_later(tmp_path: Path) -> None:
    write(tmp_path, GOOD)
    write(tmp_path, "nonsense(", "_helper.py")
    write(tmp_path / "later", GOOD.replace("my-change", "a-later-one"), "a_later_one.py")
    found = registry(tmp_path, tmp_path / "later")
    assert [(c.id, c.after_freeze) for c in found] == [("a-later-one", True), ("my-change", False)]
    write(tmp_path / "later", GOOD)
    with pytest.raises(BadModule, match="used by two changes"):
        registry(tmp_path, tmp_path / "later")


def test_the_contract_names_no_first_change_and_covers_every_hook() -> None:
    text = CONTRACT.lower()
    for change in registry():
        assert change.id not in text and change.id.replace("-", " ") not in text
        assert change.description.lower() not in text
    # Words that would give away how one of the first nine works.
    for word in ("ceiling", "hybrid", "jitter", "newest", "newer", "oracle", "near tie", "noise"):
        assert word not in text, word
    assert all(f"| `{hook}` |" in CONTRACT for hook in HOOKS)
    kinds = SelfTestChange.model_fields["kind"].annotation
    assert all(f'"{kind}"' in CONTRACT for kind in kinds.__args__)  # type: ignore[union-attr]


# --- python -m evals.selftest check PATH ---


def check(path: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = selftest.check(load_settings({}), path)
    return code, capsys.readouterr().out


def test_check_accepts_a_change_that_does_something(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = check(write(tmp_path, GOOD.replace("return seen.risk", "return 1 - seen.risk")), capsys)  # fmt: skip
    assert code == 0
    assert out == "loads: yes\nruns: yes\nchanges at least one decision: yes\n"


def test_check_finds_a_change_that_does_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = check(write(tmp_path, GOOD), capsys)
    assert code == 1 and out.endswith("changes at least one decision: no\n")


def test_check_finds_errors_and_unseeded_noise(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = check(write(tmp_path, GOOD.replace("return seen.risk", "return 1 / 0")), capsys)
    assert code == 1 and "runs: no" in out and "ZeroDivisionError" in out
    noisy = "import numpy as np\n" + GOOD.replace(
        "return seen.risk", "return np.random.default_rng().random(len(seen.risk))"
    )
    code, out = check(write(tmp_path, noisy), capsys)
    assert code == 1 and "not seeded" in out
    code, out = check(write(tmp_path, "import nothing_like_this\n"), capsys)
    assert code == 1 and out.startswith("loads: no")


def test_a_decision_is_send_ask_or_hold() -> None:
    run = engine.run(small_scene(), BASE, model(n_unknown=1.5), 0.3, seed=1)
    found = selftest.decisions(run)
    assert (found == 3).sum() == run.sent.sum() > 0
    assert (found == 2).sum() == (run.ask_row >= 0).sum() > 0
    events = engine.ledger(run, "code", lambda event: None).events
    held = {(e.person_id, e.morning, e.opening_id) for e in events if e.stage == "gate_hold"}
    people, openings = run.slates.scene.panel.index_of, run.slates.scene.corpus.index_of
    assert held and all(found[people[p], m - 1, openings[o]] == 1 for p, m, o in held)
