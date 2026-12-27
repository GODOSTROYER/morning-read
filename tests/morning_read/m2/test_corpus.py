"""Choosing, freezing, checking and removing, on invented openings in a temporary folder."""

import contextlib
import hashlib
import json
import re
import sqlite3
import subprocess
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from morning_read import capture, cli, corpus
from morning_read.config import SEED, Settings
from morning_read.corpus import Candidate
from morning_read.schemas import Opening, RoleFamily

ROOT = Path(__file__).resolve().parents[3]
DATE = "2026-12-25"


def opening(number: int, company: str = "", kind: str = "public") -> Opening:
    company = company or f"Company {number % 40}"
    ats = "lever" if kind == "public" else "invented"
    board = company.lower().replace(" ", "-")
    return Opening.model_validate(
        {
            "opening_id": f"{ats}:{board}:{number:05}",
            "ats": ats,
            "board": board,
            "company": company,
            "title": f"Invented Engineer {number}",
            "location_text": "Bengaluru, India",
            "url": f"https://example.invalid/{number}",
            "published_at": f"2026-{1 + number % 11:02}-15",
            "published_is_last": False,
            "captured_at": DATE,
            "last_seen_live_at": DATE,
            "content_hash": f"sha256:{number:064x}",
            "synthetic": kind == "invented",
        }
    )


def store(root: Path, rows: list[Opening], kind: corpus.Kind = "public") -> Settings:
    """A corpus as it is, whether or not it keeps the rules, with the boards it came from."""
    settings = Settings(root)
    boards: dict[str, list[dict[str, str]]] = {}
    for ats, board, company in sorted({(r.ats, r.board, r.company) for r in rows}):
        boards.setdefault(ats, []).append({"board": board, "company": company})
    settings.data.mkdir(parents=True, exist_ok=True)
    (settings.data / "boards.yaml").write_text(json.dumps(boards))
    corpus.write_corpus(settings, rows, kind, DATE)
    return settings


def frozen(root: Path, count: int, kind: corpus.Kind = "public") -> Settings:
    return store(root, [opening(n, kind=kind) for n in range(count)], kind)


# --------------------------------------------------------------------------------------
# Choosing
# --------------------------------------------------------------------------------------


def candidates(india: int, abroad: int, big: int = 0) -> list[Candidate]:
    families: tuple[RoleFamily, ...] = ("software", "software", "data_ml", "product", "gtm")
    found = [
        Candidate(opening(n, "Big" if n < big else ""), families[n % 5], n < india)
        for n in range(india + abroad)
    ]
    return found


def test_the_corpus_is_640_in_india_and_60_outside() -> None:
    pool = candidates(900, 300, big=200)
    chosen = corpus.choose(pool, SEED).openings
    abroad = {c.opening.opening_id for c in pool if not c.in_india}
    assert len(chosen) == 700
    assert sum(o.opening_id in abroad for o in chosen) == 60
    companies = Counter(o.company for o in chosen)
    assert max(companies.values()) <= 56 and companies["Big"] > 40
    assert [o.opening_id for o in chosen] == sorted(o.opening_id for o in chosen)


def test_families_are_sampled_in_proportion_after_the_cap() -> None:
    pool = candidates(1000, 0)
    choice = corpus.choose(pool, SEED)
    family = {c.opening.opening_id: c.family for c in pool}
    counts = Counter(family[o.opening_id] for o in choice.openings)
    assert counts == {"software": 256, "data_ml": 128, "product": 128, "gtm": 128}
    assert choice.after_cap == {"software": 400, "data_ml": 200, "product": 200, "gtm": 200}


def test_the_cap_follows_the_actual_size() -> None:
    chosen = corpus.choose(candidates(500, 20, big=150), SEED).openings
    top = Counter(o.company for o in chosen)["Big"]
    assert 100 * top <= 8 * len(chosen)
    assert 100 * (top + 1) > 8 * (len(chosen) - 1)  # and no smaller than it has to be


def test_openings_outside_india_count_towards_the_cap() -> None:
    """A company already at its cap in India gets no further place among the 60."""
    india = [Candidate(opening(n, "Big" if n < 300 else ""), "software", True) for n in range(800)]
    abroad = [Candidate(opening(n, "Big"), "software", False) for n in range(800, 1000)]
    choice = corpus.choose([*india, *abroad], SEED)
    companies = Counter(o.company for o in choice.openings)
    assert 100 * companies["Big"] <= 8 * len(choice.openings)
    in_india = {c.opening.opening_id for c in india}
    taken = sum(o.company == "Big" and o.opening_id in in_india for o in choice.openings)
    assert choice.abroad == choice.cap - taken


def test_places_left_over_go_to_the_largest_remainders() -> None:
    families: list[RoleFamily] = [*["software"] * 339, *["gtm"] * 337, *["product"] * 324]  # type: ignore[list-item]
    pool = [Candidate(opening(n), family, True) for n, family in enumerate(families)]
    choice = corpus.choose(pool, SEED)
    # 640 of 1,000 is 216.96, 215.68 and 207.36: both places go to the first two.
    assert choice.chosen == {"gtm": 216, "product": 207, "software": 217}


def test_the_choice_depends_on_the_seed_and_not_on_the_order() -> None:
    pool = candidates(900, 100)
    first = corpus.choose(pool, SEED).openings
    assert corpus.choose(pool[::-1], SEED).openings == first
    assert corpus.choose(pool, SEED + 1).openings != first


def test_two_openings_with_the_same_content_count_once() -> None:
    pool = candidates(20, 0)
    twin = pool[0].opening.model_copy(update={"opening_id": "lever:company-0:zz"})
    chosen = corpus.choose([*pool, Candidate(twin, "software", True)], SEED, cap=99).openings
    assert "lever:company-0:zz" not in {o.opening_id for o in chosen}


# --------------------------------------------------------------------------------------
# Freezing a snapshot
# --------------------------------------------------------------------------------------


def snapshot_root(tmp_path: Path) -> Settings:
    settings = Settings(tmp_path)
    settings.data.mkdir()
    for name in ("cities.yaml", "title_families.yaml"):
        (settings.data / name).write_bytes((ROOT / "data" / name).read_bytes())
    settings.data.joinpath("boards.yaml").write_text(
        "lever:\n  - {board: tools, company: Invented Tools}\n"
    )
    places = ["Bengaluru", "Pune; London", "London", "Remote", "Mumbai", "Delhi", "Pune", "Paris"]
    titles = [
        "Backend Engineer",
        "Data Analyst",
        "Product Manager",
        "Engineer",
        "Recruiter",
        "SDE",
        "Developer",
        "Chef",
    ]
    postings = [
        {
            "id": f"a{n}",
            "text": title,
            "createdAt": 1797638400000 + (30 * 86400000 if title == "SDE" else 0),
            "hostedUrl": f"https://example.invalid/a{n}",
            "categories": {"location": place},
            "description": "" if title == "Developer" else f"<p>Entirely invented posting {n}.</p>",
        }
        for n, (place, title) in enumerate(zip(places, titles, strict=True))
    ]
    capture.capture(settings, DATE, lambda url: postings if url.endswith("skip=0") else [])
    return settings


def test_freeze_keeps_family_titles_in_known_places(tmp_path: Path) -> None:
    settings = snapshot_root(tmp_path)
    report = corpus.freeze(settings, DATE, SEED, cap=99)
    rows = corpus.read_openings(settings)
    # Not a3 (place unknown), a4 (no family) a5 (published after the capture) a6 (no text) or a7 (abroad, no family).
    assert [row.opening_id for row in rows] == [
        "lever:tools:a0",
        "lever:tools:a1",
        "lever:tools:a2",
    ]
    assert {row.company for row in rows} == {"Invented Tools"}
    assert {row.last_seen_live_at for row in rows} == {DATE}
    assert all(capture.raw_text(row.content_hash, settings) for row in rows)
    assert "invented posting" not in (settings.frozen / "openings.jsonl").read_text("utf-8")
    assert report.in_india == 5
    lock = corpus.read_lock(settings)
    assert (lock.corpus_kind, lock.target_met, lock.n_openings) == ("public", False, 3)
    assert corpus.read_removals(settings) == []


def test_a_frozen_corpus_is_never_frozen_again(tmp_path: Path) -> None:
    settings = snapshot_root(tmp_path)
    corpus.freeze(settings, DATE, SEED, cap=99)
    with pytest.raises(ValueError, match="already frozen"):
        corpus.freeze(settings, DATE, SEED, cap=99)
    with pytest.raises(ValueError, match="no capture"):
        corpus.freeze(Settings(tmp_path / "other"), DATE, SEED)


def test_a_removed_opening_never_comes_back(tmp_path: Path) -> None:
    settings = snapshot_root(tmp_path)
    (settings.data / "removals.jsonl").write_text(
        json.dumps({"opening_id": "lever:tools:a0", "removed_at": DATE}) + "\n"
    )
    corpus.freeze(settings, DATE, SEED, cap=99)
    assert "lever:tools:a0" not in {row.opening_id for row in corpus.read_openings(settings)}


# --------------------------------------------------------------------------------------
# mr corpus-verify
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "count", "passes", "target_met"),
    [
        ("public", 700, True, True),
        ("public", 600, True, True),
        ("public", 599, True, False),
        ("public", 400, True, False),
        ("public", 399, False, False),
        ("invented", 120, True, False),
        ("invented", 119, False, False),
        ("invented", 121, False, False),
    ],
)
def test_floors(
    tmp_path: Path, kind: corpus.Kind, count: int, passes: bool, target_met: bool
) -> None:
    settings = frozen(tmp_path, count, kind)
    result = corpus.verify(settings)
    assert (result.problems == []) is passes, result.problems
    assert corpus.read_lock(settings).target_met is target_met
    missed = any("MISSED" in note for note in result.notes)
    assert missed is (kind == "public" and not target_met)


def edit(change: Callable[[dict[str, object]], object]) -> Callable[[Settings], None]:
    def apply(settings: Settings) -> None:
        path = settings.frozen / "openings.jsonl"
        rows = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
        change(rows[0])
        path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows))

    return apply


def relocked(change: Callable[[Settings], None]) -> Callable[[Settings], None]:
    """An edit made with the lock brought up to date, so that only the rule can catch it."""

    def apply(settings: Settings) -> None:
        change(settings)
        lock = json.loads((settings.frozen / "LOCK.json").read_text("utf-8"))
        lock["files"]["openings.jsonl"] = corpus.file_hash(settings.frozen / "openings.jsonl")
        (settings.frozen / "LOCK.json").write_text(json.dumps(lock))

    return apply


def locked(**changes: object) -> Callable[[Settings], None]:
    def apply(settings: Settings) -> None:
        path = settings.frozen / "LOCK.json"
        path.write_text(json.dumps({**json.loads(path.read_text("utf-8")), **changes}))

    return apply


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (edit(lambda row: row.update(title="Other")), "does not match LOCK.json"),
        (lambda s: (s.frozen / "extra.jsonl").write_text(""), "not in LOCK.json"),
        (lambda s: (s.frozen / "openings.jsonl").unlink(), "missing"),
        *(
            (relocked(edit(lambda row, key=key: row.pop(key))), key)  # type: ignore[misc]
            for key in ("opening_id", "url", "published_at", "content_hash", "last_seen_live_at")
        ),
        (relocked(edit(lambda row: row.update(opening_id="lever:company-0:99999"))), "order"),
        (relocked(edit(lambda row: row.update(content_hash=f"sha256:{1:064x}"))), "content_hash"),
        (relocked(edit(lambda row: row.update(published_at="2026-12-26"))), "after the capture"),
        *(
            (relocked(edit(lambda row, key=key, day=day: row.update({key: day}))), "day of the")  # type: ignore[misc]
            for key in ("captured_at", "last_seen_live_at")
            for day in ("2001-01-01", "2026-12-26", "2030-01-01")
        ),
        (relocked(edit(lambda row: row.update(company="Nobody"))), "not in boards.yaml"),
        (relocked(edit(lambda row: row.update(synthetic=True))), "marked wrongly"),
        (locked(n_openings=649), "LOCK.json says 649"),
        (locked(target_met=False), "target_met"),
        (
            lambda s: s.data.joinpath("removals.jsonl").write_text(
                json.dumps({"opening_id": opening(7).opening_id, "removed_at": DATE}) + "\n"
            ),
            "was removed and is back",
        ),
    ],
)
def test_each_breach_is_found(
    tmp_path: Path, change: Callable[[Settings], None], expected: str
) -> None:
    settings = frozen(tmp_path, 650)
    change(settings)
    assert any(expected in problem for problem in corpus.verify(settings).problems)


def test_a_company_above_8_percent_is_found(tmp_path: Path) -> None:
    for count, ok in ((52, True), (53, False)):  # 8% of 650 is 52
        rows = [opening(n, "Big" if n < count else f"C {n}") for n in range(650)]
        settings = store(tmp_path / str(count), rows)
        assert (corpus.verify(settings).problems == []) is ok


def test_an_empty_morning_is_found(tmp_path: Path) -> None:
    rows = [opening(n).model_copy(update={"published_at": "2026-12-23"}) for n in range(650)]
    problems = corpus.verify(store(tmp_path, rows)).problems
    assert len([p for p in problems if "no opening" in p]) == 2


def test_a_new_frozen_file_can_be_locked_and_a_changed_one_cannot(tmp_path: Path) -> None:
    settings = frozen(tmp_path, 650)
    (settings.frozen / "people.jsonl").write_text("{}\n")
    assert corpus.lock_new_files(settings) == ["people.jsonl"]
    assert corpus.verify(settings).problems == []
    (settings.frozen / "people.jsonl").write_text('{"a":1}\n')
    with pytest.raises(ValueError, match="does not match"):
        corpus.lock_new_files(settings)


def test_the_committed_corpus_passes() -> None:
    settings = Settings(ROOT)
    if not (settings.frozen / "LOCK.json").exists():
        pytest.skip("no corpus yet")
    assert corpus.verify(settings).problems == []


# --------------------------------------------------------------------------------------
# mr remove
# --------------------------------------------------------------------------------------


def lines(path: Path, *rows: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


class Boards:
    """One Lever board with 12 postings, served over HTTP with an ETag."""

    def __init__(self) -> None:
        self.postings = [
            {
                "id": f"job-{n}",
                "text": f"Engineer {n}",
                "createdAt": 1797638400000,
                "hostedUrl": f"https://example.invalid/lever:tools:job-{n}/x",
                "categories": {"location": "Pune", "team": f"Team {n} only"},
                "description": f"<p>Wholly invented duty number {n}.</p>",
            }
            for n in range(12)
        ]

    def get(self, settings: Settings) -> capture.PoliteGet:
        def reply(request: httpx.Request) -> httpx.Response:
            found = self.postings if request.url.params["skip"] == "0" else []
            tag = f'"{len(found)}-{request.url.params["skip"]}"'
            if request.headers.get("If-None-Match") == tag:
                return httpx.Response(304)
            return httpx.Response(200, json=found, headers={"ETag": tag})

        client = httpx.Client(transport=httpx.MockTransport(reply))
        removed = capture.removed_ids(settings)
        http = settings.raw / "http"
        return capture.PoliteGet(client, http, lambda: 0.0, lambda seconds: None, removed)


def captured(root: Path) -> tuple[Settings, Boards]:
    """Twelve invented openings read from one board by a real capture and then stored as a corpus.

    Texts, structured fields, payloads, cached replies and the manifest are those that
    `mr capture` writes, so the test sees every place where a posting is kept.
    """
    settings = Settings(root)
    settings.data.mkdir(parents=True)
    (settings.data / "boards.yaml").write_text("lever:\n  - {board: tools, company: Tools}\n")
    boards = Boards()
    snapshot = capture.capture(settings, DATE, boards.get(settings))
    base = opening(0, kind="public").row() | {"board": "tools", "company": "Tools"}
    rows = [
        Opening.model_validate(
            {**base, "opening_id": i, "content_hash": h, "url": f"https://example.invalid/{i}/x"}
        )
        for i, h in snapshot.polls[0].openings.items()
    ]
    corpus.write_corpus(settings, rows, "public", DATE)
    return settings, boards


def digest(name: str) -> str:
    return "sha256:" + hashlib.sha256(name.encode()).hexdigest()


def answer(posting: str, text: str, key: str, **more: str) -> dict[str, object]:
    refs = {"posting": posting, "posting_text": text, "field_guide": digest("guide"), **more}
    return {"key": key, "input_refs": refs}


def plant(settings: Settings) -> tuple[Opening, Opening]:
    """Everything later milestones write about two openings: one to go, and its neighbour."""
    rows = {row.opening_id: row for row in corpus.read_openings(settings)}
    gone, near = rows["lever:tools:job-1"], rows["lever:tools:job-10"]
    both = [("gone", gone), ("near", near)]
    fields = [
        {"content_hash": o.content_hash, "name": "pay", "span": f"secret {name}"}
        for name, o in both
    ]
    lines(settings.frozen / "fields.jsonl", *fields)
    lines(settings.frozen / "reader_fields.jsonl", *({**f, "span": None} for f in fields))
    lines(settings.frozen / "people.jsonl", {"person_id": "p0001", "text_hash": digest("person")})
    corpus.lock_new_files(settings)

    fixtures = settings.fixtures
    lines(
        fixtures / "read_posting" / "0.jsonl",
        *(
            answer(o.content_hash, digest(f"text-{name}"), digest(f"key-{name}"))
            for name, o in both
        ),
    )
    # The only answer about this person is about the opening that goes.
    lines(
        fixtures / "judge_fit" / "0.jsonl",
        answer(gone.content_hash, digest("text-gone"), digest("key-judge"), person_text=digest("person"))
        | {"input_refs": {"posting": gone.content_hash, "person_text": digest("person"),
                          "posting_text": digest("text-gone"), "fit_policy": digest("policy")}},
    )  # fmt: skip
    lines(
        fixtures / "posting_refs.jsonl",
        *(
            {"content_hash": o.content_hash, "posting_text": digest(f"text-{name}"),
             "read_a": digest(f"a-{name}"), "read_b": None}
            for name, o in both
        ),
    )  # fmt: skip
    hashes = ["person", "policy", "guide", "text-gone", "a-gone", "text-near", "a-near"]
    pack = {
        "pack_id": "judge-0001",
        "input_hashes": [gone.content_hash, near.content_hash, *map(digest, hashes)],
    }
    lines(fixtures / "packs_manifest.jsonl", pack)
    lines(
        settings.root / "evals" / "human" / "grades.jsonl",
        {"opening_id": gone.opening_id, "grade": 2},
        {"opening_id": near.opening_id, "grade": 1},
    )
    lines(
        settings.data / "near_duplicates.jsonl",
        {"opening_ids": [gone.opening_id, near.opening_id]},
        {"opening_ids": [gone.opening_id, "lever:tools:job-2", "lever:tools:job-3"]},
    )

    text = {name: capture.raw_text(o.content_hash, settings) for name, o in both}
    lines(
        settings.work / "items" / "read_posting.jsonl",
        *(
            answer(o.content_hash, digest(f"text-{name}"), "")
            | {"blocks": {"posting_text": text[name]}}
            for name, o in both
        ),
    )
    for number, (name, o) in enumerate(both, start=1):
        item = answer(o.content_hash, digest(f"text-{name}"), digest(f"key-{name}"))
        names = (
            settings.packs / f"judge-000{number}.map.json",
            settings.packs / f"judge-000{number}.json",
        )
        lines(names[0], {"items": {"i01": item}})
        lines(names[1], {"items": [{"blocks": {"posting_text": text[name]}}]})
        lines(settings.answers / f"judge-000{number}.json", {"answers": {"i01": text[name]}})
        sheet_text = settings.work / "refcheck" / "texts" / f"0{number}.txt"
        sheet_text.parent.mkdir(parents=True, exist_ok=True)
        sheet_text.write_text(f"{text[name]}\nTitle: {o.title}\n")
    sheet = "n,content_hash,quote,text_file\n" + "".join(
        f'{n},{o.content_hash},"a, b",texts/0{n}.txt\n' for n, (_, o) in enumerate(both, start=1)
    )
    (settings.work / "refcheck" / "sheet.csv").write_text(sheet)
    state = {
        "imported": ["judge-0001"],
        "rejected": {digest("key-gone"): ["x"], digest("key-near"): ["y"]},
    }
    settings.pack_state.write_text(json.dumps(state))
    return gone, near


def holds(settings: Settings, *traces: str) -> list[str]:
    """Files under the root that hold one of the traces, in their name or their bytes."""
    pattern = re.compile("|".join(rf"{re.escape(trace)}(?!\d)" for trace in traces).encode())
    return [
        path.relative_to(settings.root).as_posix()
        for path in sorted(settings.root.rglob("*"))
        if path.is_file()
        and (pattern.search(path.read_bytes()) or pattern.search(str(path).encode()))
    ]


def test_remove_leaves_no_trace_but_the_id(tmp_path: Path) -> None:
    settings, boards = captured(tmp_path)
    gone, near = plant(settings)
    text = "invented duty number 1"
    own_hash = gone.content_hash.removeprefix("sha256:")
    traces = (
        own_hash,
        text,
        "Team 1",
        "job-1",
        "secret gone",
        digest("text-gone"),
        digest("a-gone"),
        digest("key-gone"),
    )
    before = holds(settings, *traces)
    assert len(before) >= 20  # the test has something to find, in each of these
    for part in ("raw/2026", "raw/http", "raw/text", "raw/structured", "manifest.json", "packs"):
        assert any(part in path for path in before), part
    people = (settings.frozen / "people.jsonl").read_bytes()

    result = corpus.remove(settings, gone.opening_id, "2027-01-10")

    assert holds(settings, *traces) == ["data/removals.jsonl"]
    assert result.left_in == []
    assert (settings.data / "removals.jsonl").read_text("utf-8") == (
        '{"opening_id":"lever:tools:job-1","removed_at":"2027-01-10"}\n'
    )
    # The person, the guide and the neighbour are untouched.
    assert (settings.frozen / "people.jsonl").read_bytes() == people
    (manifest,) = (settings.fixtures / "packs_manifest.jsonl").read_text("utf-8").splitlines()
    assert json.loads(manifest)["input_hashes"] == [
        near.content_hash,
        *map(digest, ("person", "policy", "guide", "text-near", "a-near")),
    ]
    kept = " ".join(holds(settings, near.content_hash.removeprefix("sha256:"), "number 10"))
    for part in ("fields.jsonl", "reader_fields", "read_posting/0", "posting_refs", "raw/text",
                 "raw/structured", "raw/2026", "items/", "packs/judge-0002.json",
                 "judge-0002.map", "answers/judge-0002", "texts/02", "sheet.csv"):  # fmt: skip
        assert part in kept, part
    assert "a, b" in (settings.work / "refcheck" / "sheet.csv").read_text("utf-8")
    state = json.loads(settings.pack_state.read_text("utf-8"))
    assert state == {"imported": ["judge-0001"], "rejected": {digest("key-near"): ["y"]}}
    assert corpus.read_near_duplicates(settings) == [["lever:tools:job-2", "lever:tools:job-3"]]
    assert corpus.read_lock(settings).n_openings == 11
    assert not any("LOCK" in problem for problem in corpus.verify(settings).problems)

    # The board still lists it, and neither a new capture nor a refetch may bring it back.
    hashes = {row.opening_id: row.content_hash for row in corpus.read_openings(settings)}
    for date in (DATE, "2027-01-11"):
        found = capture.refetch(settings, hashes, date, boards.get(settings))
        assert len(found.matching) == 11
    plain = capture.capture(settings, "2027-01-12", lambda url: boards.postings if url.endswith("skip=0") else [])  # fmt: skip
    assert [(p.status, len(p.openings)) for p in plain.polls] == [("complete", 11)]
    assert holds(settings, *traces) == ["data/removals.jsonl"]


def test_remove_never_takes_a_person_with_it(tmp_path: Path) -> None:
    """People stay even if their own file names the opening's hashes."""
    settings, _ = captured(tmp_path)
    gone, _ = plant(settings)
    lines(settings.frozen / "people.jsonl", {"person_id": "p1", "x": gone.content_hash})
    path = settings.frozen / "LOCK.json"
    lock = json.loads(path.read_text("utf-8"))
    lock["files"]["people.jsonl"] = corpus.file_hash(settings.frozen / "people.jsonl")
    path.write_text(json.dumps(lock))
    result = corpus.remove(settings, gone.opening_id, "2027-01-10")
    assert result.left_in == ["data/frozen/people.jsonl"]  # said, not done


def test_remove_drops_every_version_ever_captured(tmp_path: Path) -> None:
    settings, boards = captured(tmp_path)
    boards.postings[1]["description"] = "<p>Second version.</p>"
    boards.postings.append({**boards.postings[0], "id": "job-99"})  # so that the ETag differs
    capture.capture(settings, "2026-12-26", boards.get(settings))
    assert holds(settings, "Second version")
    corpus.remove(settings, "lever:tools:job-1", "2027-01-10")
    assert holds(settings, "Second version", "duty number 1") == []


@pytest.mark.parametrize("path", ["reports/report.json", "data/build/morning.sqlite"])
def test_remove_names_what_must_be_made_again(tmp_path: Path, path: str) -> None:
    settings, _ = captured(tmp_path)
    gone, near = plant(settings)
    file = tmp_path / path
    file.parent.mkdir(parents=True)
    if path.endswith(".sqlite"):
        with contextlib.closing(sqlite3.connect(file)) as database:
            database.execute("create table opening (opening_id text)")
            database.executemany("insert into opening values (?)", [(gone.opening_id,), (near.opening_id,)])  # fmt: skip
            database.commit()
    else:
        file.write_text(json.dumps({"shown": gone.url}))
    assert corpus.remove(settings, gone.opening_id, "2027-01-10").left_in == [path]


def test_a_full_corpus_still_verifies_after_a_removal(tmp_path: Path) -> None:
    settings = frozen(tmp_path, 650)
    gone, near = opening(7), opening(8)
    # An id that merely starts with the removed one must survive.
    longer = f"{gone.opening_id}1"

    def write(path: Path, *rows: dict[str, object]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    fields = [
        {"content_hash": o.content_hash, "name": "pay", "span": f"secret {o.opening_id[-1]}"}
        for o in (gone, near)
    ]
    write(settings.frozen / "fields.jsonl", *fields)
    write(settings.frozen / "reader_fields.jsonl", *({**f, "span": None} for f in fields))
    corpus.lock_new_files(settings)
    answers = [
        {
            "key": o.opening_id[-1],
            "input_refs": {
                "posting": o.content_hash,
                "posting_text": digest(str(n)),
                "field_guide": digest("3"),
            },
        }
        for n, o in enumerate((gone, near), start=1)
    ]
    write(settings.fixtures / "read_posting" / "0.jsonl", *answers)
    pack = {"pack_id": "judge-0001", "input_hashes": [gone.content_hash, near.content_hash]}
    pack["input_hashes"] += [digest("1"), digest("2"), digest("3")]  # type: ignore[operator]
    write(settings.fixtures / "packs_manifest.jsonl", pack)
    human = tmp_path / "evals" / "human" / "grades.jsonl"
    write(human, {"opening_id": gone.opening_id, "grade": 2}, {"opening_id": longer, "grade": 1})
    raw = settings.raw / "text" / f"{gone.content_hash.removeprefix('sha256:')}.txt"
    raw.parent.mkdir(parents=True)
    raw.write_text("Invented.")

    result = corpus.remove(settings, gone.opening_id, "2027-01-10")

    removals = settings.data / "removals.jsonl"
    assert json.loads(removals.read_text("utf-8")) == {
        "opening_id": gone.opening_id,
        "removed_at": "2027-01-10",
    }
    traces = (gone.content_hash, gone.url + '"', gone.title + '"', "secret 7")
    exact_id = re.compile(re.escape(gone.opening_id) + r"(?!\d)")
    for path in tmp_path.rglob("*"):
        if path.is_file():
            text = path.read_text("utf-8")
            assert not any(trace in text for trace in traces), path
            assert path == removals or not exact_id.search(text), path
    assert not raw.exists()
    assert result.left_in == []
    (manifest,) = (settings.fixtures / "packs_manifest.jsonl").read_text("utf-8").splitlines()
    assert json.loads(manifest)["input_hashes"] == [near.content_hash, digest("2"), digest("3")]
    assert "secret 8" in (settings.frozen / "fields.jsonl").read_text("utf-8")
    assert longer in human.read_text("utf-8")
    assert corpus.read_lock(settings).n_openings == 649
    assert corpus.verify(settings).problems == []


def test_remove_names_the_reports_that_must_be_rebuilt(tmp_path: Path) -> None:
    settings = frozen(tmp_path, 650)
    settings.reports.mkdir()
    (settings.reports / "report.json").write_text(json.dumps({"id": opening(7).opening_id}))
    result = corpus.remove(settings, opening(7).opening_id, "2027-01-10")
    assert result.left_in == ["reports/report.json"]


def test_remove_edits_only_the_files_it_says_it_may(tmp_path: Path) -> None:
    """The check of a scored run's inputs lets these files differ after a removal, and no other."""
    settings, _ = captured(tmp_path)
    gone, _ = plant(settings)
    lines(settings.data / "refetch_status.jsonl",
          {"opening_id": gone.opening_id, "checked_at": "2027-01-04", "status": "live"})  # fmt: skip

    def now() -> dict[str, bytes]:
        files = (path for path in tmp_path.rglob("*") if path.is_file())
        found = {path.relative_to(tmp_path).as_posix(): path.read_bytes() for path in files}
        local = ("data/raw/", "work/")
        return {name: held for name, held in found.items() if not name.startswith(local)}

    before = now()
    result = corpus.remove(settings, gone.opening_id, "2027-01-10")
    after = now()
    edited = {name for name in before | after if before.get(name) != after.get(name)}
    assert len(edited) >= 11 and all(map(corpus.edited_by_removal, edited)), edited
    assert edited <= set(result.changed)  # each is named, the lock and the list of removals too


@pytest.mark.parametrize(
    "name",
    ["data/frozen/people.jsonl", "evals/label_sample.json", "evals/judge_plan.json",
     "policies/risk@1.json", "policies/base.yaml", "evals/messages.jsonl", "data/boards.yaml",
     "fixtures/read_person/0.jsonl", "fixtures/judge_fit/0.txt", "evals/human/notes.md"],
)  # fmt: skip
def test_a_removal_never_explains_a_change_to_another_file(name: str) -> None:
    assert not corpus.edited_by_removal(name)


def test_remove_searches_every_tracked_file_and_prints_the_matches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, _ = captured(tmp_path)
    gone, _ = plant(settings)
    own_id = gone.opening_id.split(":")[2]
    said = {
        "docs/BUILD_LOG.md": f"One.\nThe row `{gone.opening_id}` is short.\n",
        "docs/other.md": f"See job {own_id} and {own_id}0.\nNothing.\nAgain {own_id}.\n",
        "tests/test_x.py": f'URL = "{gone.url}"\n',
        "README.md": f"{gone.content_hash}\n",
        "docs/clean.md": f"Only {own_id}0 and x-{own_id}.\n",
        "notes/private.md": gone.opening_id,  # not tracked, so not ours to look at
    }
    for name, text in said.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    for command in (["init", "-q"], ["add", "--", "docs", "tests", "README.md"]):
        subprocess.run(["git", *command], cwd=tmp_path, check=True, capture_output=True)

    monkeypatch.setenv("MR_ROOT", str(tmp_path))
    result = CliRunner().invoke(
        cli.app, ["remove", "--opening", gone.opening_id, "--date", "2027-01-10"]
    )
    assert result.exit_code == 0, result.output
    still = [line for line in result.output.splitlines() if line.startswith("still names it")]
    assert still == [
        f"still names it, edit it by hand: README.md:1: {gone.content_hash}",
        f"still names it, edit it by hand: docs/BUILD_LOG.md:2: {gone.opening_id}",
        f"still names it, edit it by hand: docs/other.md:1: {own_id}",
        f"still names it, edit it by hand: docs/other.md:3: {own_id}",
        f"still names it, edit it by hand: tests/test_x.py:1: {gone.url}",
    ]


def test_a_removal_never_breaks_a_floor_or_cap_that_held(tmp_path: Path) -> None:
    rows = [opening(n, "Big" if n < 52 else f"C {n}") for n in range(650)]
    for settings in (store(tmp_path / "public", rows), frozen(tmp_path / "own", 120, "invented")):
        corpus.remove(settings, corpus.read_openings(settings)[-1].opening_id, "2027-01-10")
        assert corpus.verify(settings).problems == []


def test_remove_refuses_an_unknown_id_and_an_edited_corpus(tmp_path: Path) -> None:
    settings = frozen(tmp_path, 650)
    with pytest.raises(ValueError, match="not in the corpus"):
        corpus.remove(settings, "lever:tools:none", "2027-01-10")
    edit(lambda row: row.update(title="Other"))(settings)
    with pytest.raises(ValueError, match="does not match"):
        corpus.remove(settings, opening(7).opening_id, "2027-01-10")


def everything(root: Path) -> dict[str, bytes]:
    files = (path for path in sorted(root.rglob("*")) if path.is_file())
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in files}


@pytest.mark.parametrize(
    ("name", "bad"),
    [
        # A line cut short as it was written, about the opening that goes.
        ("data/refetch_status.jsonl", b'{"opening_id": "lever:tools:job-1", "checked_at"\n'),
        ("data/near_duplicates.jsonl", b"{bad\n"),
        ("work/refcheck/other.csv", b"n,quote\n1,\xff\xfe\n"),
    ],
)
def test_a_file_remove_cannot_read_stops_it_before_any_change(
    tmp_path: Path, name: str, bad: bytes
) -> None:
    """Review F3: a removal that fails partway must not lock itself out of running again."""
    settings, _ = captured(tmp_path)
    gone, _ = plant(settings)
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    good = path.read_bytes() if path.exists() else b""
    path.write_bytes(good + bad)
    before = everything(tmp_path)

    with pytest.raises(ValueError, match=re.escape(name)):
        corpus.remove(settings, gone.opening_id, "2027-01-10")
    assert everything(tmp_path) == before  # not the list of removals, and no raw text either

    path.write_bytes(good)  # the owner mends the file and runs it again
    corpus.remove(settings, gone.opening_id, "2027-01-10")
    assert corpus.lock_problems(settings) == []
    assert gone.opening_id not in {row.opening_id for row in corpus.read_openings(settings)}
    assert [r.opening_id for r in corpus.read_removals(settings)] == [gone.opening_id]


@pytest.mark.parametrize("why", ["no git", "not a repository"])
def test_without_git_remove_still_searches_documents_and_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    """Review F7: outside git, or without it, the search must not narrow without a word."""
    settings, _ = captured(tmp_path)
    gone, _ = plant(settings)
    own_id = gone.opening_id.split(":")[2]
    said = {
        "docs/BUILD_LOG.md": f"The row `{gone.opening_id}` is short.\n",
        "docs/other.md": f"See job {own_id}.\n",
        "src/x.py": f'BOARD_ID = "{own_id}"\n',
        "NOTICE": f"{gone.url}\n",
        "README.md": f"{gone.content_hash}\n",
        "docs/clean.md": f"Only {own_id}0 and x-{own_id}.\n",
        ".venv/lib/y.py": f'"{own_id}"\n',  # a tool's folder
        "research/notes.md": gone.opening_id,  # private notes, never part of the build
    }
    for name, text in said.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    if why == "no git":

        def missing(*args: object, **kwargs: object) -> object:
            raise FileNotFoundError("git")

        monkeypatch.setattr(corpus.subprocess, "run", missing)
    else:
        monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))

    result = corpus.remove(settings, gone.opening_id, "2027-01-10")
    searched = ["NOTICE", "README.md", "docs/BUILD_LOG.md", "docs/other.md", "src/x.py"]
    assert result.left_in == searched


# --------------------------------------------------------------------------------------
# Near-duplicates
# --------------------------------------------------------------------------------------


def test_near_duplicates_share_company_title_and_words(tmp_path: Path) -> None:
    long = " ".join(f"word{n}" for n in range(100))
    texts = {0: long, 1: long + " more", 2: long.replace("word1", "other"), 3: long, 4: long}
    rows = [
        opening(n, "Other" if n == 3 else "Same").model_copy(
            update={"title": "Cook" if n == 4 else "Engineer"}
        )
        for n in texts
    ]
    settings = store(tmp_path, rows)
    with pytest.raises(ValueError, match="no raw text"):
        corpus.near_duplicates(settings)
    for row, text in zip(rows, texts.values(), strict=True):
        path, _ = capture.raw_paths(settings, row.content_hash)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    # Number 2 changes eleven of a hundred words, 3 is another company and 4 another title.
    groups = [[rows[0].opening_id, rows[1].opening_id]]
    assert corpus.near_duplicates(settings) == groups
    corpus.write_near_duplicates(settings, groups)
    assert corpus.read_near_duplicates(settings) == groups


def test_the_committed_groups_name_frozen_openings() -> None:
    settings = Settings(ROOT)
    ids = {row.opening_id for row in corpus.read_openings(settings)}
    groups = corpus.read_near_duplicates(settings)
    named = [opening_id for group in groups for opening_id in group]
    assert groups and len(named) == len(set(named)) and set(named) <= ids
    assert all(len(group) > 1 for group in groups)
    if all(
        capture.raw_paths(settings, r.content_hash)[0].exists()
        for r in corpus.read_openings(settings)
    ):
        assert corpus.near_duplicates(settings) == groups
