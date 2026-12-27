"""The contract for planted changes: what a module must export, where it goes, and `check`."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from evals import pipeline, selftest
from evals.faults import FIRST, HOOKS, BadModule, Context, load, registry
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


# --- the rules of the contract that a program can check ---


def with_risk(line: str, top: str = "") -> str:
    """The example of the contract with another body, and lines above it."""
    assert GOOD.count("        return seen.risk  # one number per pair\n") == 1
    return top + GOOD.replace("return seen.risk  # one number per pair", line)


@pytest.mark.parametrize(
    ("top", "line", "named"),
    [
        ("from evals import pipeline\n", "return seen.risk", "evals"),
        ("import evals.card_prefs\n", "return seen.risk", "evals.card_prefs"),
        ("from .other import x\n", "return seen.risk", "relative"),
        ("import os\n", "return seen.risk", "os"),
        ("from pathlib import Path\n", "return seen.risk", "pathlib"),
        ("import time\n", "return seen.risk", "time"),
        ("import random\n", "return seen.risk", "random"),
        ("import importlib\n", "return seen.risk", "importlib"),
        ("from morning_read import corpus\n", "return seen.risk", "morning_read.corpus"),
        ("import morning_read.db\n", "return seen.risk", "morning_read.db"),
        ("import numpy.random\n", "return seen.risk", "numpy.random"),
        ("from numpy import load\n", "return seen.risk", "load"),
        ("import datetime as dt\n", "return seen.risk + dt.date.today().day", "today"),
        ("import datetime as dt\n", "return seen.risk + dt.datetime.now().day", "now"),
        ("import numpy as np\n", "return np.random.default_rng(1).random(9)", "random"),
        ("import numpy as np\n", "return np.loadtxt('x')", "loadtxt"),
        ("", "import os; return seen.risk", "os"),
        ("", "return open('evals/truth/cards.jsonl')", "open"),
        ("", "return __import__('os')", "__import__"),
        ("", "return eval('seen.risk')", "eval"),
        ("", "return getattr(seen, 'risk')", "getattr"),
        ("", "return seen.risk + hash('p0001')", "hash"),
        ("", "return seen.risk + id(seen)", "id"),
        ("", "return context.scene._memo", "_memo"),
        ("", "return seen.__class__", "__class__"),
        ("", "seen.ages.setflags(write=True); return seen.risk", "setflags"),
        ("", "seen.risk.flags.writeable = True; return seen.risk", "writeable"),
        ("from morning_read import engine\n", "engine.CODE['sent'] = 0; return seen.risk", "engine"),
    ],
)  # fmt: skip
def test_a_module_that_reaches_outside_the_contract_is_never_run(
    tmp_path: Path, top: str, line: str, named: str
) -> None:
    text = f"raise SystemExit('this module was run')\n{with_risk(line, top)}"
    with pytest.raises(BadModule, match=re.escape(named)) as refused:
        load(write(tmp_path, text), after_freeze=True)
    assert re.search(r"my_change\.py, line \d+", str(refused.value))


def test_what_the_contract_allows_is_accepted(tmp_path: Path) -> None:
    top = """from __future__ import annotations
import datetime as dt
import math
from collections.abc import Mapping
from dataclasses import dataclass
import numpy as np
import numpy.typing as npt
from morning_read import checks
from morning_read.hashing import number
from morning_read.schemas import MergedField
"""
    line = (
        "ages = seen.ages.copy(); ages[0] = 1; return seen.risk + number(ID, context.seed) / 2**70"
    )
    assert load(write(tmp_path, with_risk(line, top)), after_freeze=True).id == "my-change"


def test_the_registry_applies_the_rules(tmp_path: Path) -> None:
    write(tmp_path / "later", with_risk("return seen.risk", "from evals import pipeline\n"))
    with pytest.raises(BadModule, match="evals"):
        registry(tmp_path, tmp_path / "later")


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
    assert code == 1 and out.startswith("loads: no") and "random" in out
    counts = with_risk(
        "calls.append(1); return seen.risk * 0 + (len(calls) * 37 % 100) / 100", "calls = []\n"
    )
    code, out = check(write(tmp_path, counts), capsys)
    assert code == 1 and "not seeded" in out
    code, out = check(write(tmp_path, "import nothing_like_this\n"), capsys)
    assert code == 1 and out.startswith("loads: no")


def test_check_finds_a_choice_that_differs_between_processes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The order of a set of texts is fixed within one process and differs in the next."""
    line = (
        "rank = {name: n for n, name in enumerate(set(seen.opening_ids))}; "
        "return seen.risk * 0 + [rank[seen.opening_ids[o]] / 1000 for o in seen.opening]"
    )
    code, out = check(write(tmp_path, with_risk(line)), capsys)
    assert code == 1 and "runs: no" in out and "from one process to the next" in out


ALTERS = {
    "the check codes": "for codes in context.scene.check_codes(context.policy).values():\n        codes[:] = 0",
    "the fields": "for fields in context.scene.corpus.fields:\n        fields.pop('pay', None)",
    "the ages, from a hook": "",
}  # fmt: skip


def altering(how: str) -> str:
    if not ALTERS[how]:
        return with_risk("seen.ages[:] = 0; return 1 - seen.risk")
    return GOOD.replace("def make(context):\n", f"def make(context):\n    {ALTERS[how]}\n")


@pytest.mark.parametrize("how", ALTERS)
def test_check_finds_a_change_that_alters_the_stored_world(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], how: str
) -> None:
    code, out = check(write(tmp_path, altering(how)), capsys)
    assert code == 1 and "runs: no" in out and "altered what it was given" in out


@pytest.mark.parametrize("how", ALTERS)
def test_no_change_is_planted_that_alters_the_stored_world(tmp_path: Path, how: str) -> None:
    """The scored run shares one world between all changes."""
    change = load(write(tmp_path, altering(how)), after_freeze=True)
    with pytest.raises(BadModule, match="my-change altered what it was given"):
        selftest.plant(pipeline.invented_world(load_settings({})), change, 0.3)


# --- what the contract allows must load, and what it forbids must be found at run time ---


def test_a_later_module_with_a_dataclass_loads(tmp_path: Path) -> None:
    """F1: `dataclasses` looks the module up in `sys.modules` when annotations are strings."""
    top = "from __future__ import annotations\nfrom dataclasses import dataclass\n"
    text = with_risk("return seen.risk", top) + "\n\n@dataclass\nclass Pair:\n    x: int\n"
    assert load(write(tmp_path, text), after_freeze=True).id == "my-change"


STOPS = {
    "on import": "raise SystemExit(0)\n" + GOOD,
    "in make": GOOD.replace("def make(context):\n", "def make(context):\n    exit()\n"),
    "in a hook": with_risk("raise SystemExit(0)"),
}


@pytest.mark.parametrize("where", STOPS)
def test_a_module_that_stops_the_program_never_passes_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], where: str
) -> None:
    """F2: `exit()` must not end `check` with code 0 and without all three answers."""
    code, out = check(write(tmp_path, STOPS[where]), capsys)
    done = "loads" if where == "on import" else "runs"
    assert code == 1 and f"{done}: no" in out
    assert "changes at least one decision" not in out


def test_the_registry_refuses_a_module_that_stops_the_program(tmp_path: Path) -> None:
    """F2: `run`, `wide` and `power` load every module; none may end them with code 0."""
    write(tmp_path / "later", STOPS["on import"])
    with pytest.raises(BadModule, match=r"my_change\.py"):
        registry(tmp_path, tmp_path / "later")
    change = load(write(tmp_path / "hook", STOPS["in a hook"]), after_freeze=True)
    with pytest.raises(BadModule, match="my-change"):
        selftest.plant(pipeline.invented_world(load_settings({})), change, 0.3)


SHARED = {
    "through a name": "c = engine.CODE\n    c['gate_ask'] = c['sent']",
    "through a function": "operator.setitem(engine.CODE, 'gate_ask', engine.CODE['sent'])",
    "through a method of dict": "dict.update(engine.CODE, gate_ask=engine.CODE['sent'])",
}
SHARED_TOP = "import operator\nfrom morning_read import engine\n"


@pytest.fixture
def codes_kept() -> Iterator[None]:
    """A module that gets past the scan changes the real table; put it back for later tests."""
    kept = dict(engine.CODE)
    yield
    table = engine.CODE
    assert isinstance(table, dict)
    table.clear()
    table.update(kept)


@pytest.mark.parametrize("how", SHARED)
@pytest.mark.usefixtures("codes_kept")
def test_check_finds_a_change_to_what_a_module_holds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], how: str
) -> None:
    """F3: the scan sees only a change made straight on an imported name."""
    text = SHARED_TOP + GOOD.replace("def make(context):\n", f"def make(context):\n    {SHARED[how]}\n")  # fmt: skip
    code, out = check(write(tmp_path, text), capsys)
    assert code == 1 and "runs: no" in out and "CODE" in out


@pytest.mark.usefixtures("codes_kept")
def test_a_change_to_what_a_module_holds_on_import_is_refused(tmp_path: Path) -> None:
    text = SHARED_TOP + GOOD + "\nc = engine.CODE\nc['gate_ask'] = c['sent']\n"
    with pytest.raises(BadModule, match="CODE"):
        load(write(tmp_path, text), after_freeze=True)


@pytest.mark.usefixtures("codes_kept")
def test_a_hook_that_changes_what_a_module_holds_is_refused(tmp_path: Path) -> None:
    line = "operator.setitem(engine.CODE, 'gate_ask', engine.CODE['sent']); return seen.risk"
    change = load(write(tmp_path, with_risk(line, SHARED_TOP)), after_freeze=True)
    with pytest.raises(BadModule, match="CODE"):
        selftest.plant(pipeline.invented_world(load_settings({})), change, 0.3)


def test_base_must_decide_as_it_did_first_on_the_same_world(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F3: whatever an earlier change altered, a later base that decides otherwise is refused."""
    world = pipeline.invented_world(load_settings({}))
    change = load(write(tmp_path, GOOD), after_freeze=True)
    selftest.plant(world, change, 0.3)
    real = pipeline.run_policy

    def shifted(given: pipeline.World, policy: object, *args: object, **more: object) -> engine.Run:
        if args or more.get("lam") != 0.3:
            return real(given, policy, *args, **more)  # type: ignore[arg-type]
        return real(given, policy, **{**more, "lam": 0.0})  # type: ignore[arg-type]

    monkeypatch.setattr(pipeline, "run_policy", shifted)
    with pytest.raises(BadModule, match="base"):
        selftest.plant(world, change, 0.3)


def test_a_change_that_only_reads_the_world_runs(tmp_path: Path) -> None:
    """F4: reading a property that is filled on first use is not a change."""
    names = ("input_hash", "skills", "families", "companies", "content_of", "days", "ages")
    reads = "; ".join(f"context.scene.corpus.{name}" for name in names)
    reads += "; context.scene.panel.input_hash; context.scene.panel.view_person"
    text = GOOD.replace("def make(context):\n", f"def make(context):\n    {reads}\n")
    change = load(write(tmp_path, text), after_freeze=True)
    pair = selftest.plant(pipeline.invented_world(load_settings({})), change, 0.3)
    assert pair.new.stage.shape == pair.old.stage.shape


def test_check_says_nothing_about_another_module(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The author of the later changes may see nothing of the other files.

    `registry` took its folders when it was defined, so they are replaced there too: the broken
    files are where any look at the other modules would find them (self-test S11).
    """
    monkeypatch.setattr("evals.faults.LATER", tmp_path)
    monkeypatch.setattr(registry, "__defaults__", (FIRST, tmp_path))
    write(tmp_path, "SECRET(", "other.py")
    write(tmp_path, "print('SECRET')\nraise SystemExit('LOUD')\n", "loud.py")
    good = write(tmp_path, GOOD.replace("return seen.risk", "return 1 - seen.risk"))
    code, out = check(good, capsys)
    assert code == 0 and out.startswith("loads: yes")
    assert "other" not in out and "SECRET" not in out and "loud" not in out and "LOUD" not in out
    taken = next(iter(FIRST.glob("[a-z]*.py")))
    text = GOOD.replace("my-change", taken.stem.replace("_", "-"))
    code, out = check(write(tmp_path, text, taken.name), capsys)
    assert code == 1 and "already taken" in out and str(FIRST) not in out


@pytest.mark.parametrize("fast", [True, False])
def test_the_wide_command_writes_the_table_of_a_fresh_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fast: bool
) -> None:
    """Self-test S2: the command and the m6b comparison make the table by one function."""
    made: list[int | None] = []

    class Table:
        changes = ()

        def row(self) -> dict[str, str]:
            return {"made": "fresh"}

    def fresh(settings: object, changes: object, *, draws: int | None = None) -> Table:
        made.append(draws)
        return Table()

    def never(*args: object, **given: object) -> None:
        raise AssertionError("the command loads nobody outside selftest.wide")

    monkeypatch.setattr(selftest, "wide", fresh)
    monkeypatch.setattr(selftest, "registry", lambda: ())
    monkeypatch.setattr(pipeline, "load_world", never)
    monkeypatch.setattr(pipeline, "load_wide", never)
    if fast:
        monkeypatch.setenv("MR_FAST", "1")
    else:
        monkeypatch.delenv("MR_FAST", raising=False)
    out = tmp_path / "wide.json"
    assert selftest.main(["wide", "--out", str(out)]) == 0
    assert made == [selftest.FAST_DRAWS if fast else None]
    assert json.loads(out.read_text("utf-8")) == {"made": "fresh"}


def test_an_error_shows_only_the_module_and_the_package(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write(tmp_path, GOOD.replace("return seen.risk", "return 1 / 0"))
    code, out = check(path, capsys)
    assert code == 1 and "1 / 0" in out and "ZeroDivisionError" in out
    assert "evals" not in out.replace(str(path), "")


def test_a_decision_is_send_ask_or_hold() -> None:
    run = engine.run(small_scene(), BASE, model(n_unknown=1.5), 0.3, seed=1)
    found = selftest.decisions(run)
    assert (found == 3).sum() == run.sent.sum() > 0
    assert (found == 2).sum() == (run.ask_row >= 0).sum() > 0
    events = engine.ledger(run, "code", lambda event: None).events
    held = {(e.person_id, e.morning, e.opening_id) for e in events if e.stage == "gate_hold"}
    people, openings = run.slates.scene.panel.index_of, run.slates.scene.corpus.index_of
    assert held and all(found[people[p], m - 1, openings[o]] == 1 for p, m, o in held)
