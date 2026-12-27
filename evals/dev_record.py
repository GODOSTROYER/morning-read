"""Isolated development grading. Only importer-validated, text-free records leave work/."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from evals import judge_items as judge
from evals.dev_rank import Pair, fitting_pool, labels
from morning_read import packs
from morning_read.capture import raw_text, removed_ids, stored_hash
from morning_read.config import SEED, Settings
from morning_read.fields.read import Posting
from morning_read.model_client import canonical_json, fixture_key, hash_text, read_jsonl, write_file
from morning_read.recordings import RecordingStore
from morning_read.schemas import JudgeGradeStored

STUDY = Path("experiments/dev-fit")
TASK = "judge_fit"


def side(main: Settings) -> Settings:
    return Settings(main.work / "dev-fit", "record")


def check_plan(pairs: Sequence[Pair], ids: Sequence[str], *, used: int) -> None:
    if any(i not in ids for i, _ in pairs) or len(set(pairs)) != len(pairs):
        raise ValueError("duplicate or out-of-partition question")
    if used < 0 or len(pairs) + used > judge.CAP:
        raise ValueError("judge budget exceeded")


def _budget(settings: Settings, phase: str) -> int:
    published = json.loads((settings.reports / "report.json").read_text("utf-8"))
    [planned] = {
        m["n"]
        for m in published["metrics"]
        if m["id"].startswith("judge.recordings.all_questions.")
    }
    if phase == "fit":
        return planned
    if phase != "audit":
        raise ValueError("unknown phase")
    first = read_jsonl(settings.root / STUDY / "fit.jsonl")
    return planned + sum(row["key"] is not None for row in first)


def setup(settings: Settings) -> Settings:
    isolated = side(settings)
    isolated.prompts.mkdir(exist_ok=True, parents=True)
    for name in ("LOCK.json", judge.JUDGE_FIT + ".md"):
        shutil.copyfile(settings.prompts / name, isolated.prompts / name)
    if not isolated.manifest.exists():
        # Keep identifiers distinct from the release. Only the public hashes are copied.
        isolated.fixtures.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(settings.manifest, isolated.manifest)
    return isolated


def prepare(settings: Settings, phase: str) -> tuple[list[Pair], list[packs.WorkItem]]:
    from evals.dev_rank import dev_rows, partition
    from evals.dev_study import locked, questions

    if phase == "fit":
        study, pairs = fitting_pool(settings)
    elif phase == "audit":
        study, _, old, new = locked(settings)
        pairs = questions(study, old, new)
    else:
        raise ValueError("unknown phase")
    original = list(dev_rows(read_jsonl(settings.frozen / "people.jsonl")))
    expected = partition(r["person_id"] for r in original)[int(phase == "audit")]
    check_plan(pairs, expected, used=_budget(settings, phase))
    if set(study.scene.panel.person_ids) != set(expected):
        raise ValueError("wrong development partition")
    isolated = setup(settings)
    fit_policy = judge.load_policy(settings)
    gone = removed_ids(settings)
    corpus = study.scene.corpus
    plain = labels(settings, study).plainly_bad
    requests = {}
    plan = []
    for person, opening in sorted(pairs):
        idx = corpus.index_of[opening]
        job = corpus.openings[idx]
        digest = job.content_hash
        key = None
        if plain[study.scene.panel.index_of[person], idx]:
            status = "plain"
        elif opening in gone or stored_hash(digest, settings) != digest:
            status = "unavailable"
        else:
            text = raw_text(digest, settings)
            if text is None:
                raise ValueError("posting disappeared during export")
            block = Posting(digest, text, job.title, job.location_text).block
            post = judge.PostingText(digest, block)
            question = judge.Asked(11 if phase == "fit" else 12, person, opening)
            item = judge.item_of(question, study.texts, {opening: post}, fit_policy)
            key = fixture_key(TASK, judge.JUDGE_FIT, item.input_refs)
            if key in requests:
                raise ValueError("distinct requested pairs have identical keys")
            requests[key] = item
            status = "asked"
        plan.append(dict(person=person, opening=opening, content=digest, key=key, status=status))
    path = isolated.work / (phase + ".jsonl")
    encoded = "".join(canonical_json(row) + "\n" for row in plan)
    if path.exists() and path.read_text("utf-8") != encoded:
        raise ValueError("development draw changed")
    write_file(path, encoded)
    return pairs, [
        requests[k] for k in sorted(requests, key=lambda k: judge.rank(SEED, "dev-fit", k))
    ]


def export(settings: Settings, phase: str = "fit") -> list[str]:
    isolated = side(settings)
    pairs, items = prepare(settings, phase)
    packs.write_items(isolated, TASK, items)
    plan = packs.plan(isolated, TASK, items, judge.JUDGE_FIT)
    if plan.items != len(items) or plan.within_cap != len(items):
        raise ValueError("incomplete draw")
    print(f"{phase} {len(pairs)} pairs, {plan}")
    ids = packs.export(isolated, TASK, items, judge.JUDGE_FIT)
    print("new packs", *ids)
    return ids


def committed_text(settings: Settings, relative: Path) -> str:
    return subprocess.check_output(
        ["git", "show", f"HEAD:{relative.as_posix()}"], cwd=settings.root
    ).decode()


def verify_snapshot(settings: Settings, phase: str) -> None:
    relative = STUDY / f"{phase}.jsonl"
    path = settings.root / relative
    if not path.is_file() or path.read_text("utf-8") != committed_text(settings, relative):
        raise ValueError("development records must match the committed copy")
    if (side(settings).work / f"{phase}.jsonl").is_file() and read_jsonl(path) != snapshot_rows(
        settings, phase
    ):
        raise ValueError(
            "development records differ from the original assignments or imported answers"
        )


def unanswered(state: packs._State, key: str) -> dict[str, Any]:
    if state.tries(key) < packs.MAX_TRIES:
        return {}
    return {"exhausted": state.rejected[key]}


def snapshot_rows(settings: Settings, phase: str) -> list[dict[str, Any]]:
    """Save grades, hashes and provenance only. Missing keys are never replaced."""
    if phase not in ("fit", "audit"):
        raise ValueError("unknown phase")
    isolated = side(settings)
    store = RecordingStore(isolated.fixtures)
    state = packs._State.load(isolated)
    plan = read_jsonl(isolated.work / (phase + ".jsonl"))
    manifest = {r["pack_id"]: r for r in read_jsonl(isolated.manifest)}
    rows = []
    for row in plan:
        detail = {}
        key = row["key"]
        if key is not None:
            fixture = store.find(TASK, key)
            if fixture is None:
                detail = unanswered(state, key)
            else:
                record = manifest[fixture.pack_id]
                grade = JudgeGradeStored.model_validate(fixture.response)
                if not (
                    record["canary_clean"]
                    and record["prompt_version"] == judge.JUDGE_FIT
                    and fixture.input_refs["posting"] == row["content"]
                    and fixture.input_refs["fit_policy"] == hash_text(judge.load_policy(settings))
                    and fixture.recorded_by == "codex-subagent"
                    and fixture_key(TASK, judge.JUDGE_FIT, fixture.input_refs) == key
                ):
                    raise ValueError("recording does not match study")
                detail = dict(
                    grade=grade.grade,
                    pack=fixture.pack_id,
                    request=record["request_hash"],
                    model=fixture.target_model,
                    effort=fixture.row()["effort"],
                    refs=fixture.input_refs,
                )
        rows.append(row | detail)
    return rows


def snapshot(settings: Settings, phase: str) -> None:
    rows = snapshot_rows(settings, phase)
    dest = settings.root / STUDY / (phase + ".jsonl")
    if dest.exists():
        before = read_jsonl(dest)
        if len(before) != len(rows) or any(
            not a.items() <= b.items() for a, b in zip(before, rows, strict=True)
        ):
            raise ValueError("would replace a previous assignment or grade")
    write_file(dest, "".join(canonical_json(row) + "\n" for row in rows))
