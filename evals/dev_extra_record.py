"""Record fresh fitting questions without opening the reserved answer shards."""

from __future__ import annotations

import json
import shutil
from collections.abc import Sequence
from typing import Any

from evals import dev_rank
from evals import dev_record as dr
from evals import judge_items as judge
from morning_read import packs
from morning_read.capture import raw_text, removed_ids, stored_hash
from morning_read.config import SEED, Settings
from morning_read.fields.read import Posting
from morning_read.model_client import canonical_json, fixture_key, hash_text, read_jsonl, write_file
from morning_read.recordings import RecordingStore
from morning_read.schemas import JudgeGradeStored

TASK = dr.TASK
GROUP = 13
PUBLIC = dr.STUDY / "extra.jsonl"


def side(settings: Settings) -> Settings:
    return Settings(settings.work / "dev-extra", "record")


def setup(settings: Settings) -> Settings:
    isolated = side(settings)
    isolated.prompts.mkdir(parents=True, exist_ok=True)
    for name in ("LOCK.json", judge.JUDGE_FIT + ".md"):
        shutil.copyfile(settings.prompts / name, isolated.prompts / name)
    if not isolated.manifest.exists():
        isolated.fixtures.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(dr.side(settings).manifest, isolated.manifest)
    return isolated


def _check_draw(
    settings: Settings, ids: Sequence[str], draw: Sequence[tuple[str, str, str]]
) -> None:
    study = settings.root / dr.STUDY
    fit = read_jsonl(study / "fit.jsonl")
    if len(ids) != 20 or len(set(ids)) != 20 or set(ids) != {r["person"] for r in fit}:
        raise ValueError("expected the original fitting people")
    report = json.loads((study / "reports/report.json").read_text("utf-8"))
    assigned = report["coverage"]["audit"]["assigned"]
    if type(assigned) is not int or assigned < 0:
        raise ValueError("invalid prior assignment count")
    pairs = [(p, j) for p, j, _ in draw]
    dr.check_plan(pairs, ids, used=dr._budget(settings, "audit") + assigned)
    old = {(r["person"], r["opening"]) for r in fit}
    seen = {(r["person"], r["content"]) for r in fit}
    for person, opening, content in draw:
        if (person, opening) in old or (person, content) in seen:
            raise ValueError("repeated fitting question")
        seen.add((person, content))


def _encode(rows: list[dict[str, Any]]) -> str:
    return "".join(canonical_json(row) + "\n" for row in rows)


def export(settings: Settings) -> list[str]:
    from evals.dev_extra import locked

    study, pairs = locked(settings)
    panel, corpus = study.scene.panel, study.scene.corpus
    draw = [(p, j, corpus.openings[corpus.index_of[j]].content_hash) for p, j in sorted(pairs)]
    _check_draw(settings, panel.person_ids, draw)
    private = side(settings).work / PUBLIC.name
    if not settings.raw.is_dir() or ((settings.root / PUBLIC).exists() and not private.is_file()):
        raise ValueError("recording requires the original private workspace")
    plain = dev_rank.labels(settings, study).plainly_bad
    policy = judge.load_policy(settings)
    gone = removed_ids(settings)
    requests = {}
    rows = []
    for person, opening, digest in draw:
        idx = corpus.index_of[opening]
        key = None
        if plain[panel.index_of[person], idx]:
            status = "plain"
        elif opening in gone or stored_hash(digest, settings) != digest:
            status = "unavailable"
        else:
            text = raw_text(digest, settings)
            if text is None:
                raise ValueError("posting disappeared during export")
            job = corpus.openings[idx]
            block = Posting(digest, text, job.title, job.location_text).block
            posting = judge.PostingText(digest, block)
            question = judge.Asked(GROUP, person, opening)
            item = judge.item_of(question, study.texts, {opening: posting}, policy)
            key = fixture_key(TASK, judge.JUDGE_FIT, item.input_refs)
            if key in requests:
                raise ValueError("duplicate request key")
            requests[key] = item
            status = "asked"
        rows.append(dict(person=person, opening=opening, content=digest, key=key, status=status))
    encoded = _encode(rows)
    if private.exists() and private.read_text("utf-8") != encoded:
        raise ValueError("follow-up draw changed")
    isolated = setup(settings)
    items = [requests[k] for k in sorted(requests, key=lambda k: judge.rank(SEED, "dev-fit", k))]
    plan = packs.plan(isolated, TASK, items, judge.JUDGE_FIT)
    if plan.items != len(items) or plan.within_cap != len(items):
        raise ValueError("incomplete draw")
    write_file(private, encoded)
    packs.write_items(isolated, TASK, items)
    return packs.export(isolated, TASK, items, judge.JUDGE_FIT)


def _snapshot_rows(settings: Settings) -> list[dict[str, Any]]:
    isolated = side(settings)
    private = isolated.work / PUBLIC.name
    if not private.is_file():
        raise ValueError("missing private assignments")
    rows = read_jsonl(private)
    store = RecordingStore(isolated.fixtures)
    state = packs._State.load(isolated)
    manifest = {r["pack_id"]: r for r in read_jsonl(isolated.manifest)}
    for row in rows:
        if set(row) != {"person", "opening", "content", "key", "status"}:
            raise ValueError("unexpected private assignment fields")
        key = row["key"]
        if key is None:
            continue
        fixture = store.find(TASK, key)
        if fixture is None:
            row.update(dr.unanswered(state, key))
            continue
        record = manifest[fixture.pack_id]
        refs = fixture.input_refs
        if not (
            record["canary_clean"]
            and record["group"] == GROUP
            and record["prompt_version"] == judge.JUDGE_FIT
            and fixture.recorded_by == "codex-subagent"
            and refs["posting"] == row["content"]
            and refs["fit_policy"] == hash_text(judge.load_policy(settings))
            and fixture_key(TASK, judge.JUDGE_FIT, refs) == key
        ):
            raise ValueError("recording does not match follow-up")
        row.update(
            grade=JudgeGradeStored.model_validate(fixture.response).grade,
            pack=fixture.pack_id,
            request=record["request_hash"],
            model=fixture.target_model,
            effort=fixture.row()["effort"],
            refs=refs,
        )
    return rows


def snapshot(settings: Settings, phase: str) -> None:
    if phase != "extra" or not settings.raw.is_dir():
        raise ValueError("only the follow-up recording workspace may take snapshots")
    rows = _snapshot_rows(settings)
    dest = settings.root / PUBLIC
    if dest.exists():
        before = read_jsonl(dest)
        if len(before) != len(rows) or any(
            not a.items() <= b.items() for a, b in zip(before, rows, strict=True)
        ):
            raise ValueError("would replace a previous assignment or grade")
    write_file(dest, _encode(rows))


def verify_snapshot(settings: Settings, phase: str) -> None:
    if phase != "extra":
        raise ValueError("unknown phase")
    path = settings.root / PUBLIC
    if not path.is_file() or path.read_text("utf-8") != dr.committed_text(settings, PUBLIC):
        raise ValueError("follow-up records must match the committed copy")
    private = side(settings).work / PUBLIC.name
    if private.is_file() and read_jsonl(path) != _snapshot_rows(settings):
        raise ValueError("records differ from original assignments or imported answers")
