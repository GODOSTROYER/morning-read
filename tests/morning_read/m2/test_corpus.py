"""Choosing, freezing, checking and removing, on invented openings in a temporary folder."""

import json
import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import pytest

from morning_read import capture, corpus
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


def frozen(root: Path, count: int, kind: str = "public") -> Settings:
    settings = Settings(root)
    corpus.write_corpus(settings, [opening(n, kind=kind) for n in range(count)], kind, DATE)  # type: ignore[arg-type]
    return settings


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
    places = ["Bengaluru", "Pune; London", "London", "Remote", "Mumbai", "Delhi", "Pune"]
    titles = [
        "Backend Engineer",
        "Data Analyst",
        "Product Manager",
        "Engineer",
        "Recruiter",
        "SDE",
        "Developer",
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
    # Not a3 (place unknown), a4 (no family) a5 (published after the capture) or a6 (no text).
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
def test_floors(tmp_path: Path, kind: str, count: int, passes: bool, target_met: bool) -> None:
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
        settings = Settings(tmp_path / str(count))
        rows = [opening(n, "Big" if n < count else f"C {n}") for n in range(650)]
        corpus.write_corpus(settings, rows, "public", DATE)
        assert (corpus.verify(settings).problems == []) is ok


def test_an_empty_morning_is_found(tmp_path: Path) -> None:
    rows = [opening(n).model_copy(update={"published_at": "2026-12-23"}) for n in range(650)]
    corpus.write_corpus(Settings(tmp_path), rows, "public", DATE)
    problems = corpus.verify(Settings(tmp_path)).problems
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


def test_remove_leaves_no_trace_but_the_id(tmp_path: Path) -> None:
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
            "input_refs": {"posting": o.content_hash, "text": f"sha256:{n}", "guide": "sha256:3"},
        }
        for n, o in enumerate((gone, near), start=1)
    ]
    write(settings.fixtures / "read_posting" / "0.jsonl", *answers)
    pack = {"pack_id": "judge-0001", "input_hashes": [gone.content_hash, near.content_hash]}
    pack["input_hashes"] += ["sha256:1", "sha256:2", "sha256:3"]  # type: ignore[operator]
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
    assert json.loads(manifest)["input_hashes"] == [near.content_hash, "sha256:2", "sha256:3"]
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


def test_a_removal_never_breaks_a_floor_or_cap_that_held(tmp_path: Path) -> None:
    rows = [opening(n, "Big" if n < 52 else f"C {n}") for n in range(650)]
    corpus.write_corpus(Settings(tmp_path / "public"), rows, "public", DATE)
    for settings in (Settings(tmp_path / "public"), frozen(tmp_path / "own", 120, "invented")):
        corpus.remove(settings, corpus.read_openings(settings)[-1].opening_id, "2027-01-10")
        assert corpus.verify(settings).problems == []


def test_remove_refuses_an_unknown_id_and_an_edited_corpus(tmp_path: Path) -> None:
    settings = frozen(tmp_path, 650)
    with pytest.raises(ValueError, match="not in the corpus"):
        corpus.remove(settings, "lever:tools:none", "2027-01-10")
    edit(lambda row: row.update(title="Other"))(settings)
    with pytest.raises(ValueError, match="does not match"):
        corpus.remove(settings, opening(7).opening_id, "2027-01-10")
