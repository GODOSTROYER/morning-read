"""What decides the numbers: one list for the wide panel, the self-test, the preference score and
the scored run, and the checks that rest on it.

`CORE` is everything between the committed files and a decision or a label. Each run adds its own
parts. A change to a listed file makes a committed result stale: `reports/wide.json`,
`reports/selftest.json` and `reports/report.json` hold the hash of every input, and the scored run
is also compared with the commit named in `evals/panel_use.jsonl`.

`prompts/LOCK.json` is listed by its path, so every check by git sees it, but its hash is that of
its entries without the judge's (`judge_fit@N`), which decide no number of the self-test. The one
permitted revision, `judge_fit@2` (MILESTONES section 5), comes after the self-test and must not
make it stale. The judge's entries have their own hash, `JUDGE_PROMPTS`, in every list that also
holds the judge's answers, so a scored report still records them and is stale when they change.

There is one exception, the owner's decision on audit 2 finding 116. When a posting is removed
after a scored run, the risk model, the self-test and every threshold that a result has used stay as
they were, because choosing them again would move a threshold after results were seen.

`tests/morning_read/m6a/test_inputs.py` follows the imports of each run. A project module that is
neither listed here nor in `EXCUSED` fails it. The versions of Python and of the libraries are not
listed; `uv.lock` pins them.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from evals import freeze
from evals.panel_use import NO_POLICY, PANEL_USE
from morning_read.corpus import edited_by_removal, file_hash
from morning_read.model_client import read_jsonl

WIDE: Final = "reports/wide.json"
SELFTEST: Final = "reports/selftest.json"
REPORT: Final = "reports/report.json"
SAMPLE: Final = "evals/label_sample.json"
REMOVALS: Final = "data/removals.jsonl"
PROMPT_LOCK: Final = "prompts/LOCK.json"
JUDGE_TASK: Final = "judge_fit"
JUDGE_PROMPTS: Final = f"{PROMPT_LOCK}#{JUDGE_TASK}"
"""Not a file: the hash of the judge's entries of `prompts/LOCK.json`, beside the files' hashes."""
_JUDGE_ANSWERS: Final = "fixtures/judge_fit"

CORE: Final = (
    "data/boards.yaml",
    "data/cities.yaml",
    "data/colleges.yaml",
    "data/frozen",
    REMOVALS,
    "data/skills.yaml",
    "evals/__init__.py",
    "evals/build_labels.py",
    "evals/card_prefs.py",
    "evals/fit_policy.md",
    "evals/pipeline.py",
    "evals/reference_checks.py",
    "evals/score.py",
    "evals/truth",
    "evals/verdict_rule.yaml",
    "fixtures/read_person",
    "policies",
    PROMPT_LOCK,  # hashed without the judge's entries: see `hashes`
    "src/morning_read/fields",
    "src/morning_read/prefs",
    *(
        f"src/morning_read/{name}.py"
        for name in (
            "__init__", "build_db", "checks", "config", "corpus", "db", "engine", "exposure",
            "gate", "hashing", "model_client", "mornings", "policies", "replay", "risk",
            "schemas", "search", "stats", "text", "world",
        )
    ),
)  # fmt: skip
"""What `evals.pipeline` makes its people, slates, labels and verdicts from."""

WIDE_INPUTS: Final = (*CORE, "evals/faults", "evals/selftest.py")
SELFTEST_INPUTS: Final = (*WIDE_INPUTS, freeze.FROZEN, WIDE)

_PEOPLE: Final = (
    "evals/freeze_people.py",
    "evals/make_people.py",
    "evals/people_items.py",
    "evals/score_prefs.py",
)
PREFS: Final = (
    *CORE,
    *_PEOPLE,
    "evals/messages.jsonl",
    "fixtures/read_message",
    "fixtures/write_person",
)
SCORED: Final = (
    *CORE,
    *_PEOPLE,
    freeze.FROZEN,
    "evals/effects.py",
    "evals/freeze_planted.py",
    "evals/human",
    "evals/judge_items.py",
    "evals/judge_labels.py",
    "evals/judge_plan.json",
    "evals/judge_plan.py",
    "evals/judge_quality.py",
    "evals/judged.py",
    "evals/labels_sample.py",
    "evals/metrics.py",
    "evals/planted.jsonl",
    "evals/planted.py",
    "evals/planted_tables.yaml",
    "evals/run.py",
    "evals/scored.py",
    "evals/secondary.py",
    "fixtures/judge_fit",
    "src/morning_read/labels/__init__.py",
    "src/morning_read/recordings.py",
    "src/morning_read/labels/grades.py",
    "src/morning_read/labels/packet.py",
    "src/morning_read/web/__init__.py",
    "src/morning_read/web/example.py",
)
"""`evals/label_sample.json` is not here: the first scored run writes it. `sample_problem` compares
it with its first committed version instead."""

EXCUSED: Final = {
    "evals.components": "copies rows from other reports, each made by its own command",
    "evals.freeze": "guards the closed files; it gives no number",
    "evals.inputs": "this list; a changed list changes the stored hashes by itself",
    "evals.invented": "makes the invented world, never a recorded one",
    "evals.panel_use": "keeps the record of use; it gives no number",
    "evals.report": "writes the numbers it is given",
    "evals.variances": "a command of its own that writes evals/measured_variances.json",
    "morning_read.capture": "reads the network and raw text; the runs read frozen files",
    "morning_read.cli": "only newest_prompt is used, which reads prompts/LOCK.json",
    "morning_read.packs": "makes and imports work for recording agents; the runs read the answers",
    "morning_read.web.report": "the shape of the report as the pages read it",
}
"""Project modules that a run imports and that decide none of its numbers, each with the reason.
Their own imports are not followed."""

EXCUSED_DATA: Final = {
    "data/demo_messages.jsonl": "the example messages of the demo, stored apart from every person",
    "fixtures/read_message": "for the database, only the answers to those example messages",
}
"""Committed files that `evals.pipeline` opens and that decide no number of the self-test."""


class Refused(Exception):
    """A result may not be made or published from the files as they stand."""


def files(root: Path, paths: Sequence[str]) -> Iterator[tuple[str, Path]]:
    """The files behind a list, by name relative to the root. Caches and hidden files are none."""
    for name in sorted(set(paths)):
        path = root / name
        found = sorted(path.rglob("*")) if path.is_dir() else [path]
        for one in found:
            parts = one.relative_to(root).parts
            if one.is_file() and not any(p == "__pycache__" or p.startswith(".") for p in parts):
                yield one.relative_to(root).as_posix(), one


def hashes(root: Path, paths: Sequence[str]) -> dict[str, str]:
    """The hash of every file in a list, which a result keeps to say what it was made from.

    `prompts/LOCK.json` counts without the judge's entries. They are `JUDGE_PROMPTS`, only in a
    list that also holds the judge's answers."""
    found = {
        name: _lock_hash(path, judge=False) if name == PROMPT_LOCK else file_hash(path)
        for name, path in files(root, paths)
    }
    if _judged(paths) and (root / PROMPT_LOCK).is_file():
        found[JUDGE_PROMPTS] = _lock_hash(root / PROMPT_LOCK, judge=True)
    return found


def _judged(paths: Sequence[str]) -> bool:
    """Whether a list holds both the prompt lock and the judge's answers."""
    return listed(PROMPT_LOCK, paths) and listed(_JUDGE_ANSWERS, paths)


def _lock_hash(path: Path, *, judge: bool) -> str:
    """Of the judge's entries of the prompt lock, or of all the others. A lock that is not a JSON
    object counts as a whole on both sides, so that no edit to it goes unseen."""
    content = path.read_bytes()
    try:
        lock = json.loads(content)
    except ValueError:
        lock = None
    if not isinstance(lock, dict):
        return _hash(content)
    chosen = {k: v for k, v in lock.items() if (k.partition("@")[0] == JUDGE_TASK) == judge}
    return _hash(json.dumps(chosen, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def listed(name: str, paths: Sequence[str]) -> bool:
    """Whether a file, by its path from the root, is in a list."""
    return any(name == one or name.startswith(f"{one}/") for one in paths)


def differing(root: Path, stored: Mapping[str, str], paths: Sequence[str]) -> list[str]:
    """Files of a list that are not as `stored` has them: edited, added or gone."""
    now = hashes(root, paths)
    then = {
        name: value
        for name, value in stored.items()
        if listed(name, paths) or (name == JUDGE_PROMPTS and _judged(paths))
    }
    return sorted(name for name in now.keys() | then.keys() if now.get(name) != then.get(name))


def stale(root: Path) -> list[str]:
    """Results of the self-test that were not made from the inputs as they stand, with the files
    that differ. A file without hashes counts as stale: nothing says what it was made from. After
    a scored run, a removal alone does not count."""
    problems = []
    removed = removed_after_scoring(root)
    for name, paths, command in (
        (WIDE, WIDE_INPUTS, "python -m evals.selftest wide"),
        (SELFTEST, SELFTEST_INPUTS, "python -m evals.selftest run --date ..."),
    ):
        stored = _stored(root, name)
        if stored is None:
            continue
        changed = differing(root, stored, paths)
        if changed and not (removed and _removed_since(root, stored, paths)):
            shown = ", ".join(changed[:5]) + (
                f" and {len(changed) - 5} more" if changed[5:] else ""
            )
            problems.append(
                f"{name} was not made from its inputs as they stand ({shown}): {command}"
            )
    return problems


# --------------------------------------------------------------------------------------
# A posting removed after a scored run
# --------------------------------------------------------------------------------------


def removed_after_scoring(root: Path, *, removal_only: bool = True) -> tuple[str, ...]:
    """The openings removed since the evaluation people were scored, if nothing else that decides
    the self-test has changed. Use removal_only=False for write guards. An unrelated edit
    must invalidate the result, but must never allow overwriting a scored fit.

    "Scored" means a line in `evals/panel_use.jsonl` with a policy. The state at scoring is what
    the self-test was made from, or without one, the committed report. A new round after a second
    freeze has a new self-test, so older removals no longer count.
    """
    path = root / PANEL_USE
    if not path.is_file() or all(use["policy"] == NO_POLICY for use in read_jsonl(path)):
        return ()
    stored = _stored(root, SELFTEST)
    if stored is not None:
        return _removed_since(root, stored, SELFTEST_INPUTS if removal_only else (REMOVALS,))
    scored = _scored_report(root)
    return (
        ()
        if scored is None
        else _removed_since(root, scored["input_hashes"], CORE if removal_only else (REMOVALS,))
    )


@dataclass(frozen=True)
class Kept:
    """What later results take over from the scored ones after a removal."""

    removed: tuple[str, ...]
    thresholds: Mapping[str, Mapping[str, Any]]
    """By label source: `risk` by stated risk, and `similarity_cutoff`. A threshold that is not
    here has been used by no committed result. It is chosen in the ordinary way, once."""
    input_hashes: Mapping[str, str]
    """Of `CORE`, at the time of the scored result."""


def kept(root: Path) -> Kept | None:
    """The thresholds to keep, if a posting was removed after scoring. Each is taken from the
    newest committed result that used it: the report, or before the first report the self-test."""
    removed = removed_after_scoring(root)
    if not removed:
        return None
    found: dict[str, dict[str, Any]] = {}
    hashes_then: Mapping[str, str] = {}
    for name in (SELFTEST, REPORT):  # the newer one last
        text = _shown(root, "HEAD", name)
        if text is None:
            continue
        result = json.loads(text)
        scored = result.get("scored")
        used = {"code"} if name == SELFTEST else _label_sources(result)
        if scored is not None and not _removed_since(root, scored["input_hashes"], CORE):
            continue  # of an earlier round, with other rules
        for source in sorted(used):
            if scored is None or not scored["thresholds"].get(source, {}).get("risk"):
                raise Refused(
                    "a posting was removed after scoring, so the thresholds must stay as scored, "
                    f"but the committed {name} does not hold its threshold for {source} labels"
                )
        if scored is None:  # a report from before the first scored run
            continue
        for source, one in scored["thresholds"].items():
            mine = found.setdefault(source, {"risk": {}, "similarity_cutoff": None})
            mine["risk"] |= one["risk"]
            if one.get("similarity_cutoff") is not None:
                mine["similarity_cutoff"] = one["similarity_cutoff"]
        hashes_then = scored["input_hashes"]
    return Kept(removed, found, {k: v for k, v in hashes_then.items() if listed(k, CORE)})


def _label_sources(report: Mapping[str, Any]) -> set[str]:
    """Label sources for which a report has a result about mornings."""
    return {
        row["label_source"]
        for row in report["metrics"]
        if row["id"] == "bad_morning_rate"
        and row["value"] is not None
        and row["label_source"] in ("code", "full")
    }


def _stored(root: Path, name: str) -> Mapping[str, str] | None:
    path = root / name
    if not path.is_file():
        return None
    scored = json.loads(path.read_text("utf-8")).get("scored") or {}
    found: Mapping[str, str] = scored.get("input_hashes") or {}
    return found


def _scored_report(root: Path) -> Mapping[str, Any] | None:
    """From the last commit, since a run writes over the file."""
    text = _shown(root, "HEAD", REPORT)
    found: Mapping[str, Any] | None = None if text is None else json.loads(text).get("scored")
    return found


def _removed_since(root: Path, stored: Mapping[str, str], paths: Sequence[str]) -> tuple[str, ...]:
    """The openings removed since the state in `stored`, if that explains every difference."""
    changed = differing(root, stored, paths)
    if REMOVALS not in changed or not all(
        edited_by_removal(name) and (root / name).is_file() for name in changed
    ):
        return ()
    versions = freeze.commits(root, REMOVALS)
    texts = (_shown(root, commit, REMOVALS) for commit in versions)
    before = next((t for t in texts if t is not None and _hash(t) == stored[REMOVALS]), None)
    if before is None:
        return ()
    then, now = set(before.splitlines()), set((root / REMOVALS).read_bytes().splitlines())
    if not then < now:
        return ()
    return tuple(sorted(json.loads(line)["opening_id"] for line in now - then))


def _hash(content: bytes) -> str:
    """As `corpus.file_hash`, for a file of an earlier commit."""
    return "sha256:" + hashlib.sha256(content).hexdigest()


def _shown(root: Path, commit: str, name: str) -> bytes | None:
    """A file as committed, or None if that commit does not have it."""
    done = subprocess.run(["git", "-C", str(root), "show", f"{commit}:{name}"], capture_output=True)
    return done.stdout if done.returncode == 0 else None


def check(root: Path) -> None:
    """Refuse if a closed file is not as frozen, or if number 1 is from another state of the code
    than the numbers that would stand beside it."""
    problems = [f"{name} is not as it was frozen" for name in freeze.changed(root)]
    problems += stale(root)
    if problems:
        raise Refused("\n".join(problems))


def check_sample(root: Path) -> None:
    """Refuse if the draw for people's grades is no longer the first one that was committed. It is
    history: written after the first scored run, and never drawn again."""
    if not (root / ".git").exists():  # no history: `scored_commit` has refused already
        return
    first = freeze.first_commit(root, SAMPLE)
    if first is None:
        return
    drawn = _shown(root, first, SAMPLE)
    path = root / SAMPLE
    if not path.is_file() or path.read_bytes() != drawn:
        raise Refused(f"{SAMPLE} is not as first committed in {first[:7]}: restore it from there")
