"""What goes to the judge: the order of the groups, the cap, the skips and the repeats."""

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import settings as limits
from hypothesis import strategies as st

from evals import judge_items
from evals.judge_items import Asked, JudgeWork, PostingText, build, grades
from morning_read import packs
from morning_read.config import Settings, load_settings
from morning_read.model_client import TASKS, canonical_json, hash_text, read_jsonl

SETTINGS = load_settings()
POLICY = judge_items.load_policy(SETTINGS)
PEOPLE = {f"p{n:04d}": f"2. person: I am number {n}." for n in range(1, 201)}
JOBS = {
    f"job{n:03d}": PostingText(hash_text(f"raw {n}"), f"We need somebody for desk {n}.")
    for n in range(400)
}
Row = tuple[int, str, str]


def slate(group: int, first: int, last: int, start: int = 0, size: int = 15) -> list[Row]:
    return [
        (group, f"p{n:04d}", f"job{(n * 7 + k + start) % 400:03d}")
        for n in range(first, last + 1)
        for k in range(size)
    ]


FULL = [
    *slate(1, 1, 16, 200, 10),
    *slate(3, 1, 120, 100, 1),
    *slate(4, 1, 80, 300, 1),
    *slate(5, 1, 120),
    *slate(6, 121, 200),
    *slate(7, 1, 120, 5),
    *slate(8, 121, 200, 5),
    *slate(9, 1, 200, 10),
]


def run(lists: list[Row], bad: set[tuple[str, str]] | None = None, **kwargs: int) -> JudgeWork:
    return build(lists, PEOPLE, JOBS, POLICY, bad or set(), **kwargs)


def kept(work: JudgeWork) -> dict[int, int]:
    return {row.group: row.kept for row in work.counts}


def test_only_the_three_blocks_go_out() -> None:
    assert set(TASKS["judge_fit"].blocks) == {"person_text", "posting_text", "fit_policy"}
    work = run(FULL)
    for one, item in zip(work.asked, work.items, strict=True):
        assert dict(item.blocks) == {
            "person_text": PEOPLE[one.person_id],
            "posting_text": JOBS[one.opening_id].text,
            "fit_policy": POLICY,
        }
        assert item.input_refs["posting"] == JOBS[one.opening_id].content_hash
        assert (item.group, item.replicate) == (one.group, one.replicate)


def test_a_pack_states_the_shortest_quote_that_import_takes(config: Settings) -> None:
    words = {1: "one", 2: "two", 3: "three", 4: "four"}
    least = words[TASKS["judge_fit"].quote_words]
    [pack_id] = packs.export(config, "judge_fit", run(slate(1, 1, 1, size=3)).items, "judge_fit@1")
    pack = json.loads((config.packs / f"{pack_id}.json").read_text("utf-8"))
    rule = pack["answer_schema"]["properties"]["quote"]["description"]
    assert f"at least {least} consecutive whole words" in rule.lower()
    assert f"shorter than {least} words" in rule and "at most 25" in rule
    assert "neighbouring words on the same line" in rule


def test_groups_fill_in_order_and_the_last_ones_are_cut() -> None:
    work = run(FULL)
    assert len(work.asked) == judge_items.CAP == 4000
    # 160 + 100 + 120 + 80 + 1,800 + 1,200 leave 540; group 7 adds 5 new jobs a person, 600.
    assert kept(work) == {1: 160, 2: 100, 3: 120, 4: 80, 5: 1800, 6: 1200, 7: 540, 8: 0, 9: 0}
    cut = {row.group: row.cut for row in work.counts}
    assert cut[7] == 60 and cut[8] == 400 and cut[9] == 1000 and work.cap_bound
    assert "pay-unstated-holds" not in work.table() and "4000 of at most 4000" in work.table()
    again = {row.group: row.already for row in work.counts}
    assert again[7] == 1200  # ten of the fifteen are on the first slate as well


def test_nothing_is_cut_below_the_cap() -> None:
    work = run([row for row in FULL if row[0] <= 6])
    assert not work.cap_bound and len(work.asked) == 3460


def test_a_cut_group_loses_pairs_at_random_and_not_by_person() -> None:
    work = run(FULL)
    left = {one.person_id for one in work.asked if one.group == 7}
    assert len(left) > 110


def test_plainly_bad_pairs_are_skipped_on_slates_only() -> None:
    bad = {(person, job) for group, person, job in FULL if group in (3, 5) and person < "p0011"}
    work = run([row for row in FULL if row[0] <= 6], bad)
    groups = {row.group: row for row in work.counts}
    assert groups[5].plainly_bad == 150 and groups[5].kept == 1650
    assert groups[3].plainly_bad == 0 and groups[3].kept == 120
    asked = {one[1:3] for one in work.asked if one.group in (2, 5, 6)}
    assert not asked & bad


def test_repeats_are_kept_slate_pairs_asked_again_in_other_packs() -> None:
    work = run(FULL)
    repeats = [one for one in work.asked if one.group == 2]
    assert len(repeats) == len(set(repeats)) == 100
    assert {one.replicate for one in repeats} == {1}
    first = {one[1:3] for one in work.asked if one.group in (5, 6)}
    assert {one[1:3] for one in repeats} <= first
    assert set(Counter(one.person_id for one in repeats).values()) == {5}
    assert {one.replicate for one in work.asked if one.group != 2} == {0}
    # Adding later groups changes nothing about them.
    fewer = run([row for row in FULL if row[0] <= 6])
    assert {one for one in fewer.asked if one.group == 2} == set(repeats)


def test_repeats_need_both_slates_and_cannot_be_given() -> None:
    assert 2 not in kept(run(slate(1, 1, 16)))
    with pytest.raises(ValueError, match="group 6 is missing"):
        run(slate(5, 1, 10))
    for group in (0, 2, 11):
        with pytest.raises(ValueError, match="cannot be given"):
            run([(group, "p0001", "job001")])


def test_a_pair_without_text_is_counted_and_left_out() -> None:
    work = run([*slate(1, 1, 2), (1, "p0001", "gone"), (1, "p9999", "job001")])
    [row] = work.counts
    assert (row.given, row.no_text, row.kept) == (32, 2, 30)


def test_the_order_is_random_and_does_not_depend_on_the_input_order() -> None:
    work = run(FULL)
    assert work.asked == run(list(reversed(FULL))).asked
    assert work.asked != run(FULL, seed=1).asked
    one_person = [one.group for one in work.asked if one.person_id == "p0001" and not one.replicate]
    assert one_person != sorted(one_person)


@given(
    st.lists(
        st.tuples(st.sampled_from([1, 3, 4, 5, 6, 7, 8, 9, 10]), st.integers(1, 30), st.integers(0, 30)),
        max_size=120,
    ),
    st.integers(0, 80),
    st.sets(st.tuples(st.integers(1, 30), st.integers(0, 30)), max_size=60),
)  # fmt: skip
@limits(deadline=None, max_examples=150)
def test_rules_hold_for_any_lists(
    rows: list[tuple[int, int, int]], cap: int, bad: set[tuple[int, int]]
) -> None:
    lists = [(5, "p0001", "job000"), (6, "p0002", "job000")]
    lists += [(g, f"p{p:04d}", f"job{j:03d}") for g, p, j in rows]
    plain = {(f"p{p:04d}", f"job{j:03d}") for p, j in bad}
    work = run(lists, plain, cap=cap)
    assert len(work.asked) == len(work.items) <= cap
    assert len({one[1:] for one in work.asked}) == len(work.asked)
    for one in work.asked:
        assert one.group < 5 or one[1:3] not in plain
    for row in work.counts:
        assert row.given == row.plainly_bad + row.already + row.no_text + row.kept + row.cut
    # A cut group means that nothing after it was kept, repeats aside.
    order = [row for row in work.counts if row.group != 2]
    cut_from = next((n for n, row in enumerate(order) if row.cut), len(order))
    assert all(row.kept == 0 for row in order[cut_from + 1 :])


@pytest.fixture
def config(tmp_path: Path) -> Settings:
    (tmp_path / "prompts").symlink_to(SETTINGS.prompts)
    return replace(SETTINGS, root=tmp_path)


def test_the_plan_prints_every_group(config: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    from typer.testing import CliRunner

    from morning_read.cli import app

    packs.write_items(config, "judge_fit", run(FULL).items)
    monkeypatch.setenv("MR_ROOT", str(config.root))
    result = CliRunner().invoke(app, ["packs", "plan", "--task", "judge_fit"])
    assert result.exit_code == 0, result.output
    assert "within cap: 4000" in result.output
    for group, count in kept(run(FULL)).items():
        if count:
            assert f"group {group}: {count} items, {count} within the cap" in result.output


def test_a_pack_holds_one_person_and_never_a_repeat_beside_its_first(config: Settings) -> None:
    work = run([row for row in FULL if row[1] < "p0021" or row[1] > "p0190"])
    ids = packs.export(config, "judge_fit", work.items, "judge_fit@1")
    for pack_id in ids:
        pack = json.loads((config.packs / f"{pack_id}.json").read_text("utf-8"))
        mapping = json.loads((config.packs / f"{pack_id}.map.json").read_text("utf-8"))
        assert pack["shared_blocks"].keys() == {"person_text", "fit_policy"}
        assert len(pack["items"]) <= 15
        assert len({place["replicate"] for place in mapping["items"].values()}) == 1


def test_grades_are_found_again(config: Settings) -> None:
    work = run(slate(1, 1, 1, size=3))
    [pack_id] = packs.export(config, "judge_fit", work.items, "judge_fit@1")
    config.answers.mkdir(parents=True)
    good = {"grade": 3, "cannot_tell": False, "quote": "We need somebody", "why": "It suits."}
    unsure = {"grade": None, "cannot_tell": True, "quote": None, "why": "It says too little."}
    broken = {**good, "quote": "not in the text"}
    content = {
        "pack_id": pack_id,
        "agent_run_id": pack_id.replace("judge-", "judge-run-"),
        "answers": {"i01": good, "i02": unsure, "i03": broken},
    }
    (config.answers / f"{pack_id}.json").write_text(canonical_json(content), "utf-8")
    packs.import_answers(config, "judge_fit", "2026-12-25")
    found = grades(config, work)
    first, second, third = (found[one] for one in work.asked)
    assert first and first.grade == 3
    assert second and second.cannot_tell
    assert third is None
    assert isinstance(work.asked[0], Asked)


# --- committed answers ---


def test_the_recorded_planted_grades_are_complete() -> None:
    pairs = judge_items.load_planted(SETTINGS)
    if not pairs:
        pytest.skip("evals/planted.jsonl is not there yet: the planted-writer packs are open")
    found = grades(SETTINGS, judge_items.planted_work(SETTINGS))
    if not any(found.values()):
        pytest.skip("no planted pair is judged yet: judge packs of group 1 are open")
    manifest = [row for row in read_jsonl(SETTINGS.manifest) if row["task"] == "judge_fit"]
    assert manifest and all(row["canary_clean"] for row in manifest)
    assert all(row["blocks"] == ["fit_policy", "person_text", "posting_text"] for row in manifest)
    assert len(found) == 160
