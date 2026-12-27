"""`mr fields rebuild`, the one way to build the frozen fields again, on invented postings.

The owner allowed one last rebuild (docs/BUILD_LOG.md, 25 December 2026). After it the fields are
closed, and only `mr remove` may change a frozen file.
"""

import json
import re
import subprocess
from collections import Counter
from collections.abc import Callable
from functools import partial
from pathlib import Path

import pytest
from typer.testing import CliRunner

from morning_read import cli_fields
from morning_read.capture import raw_paths
from morning_read.config import Settings, load_settings
from morning_read.corpus import file_hash, lock_new_files, lock_problems, read_lock
from morning_read.fields import build as fields
from morning_read.fields.build import find_postings, load_refs, make_reader
from morning_read.fields.read import Answer
from morning_read.fields.rules import RulesReader
from morning_read.fields.years import quote_holds
from morning_read.model_client import read_jsonl
from morning_read.schemas import Experience
from morning_read.text import find_quote

FILES = (fields.FIELDS_FILE, fields.READER_FILE)
ROOT = load_settings().root


@pytest.fixture
def frozen(recorded: Settings) -> Settings:
    fields.save(recorded, fields.build(recorded))
    assert set(FILES) <= set(lock_new_files(recorded))
    return recorded


@pytest.fixture
def other_readers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rules that find no years at all, in the place of a corrected reader."""
    monkeypatch.setattr("morning_read.fields.rules.read_years", lambda text, skills: None)


def held(settings: Settings) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted(settings.frozen.iterdir())}


def test_a_rebuild_with_the_same_readers_changes_nothing(frozen: Settings) -> None:
    before = held(frozen)
    done = fields.rebuild(frozen, write=False)
    assert done.changed == {} and done.reader_rows_changed == {}
    assert held(frozen) == before and not fields.rebuild_path(frozen).exists()


def test_a_dry_run_counts_and_writes_nothing(frozen: Settings, other_readers: None) -> None:
    before = held(frozen)
    done = fields.rebuild(frozen, write=False)
    assert set(done.reader_rows_changed) == {"rules experience_years"}
    assert held(frozen) == before and not fields.rebuild_path(frozen).exists()


def test_the_rebuild_renews_the_lock_and_records_what_changed(
    frozen: Settings, other_readers: None
) -> None:
    old = {name: file_hash(frozen.frozen / name) for name in FILES}
    done = fields.rebuild(frozen, write=True)
    assert lock_problems(frozen) == []
    lock = read_lock(frozen)
    record = json.loads(fields.rebuild_path(frozen).read_text())
    assert record["before"] == old
    assert record["after"] == {name: lock.files[name] for name in FILES}
    assert record["merged_values_changed"] == done.changed
    assert record["before"] != record["after"]
    fresh = fields.build(frozen)
    assert [row.row() for row in fresh.readers] == read_jsonl(frozen.frozen / FILES[1])


def test_the_fields_are_closed_after_one_rebuild(frozen: Settings, other_readers: None) -> None:
    fields.rebuild(frozen, write=True)
    after = held(frozen)
    with pytest.raises(ValueError, match="mr remove"):
        fields.rebuild(frozen, write=True)
    assert held(frozen) == after


def test_a_rebuild_that_fails_after_the_files_stays_open_and_changes_nothing(
    frozen: Settings, other_readers: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F4: the record closes the rebuild before anything is replaced, and a failure puts every
    file back, so a second try cannot record `before == after` with nothing changed."""
    before, refs = held(frozen), fields.refs_path(frozen).read_bytes()
    dry, real = fields.rebuild(frozen, write=False), fields.save_refs
    closed: list[bool] = []

    def fail(*args: object, **kwargs: object) -> None:
        closed.append(fields.rebuild_path(frozen).exists())
        raise OSError("disk full")

    monkeypatch.setattr(fields, "save_refs", fail)
    with pytest.raises(OSError, match="disk full"):
        fields.rebuild(frozen, write=True)
    assert closed == [True]
    assert held(frozen) == before and fields.refs_path(frozen).read_bytes() == refs
    assert not fields.rebuild_path(frozen).exists() and lock_problems(frozen) == []
    monkeypatch.setattr(fields, "save_refs", real)
    assert fields.rebuild(frozen, write=True) == dry
    record = json.loads(fields.rebuild_path(frozen).read_text())
    assert record["before"] != record["after"]
    assert record["merged_values_changed"] == dry.changed
    assert record["reader_rows_changed"] == dry.reader_rows_changed


def test_a_rebuild_cut_off_while_replacing_puts_every_file_back(
    frozen: Settings, other_readers: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = held(frozen)
    closed: list[bool] = []

    def half(settings: Settings, files: dict[str, str]) -> None:
        closed.append(fields.rebuild_path(settings).exists())
        name = sorted(files)[0]
        (settings.frozen / name).write_text(files[name], "utf-8")
        raise OSError("power cut")

    monkeypatch.setattr("morning_read.corpus.replace_locked", half)
    with pytest.raises(OSError, match="power cut"):
        fields.rebuild(frozen, write=True)
    assert closed == [True] and held(frozen) == before
    assert not fields.rebuild_path(frozen).exists() and lock_problems(frozen) == []


def test_nothing_is_rebuilt_from_part_of_the_texts(frozen: Settings, other_readers: None) -> None:
    before = held(frozen)
    key = min(load_refs(frozen))
    text, about = raw_paths(frozen, key)
    kept = text.read_bytes()
    for spoil in (text.unlink, lambda: text.write_bytes(kept + b"!"), about.unlink):
        spoil()
        with pytest.raises(ValueError, match=r"1 of .* raw texts"):
            fields.rebuild(frozen, write=True)
        assert held(frozen) == before
        text.write_bytes(kept)


def test_nothing_is_rebuilt_after_the_freeze_or_over_an_edit(frozen: Settings) -> None:
    gate = frozen.root / "evals" / "GATE_FROZEN.json"
    gate.parent.mkdir(exist_ok=True)
    gate.write_text("{}")
    with pytest.raises(ValueError, match="GATE_FROZEN"):
        fields.rebuild(frozen, write=True)
    gate.unlink()
    path = frozen.frozen / FILES[0]
    path.write_text(path.read_text() + "\n")
    with pytest.raises(ValueError, match="does not match"):
        fields.rebuild(frozen, write=True)


def test_a_missing_answer_stops_the_rebuild_and_is_counted(frozen: Settings) -> None:
    before = held(frozen)
    for path in (frozen.fixtures).rglob("*adjudicate*"):
        for file in [path] if path.is_file() else path.rglob("*.jsonl"):
            file.unlink()
    with pytest.raises(ValueError, match=r"2 recorded answers .*adjudicate"):
        fields.rebuild(frozen, write=True)
    assert held(frozen) == before


def test_the_command_is_a_dry_run_unless_told(
    frozen: Settings, other_readers: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli_fields, "load_settings", lambda: frozen)
    run, before = CliRunner(), held(frozen)
    assert run.invoke(cli_fields.app, ["fields", "build"]).exit_code == 2  # they are locked
    assert held(frozen) == before
    dry = run.invoke(cli_fields.app, ["fields", "rebuild"])
    assert dry.exit_code == 0 and "nothing written" in dry.output and held(frozen) == before
    done = run.invoke(cli_fields.app, ["fields", "rebuild", "--write"])
    assert done.exit_code == 0 and "merged values changed" in done.output
    assert held(frozen) != before
    assert run.invoke(cli_fields.app, ["fields", "rebuild", "--write"]).exit_code == 2
    same = run.invoke(cli_fields.app, ["fields", "build"])
    assert same.exit_code == 0 and "as frozen" in same.output


# --- a value that its own quote does not hold -----------------------------------------


@pytest.mark.parametrize(
    ("quote", "low", "high", "held"),
    [
        ("810 years of experience", 8, 10, False),
        ("8-10 years of experience", 8, 10, True),
        ("eight to ten years", 8, 10, True),
        ("18+ months in recruiting", 1.5, None, True),
        ("5+ years of experience", 5, None, True),
        ("15+ years of experience", 5, None, False),
        ("a doctorate", None, None, True),
    ],
)
def test_a_quote_must_hold_the_figures(
    quote: str, low: float | None, high: float | None, held: bool
) -> None:
    value = Experience.model_validate(
        {"alternatives": [{"min": low and float(low), "max": high and float(high),
                           "condition": None if low else "with a doctorate"}], "scope": "overall"}
    )  # fmt: skip
    assert quote_holds(value, quote) is held


def test_a_third_reading_that_its_quote_does_not_hold_settles_nothing(recorded: Settings) -> None:
    reader = make_reader(recorded, RulesReader.load(recorded.data))
    posting = next(p for p in find_postings(recorded)[0].values() if p.title == "Backend Engineer")
    one, other = reader.reference(posting, 0), reader.reference(posting, 1)
    text = "810 years of experience"
    ref = find_quote(text, text)
    assert ref is not None
    row = one.rows["experience_years"].model_copy(update={"quote_ref": ref})
    silent = row.model_copy(update={"value": None, "state": "not_stated", "quote_ref": None})
    first = Answer({**one.rows, "experience_years": row}, one.given)
    second = Answer({**other.rows, "experience_years": silent}, other.given)
    third = Answer({"experience_years": row}, {})
    assert fields.unheld([row], text) == ["experience_years"]

    def years(names: list[str]) -> tuple[str, object, object]:
        found = next(r for r in reader.settle(first, second, third, names) if r.name == row.name)
        return found.state, found.value, found.quote_ref

    assert years([])[0] == "stated"
    assert years(["experience_years"]) == ("ambiguous", None, None)


# --- the real files ------------------------------------------------------------------


REMOVALS, OPENINGS = "data/removals.jsonl", "data/frozen/openings.jsonl"
ROW_FILES = ("openings.jsonl", fields.FIELDS_FILE, fields.READER_FILE)
"""The frozen files that a removal may take rows out of. Any other, such as the people, never
changes after the last rebuild; its text is not read here."""


def removal_problems(
    changed: list[str], before: Callable[[str], list[str]], after: Callable[[str], list[str]]
) -> list[str]:
    """Why a change of frozen files is not a removal: `removals.jsonl` must gain an opening and
    keep the others, and each frozen file may only lose rows of the openings it gained."""

    def ids(lines: list[str]) -> set[str]:
        return {json.loads(line)["opening_id"] for line in lines if line.strip()}

    old, new = ids(before(REMOVALS)), ids(after(REMOVALS))
    problems = [f"{REMOVALS} lost {name}" for name in sorted(old - new)]
    added = new - old
    if not added:
        problems.append(f"{REMOVALS} gained no removal")
    rows = (json.loads(line) for line in before(OPENINGS) if line.strip())
    names = sorted(added | {row["content_hash"] for row in rows if row["opening_id"] in added})
    trace = re.compile(rf"(?<![\w-])(?:{'|'.join(map(re.escape, names))})(?![\w-])")
    for path in changed:
        name = path.removeprefix("data/frozen/")
        if name == path or name == "LOCK.json":
            continue
        if name not in ROW_FILES:
            problems.append(f"{path} is never edited by a removal")
            continue
        was, now = before(path), after(path)
        rest = iter(was)
        if not all(line in rest for line in now):  # the rows left, in their order
            problems.append(f"{path} gained or edited a row")
            continue
        lost = Counter(was) - Counter(now)
        if any(not names or not trace.search(line) for line in lost):
            problems.append(f"{path} lost a row of an opening that was not removed")
    return problems


def _removal(opening_id: str) -> str:
    return json.dumps({"opening_id": opening_id, "removed_at": "2026-12-26"})


def _opening(opening_id: str, key: str) -> str:
    return json.dumps({"opening_id": opening_id, "content_hash": key})


def _field(key: str, value: str) -> str:
    return json.dumps({"content_hash": key, "name": "title", "value": value})


A, B, C = "gh:acme:101", "gh:acme:1010", "gh:acme:7"
FIELDS = f"data/frozen/{fields.FIELDS_FILE}"
BEFORE = {
    REMOVALS: [_removal(C)],
    OPENINGS: [_opening(A, "sha256:aa"), _opening(B, "sha256:bb")],
    FIELDS: [_field("sha256:aa", "x"), _field("sha256:bb", "y")],
}
REMOVED = {
    REMOVALS: [_removal(A), _removal(C)],
    OPENINGS: [_opening(B, "sha256:bb")],
    FIELDS: [_field("sha256:bb", "y")],
}


def _check(changes: dict[str, list[str]]) -> list[str]:
    now = {**BEFORE, **changes}
    return removal_problems(sorted(changes), lambda p: BEFORE.get(p, []), lambda p: now[p])


def test_a_removal_that_takes_out_only_its_rows_passes() -> None:
    assert _check(REMOVED) == []
    assert _check({**REMOVED, "data/frozen/LOCK.json": []}) == []


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({REMOVALS: [_removal(C) + " "], FIELDS: REMOVED[FIELDS]}, "gained no removal"),
        ({REMOVALS: [_removal(A)], OPENINGS: REMOVED[OPENINGS]}, f"lost {C}"),
        ({**REMOVED, FIELDS: [_field("sha256:bb", "z")]}, "gained or edited"),
        ({**REMOVED, FIELDS: [_field("sha256:aa", "x")]}, "not removed"),
        ({**REMOVED, OPENINGS: [_opening(A, "sha256:aa")]}, "not removed"),
        ({**REMOVED, "data/frozen/people.jsonl": []}, "never edited by a removal"),
    ],
    ids=["reformatted", "lost-earlier", "edited", "other-row", "longer-id", "people"],
)
def test_a_change_of_frozen_files_that_is_not_a_removal_is_found(
    changes: dict[str, list[str]], problem: str
) -> None:
    assert any(problem in found for found in _check(changes))


def _git(*args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, encoding="utf-8", check=True
    )  # fmt: skip
    return done.stdout


def _lines_at(commit: str, path: str) -> list[str]:
    if not _git("ls-tree", "--name-only", commit, "--", path).strip():
        return []
    return _git("show", f"{commit}:{path}").splitlines()


def test_a_frozen_file_changes_only_with_a_removal_since_the_last_rebuild() -> None:
    """Read from git: after the commit that added the record of the last rebuild, the record is
    never changed, and every commit that touches a frozen file, a merge too, is a removal next to
    its first parent."""
    record = Path("data") / "fields_rebuild.json"
    if not (ROOT / record).is_file():
        pytest.skip("the last rebuild has not been done")

    def git(*args: str) -> list[str]:
        return _git(*args).split()

    added = git("log", "--diff-filter=A", "--format=%H", "--", str(record))
    if not added:
        pytest.skip("the record is not in this git history")
    again = git("log", "--format=%H", f"{added[-1]}..HEAD", "--", str(record))
    assert again == [], f"the record of the last rebuild was changed in {again}"
    since = git("log", "--format=%H", f"{added[-1]}..HEAD", "--", "data/frozen")
    for commit in since:
        parent = git("log", "-1", "--format=%P", commit)[0]
        changed = git("diff", "--name-only", parent, commit)
        was, now = partial(_lines_at, parent), partial(_lines_at, commit)
        problems = removal_problems(changed, was, now)
        assert problems == [], f"{commit} changed a frozen file by another way: {problems}"
    if not (ROOT / "data" / "removals.jsonl").read_text("utf-8").strip():
        after = json.loads((ROOT / record).read_text("utf-8"))["after"]
        assert {name: file_hash(ROOT / "data" / "frozen" / name) for name in after} == after
