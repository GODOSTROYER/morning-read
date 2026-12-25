"""`mr fields rebuild`, the one way to build the frozen fields again, on invented postings.

The owner allowed one last rebuild (docs/BUILD_LOG.md, 25 December 2026). After it the fields are
closed, and only `mr remove` may change a frozen file.
"""

import json
import subprocess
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


def test_a_frozen_file_changes_only_with_a_removal_since_the_last_rebuild() -> None:
    """Read from git: after the commit that added the record of the last rebuild, a commit that
    touches a frozen file also adds a removal."""
    record = Path("data") / "fields_rebuild.json"
    if not (ROOT / record).is_file():
        pytest.skip("the last rebuild has not been done")

    def git(*args: str) -> list[str]:
        done = subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
        )  # fmt: skip
        return done.stdout.split()

    added = git("log", "--diff-filter=A", "--format=%H", "--", str(record))
    if not added:
        pytest.skip("the record is not in this git history")
    since = git("log", "--format=%H", f"{added[-1]}..HEAD", "--", "data/frozen")
    for commit in since:
        if len(git("log", "-1", "--format=%P", commit)) > 1:
            continue  # a merge brings in commits that are looked at by themselves
        names = git("show", "--format=", "--name-only", commit)
        assert "data/removals.jsonl" in names, f"{commit} changed a frozen file by another way"
    if not (ROOT / "data" / "removals.jsonl").read_text("utf-8").strip():
        after = json.loads((ROOT / record).read_text("utf-8"))["after"]
        assert {name: file_hash(ROOT / "data" / "frozen" / name) for name in after} == after
