"""A posting removed after a scored run (the owner's decision on audit 2 finding 116).

The next report keeps every threshold that a result has used, and says so. Everything here happens
in a git repository made for the test, on invented people and postings.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from evals import components, freeze, inputs, pipeline, report, run
from evals.judge_labels import Judge
from evals.panel_use import PANEL_USE, add_line
from morning_read import gate
from morning_read.config import Settings
from morning_read.model_client import read_jsonl
from morning_read.schemas import PanelUse
from tests.morning_read.m7a import _rehearsal as made
from tests.morning_read.m7a._rehearsal import DRAWS, SETTINGS

DATE = "2027-01-10"


class Copy:
    """A repository after the self-test. The scored run is the real one, with fewer draws."""

    def __init__(self, root: Path, patch: pytest.MonkeyPatch) -> None:
        self.settings: Settings = replace(SETTINGS, root=root)
        self.root, self.patch = root, patch
        self.judge: Judge = made.judge()
        self.gone = [min(row.opening_id for row in made.world().scene.corpus.openings)]
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        for name in freeze.CLOSED:
            self.write(name, "closed\n")
        self.write("data/frozen/openings.jsonl", "one\ntwo\n")
        self.write("data/frozen/LOCK.json", "2\n")
        self.write(inputs.REMOVALS, "")
        self.commit()
        freeze.add_entry(root, at=DATE, reason="a test")
        self.commit()
        self.lam = pipeline.calibrate(made.world(), "base")
        test = {
            "freeze": 1, "changes": [], "caught_by_rule": 0, "caught_by_statistics": 0,
            "harmful_shipped": 0, "harmless_blocked": 0, "n_harmful": 0, "n_harmless": 0,
            "scored": {
                "input_hashes": inputs.hashes(root, inputs.SELFTEST_INPUTS),
                "thresholds": {"code": {"risk": {"0.10": self.lam}}},
            },
        }  # fmt: skip
        self.write(inputs.SELFTEST, json.dumps(test))
        use = PanelUse(date=DATE, commit="abc1234", policy="base", label_source="code", reason="t")
        add_line(root, use)
        self.commit()

        evaluation = run.evaluation
        for module in (run, report):
            patch.setattr(module, "load_settings", lambda: self.settings)
            patch.setattr(module, "read_lock", lambda _: SimpleNamespace(corpus_kind="public"))
        patch.setattr(run, "build", partial(run.build, draws=DRAWS))
        patch.setattr(run, "evaluation", lambda s: replace(evaluation(s), synthetic=False, sample=None))  # fmt: skip
        patch.setattr(run, "load_judge", lambda _: self.judge)
        patch.setattr(run, "load_variants", lambda _: None)
        patch.setattr(components, "rows", lambda _: [])
        patch.setattr(pipeline, "load_world", lambda *_: made.world())

    def write(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")

    def commit(self) -> None:
        who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]  # fmt: skip
        for command in (["add", "-A"], ["commit", "-qm", "a step"]):
            subprocess.run(["git", "-C", str(self.root), *who, *command], check=True)

    def score(self) -> dict[str, Any]:
        before = len(read_jsonl(self.root / PANEL_USE))
        run.main(["--reason", "a test", "--date", DATE])
        assert len(read_jsonl(self.root / PANEL_USE)) > before
        found: dict[str, Any] = json.loads((self.root / inputs.REPORT).read_text("utf-8"))
        return found

    def remove(self) -> None:
        lines = [json.dumps({"opening_id": one, "removed_at": DATE}) + "\n" for one in self.gone]
        self.write(inputs.REMOVALS, "".join(lines))
        self.write("data/frozen/openings.jsonl", "two\n")
        self.write("data/frozen/LOCK.json", "1\n")
        self.patch.setattr(pipeline, "load_world", lambda *_: made.after_removal(self.gone))
        self.commit()

    def count_choices(self) -> list[float]:
        """The stated risk of every threshold that `pipeline.calibrate` chooses from now on."""
        chosen: list[float] = []

        def choose(risks: Any, bad: Any, alpha: float) -> float | None:
            chosen.append(alpha)
            return gate.choose_lambda(risks, bad, alpha)

        self.patch.setattr(pipeline, "gate", SimpleNamespace(choose_lambda=choose))
        return chosen


@pytest.fixture
def copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Copy:
    return Copy(tmp_path, monkeypatch)


def rows(data: dict[str, Any], name: str) -> dict[str, dict[str, Any]]:
    return {row["label_source"]: row for row in data["metrics"] if row["id"] == name}


def test_the_renewed_report_keeps_the_thresholds_and_says_so(copy: Copy) -> None:
    first = copy.score()
    thresholds = first["scored"]["thresholds"]
    assert set(thresholds) == {"code", "full"}
    assert thresholds["code"]["risk"]["0.10"] == copy.lam
    assert first["scored"]["input_hashes"] == inputs.hashes(copy.root, inputs.SCORED)
    assert rows(first, run.REMOVED) == {}
    copy.commit()

    copy.remove()
    chosen = copy.count_choices()
    copy.patch.setattr(run.m, "similarity_cutoff", lambda *_: pytest.fail("chosen again"))
    assert report.main([]) == 1  # a new result needs a scored run, as before
    again = copy.score()
    assert chosen == []
    assert again["scored"]["thresholds"] == thresholds
    assert inputs.removed_after_scoring(copy.root) == tuple(copy.gone)
    shown = rows(again, "base.threshold")
    assert {source: row["value"] for source, row in shown.items()} == {
        source: one["risk"]["0.10"] for source, one in thresholds.items()
    }
    told = rows(again, run.REMOVED)["none"]
    assert (told["value"], told["unit"], told["status"]) == (1, "postings", "ok")
    for word in ("risk model", "threshold", "self-test", "before the removal"):
        assert word in told["reason"]
    assert "**Postings removed after scoring:** 1, " in (copy.root / "reports" / "report.md").read_text("utf-8")  # fmt: skip

    stored = (copy.root / inputs.REPORT).read_bytes()
    copy.commit()
    assert report.main([]) == 0  # the same bytes, also once the new report is the committed one
    assert (copy.root / inputs.REPORT).read_bytes() == stored and chosen == []


def test_before_the_first_report_only_unused_thresholds_are_chosen(copy: Copy) -> None:
    """The self-test has used the one threshold by code. The judge's is chosen now, once."""
    copy.remove()
    chosen = copy.count_choices()
    first = copy.score()
    thresholds = first["scored"]["thresholds"]
    assert thresholds["code"]["risk"]["0.10"] == copy.lam
    assert rows(first, run.REMOVED)["none"]["value"] == 1
    assert 0.10 in chosen  # with the judge's labels
    copy.commit()

    chosen.clear()
    copy.gone = sorted(row.opening_id for row in made.world().scene.corpus.openings)[:2]
    copy.remove()  # one more
    again = copy.score()
    assert chosen == [] and again["scored"]["thresholds"] == thresholds
    assert rows(again, run.REMOVED)["none"]["value"] == 2


def test_the_threshold_by_code_is_not_chosen_before_the_first_report(copy: Copy) -> None:
    copy.remove()
    copy.patch.setattr(run, "load_judge", lambda _: None)
    chosen = copy.count_choices()
    copy.score()
    assert 0.10 not in chosen


def test_with_another_change_too_nothing_is_scored(
    copy: Copy, capsys: pytest.CaptureFixture[str]
) -> None:
    copy.remove()
    copy.write("src/morning_read/engine.py", "fixed\n")
    copy.commit()
    copy.patch.setattr(pipeline, "load_world", lambda *_: pytest.fail("people were loaded"))
    assert run.main(["--reason", "a test"]) == 1
    assert "src/morning_read/engine.py" in capsys.readouterr().out


def test_a_report_that_lost_its_thresholds_stops_the_run(
    copy: Copy, capsys: pytest.CaptureFixture[str]
) -> None:
    first = copy.score()
    del first["scored"]
    copy.write(inputs.REPORT, json.dumps(first))
    copy.commit()
    copy.remove()
    lines = (copy.root / PANEL_USE).read_bytes()
    copy.patch.setattr(pipeline, "load_world", lambda *_: pytest.fail("people were loaded"))
    assert run.main(["--reason", "a test"]) == 1
    assert "does not hold its threshold" in capsys.readouterr().out
    assert (copy.root / PANEL_USE).read_bytes() == lines
