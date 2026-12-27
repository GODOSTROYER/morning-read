"""What every recorded pack contained, checked from committed files alone."""

import pytest

from evals import freeze_people, people_items
from morning_read.config import load_settings
from morning_read.model_client import TASKS, fixture_key, read_jsonl
from morning_read.schemas import ManifestRow, Person

SETTINGS = load_settings()


def manifest_problems(rows: list[ManifestRow]) -> list[str]:
    problems = []
    roles: dict[str, set[str]] = {}
    for row in rows:
        spec = TASKS[row.task]
        if sorted(row.blocks) != sorted(spec.blocks):
            problems.append(f"{row.pack_id}: blocks {row.blocks}")
        if row.role != spec.role:
            problems.append(f"{row.pack_id}: role {row.role}")
        if not row.canary_clean:
            problems.append(f"{row.pack_id}: canary")
        roles.setdefault(row.agent_run_id, set()).add(row.role)
    ids = [row.pack_id for row in rows]
    runs = [row.agent_run_id for row in rows]
    if len(set(ids)) != len(ids) or len(set(runs)) != len(runs):
        problems.append("a pack or run id appears twice")
    problems += [f"{run}: two roles" for run, held in sorted(roles.items()) if len(held) > 1]
    return problems


def test_every_pack_held_only_what_its_task_allows() -> None:
    rows = [ManifestRow.model_validate(row) for row in read_jsonl(SETTINGS.manifest)]
    assert manifest_problems(rows) == []
    named = {row.pack_id for row in rows}
    for path in sorted(SETTINGS.fixtures.glob("*/**/*.jsonl")):
        for fixture in read_jsonl(path):
            assert fixture["pack_id"] in named, f"{path}: pack not in the manifest"


GOOD = {"pack_id": "writer-0001", "task": "write_person", "role": "writer",
        "agent_run_id": "writer-run-0001", "prompt_version": "write_person@1",
        "blocks": ["card", "style"], "input_hashes": ["sha256:" + "a" * 64],
        "request_hash": "sha256:" + "b" * 64, "canary_clean": True, "group": 1}  # fmt: skip


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"blocks": ["card", "person_text", "style"]}, "blocks"),
        ({"canary_clean": False}, "canary"),
        ({"role": "judge"}, "two roles"),
        ({"pack_id": "writer-0001"}, "twice"),
    ],
)
def test_each_planted_breach_is_found(change: dict[str, object], expected: str) -> None:
    second = {**GOOD, "pack_id": "writer-0002", **change}
    rows = [ManifestRow.model_validate(row) for row in (GOOD, second)]
    assert any(expected in problem for problem in manifest_problems(rows))


def test_the_manifest_lists_exactly_what_was_recorded() -> None:
    """The hashes in a manifest row are those of the answers that name its pack."""
    seen: dict[str, set[str]] = {}
    for path in sorted(SETTINGS.fixtures.glob("*/**/*.jsonl")):
        for fixture in read_jsonl(path):
            seen.setdefault(fixture["pack_id"], set()).update(fixture["input_refs"].values())
    for row in (ManifestRow.model_validate(row) for row in read_jsonl(SETTINGS.manifest)):
        assert row.input_hashes == sorted(set(row.input_hashes))
        assert seen.get(row.pack_id, set()) <= set(row.input_hashes), row.pack_id
        if row.task in ("write_person", "read_person"):  # nothing was rejected in these
            assert seen[row.pack_id] == set(row.input_hashes), row.pack_id


def test_people_packs_carry_the_group_of_their_items() -> None:
    people = [Person.model_validate(row) for row in read_jsonl(SETTINGS.frozen / "people.jsonl")]
    built = {
        ("write_person", 0): [item for _, item in people_items.person_items(SETTINGS)],
        ("read_person", 0): freeze_people.read_person_items(people, SETTINGS),
        ("read_person", 1): freeze_people.repeat_items(people, SETTINGS),
    }
    groups = {
        fixture_key(task, f"{task}@1", item.input_refs, replicate): item.group
        for (task, replicate), items in built.items()
        for item in items
    }
    packs: dict[str, set[int | None]] = {}
    for task in ("write_person", "read_person"):
        for path in sorted((SETTINGS.fixtures / task).glob("*.jsonl")):
            for fixture in read_jsonl(path):
                packs.setdefault(fixture["pack_id"], set()).add(groups[fixture["key"]])
    rows = {row["pack_id"]: row["group"] for row in read_jsonl(SETTINGS.manifest)}
    assert packs and all(held == {rows[pack]} for pack, held in packs.items())


def test_nested_shards_are_not_exempt_from_manifest_checks(tmp_path, monkeypatch) -> None:
    import sys

    settings = load_settings({"MR_ROOT": str(tmp_path)})
    folder = settings.fixtures / "judge_fit" / "astra"
    folder.mkdir(parents=True)
    settings.manifest.write_text("")
    (folder / "5.jsonl").write_text('{"pack_id":"missing","input_refs":{}}\n')
    monkeypatch.setattr(sys.modules[__name__], "SETTINGS", settings)
    with pytest.raises(AssertionError, match="pack not in the manifest"):
        test_every_pack_held_only_what_its_task_allows()
