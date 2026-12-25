"""The sheet for the owner's hand check. Every filled row here is marked synthetic, in a
temporary folder: nothing in this file is, or could be stored as, a check by a person."""

import csv
import io
from pathlib import Path

import pytest

from morning_read import cli_fields
from morning_read.config import SEED, Settings, load_settings
from morning_read.corpus import read_openings
from morning_read.fields import refcheck
from morning_read.fields.build import build, load_postings, save
from morning_read.fields.rules import FIELDS
from morning_read.schemas import ReaderField

Rows = list[dict[str, str]]


@pytest.fixture
def drawn(recorded: Settings) -> list[ReaderField]:
    built = build(recorded)
    save(recorded, built)
    return refcheck.draw(built.readers, SEED)


def sheet(settings: Settings, drawn: list[ReaderField]) -> tuple[Path, Rows]:
    postings = {posting.content_hash: posting for posting in load_postings(settings)}
    urls = {opening.content_hash: opening.url for opening in read_openings(settings)}
    path = refcheck.export(settings, drawn, postings, urls, "guide")
    return path, list(csv.DictReader(io.StringIO(path.read_text())))


def filled(rows: Rows, **cells: str) -> str:
    """The sheet with its first row filled in and marked synthetic."""
    out = io.StringIO()
    writer = csv.DictWriter(out, [*refcheck.COLUMNS, "synthetic"], lineterminator="\n")
    writer.writeheader()
    first = {**rows[0], "agrees": "yes", "checked_by": "owner", "synthetic": "true", **cells}
    writer.writerows([first, *({**row, "synthetic": "true"} for row in rows[1:])])
    return out.getvalue()


def test_the_draw_is_seeded_and_only_of_reference_fields(
    drawn: list[ReaderField], recorded: Settings
) -> None:
    readers = build(recorded).readers
    assert refcheck.draw(list(reversed(readers)), SEED) == drawn
    assert len(drawn) == 21 and {row.reader for row in drawn} == {"reference"}
    many = [
        row.model_copy(update={"content_hash": f"sha256:{100 * number + n:064x}"})
        for number in range(100)
        for n, row in enumerate(drawn)
    ]
    sheet = refcheck.draw(many, SEED)
    assert len(sheet) == refcheck.DRAWN == 50 and refcheck.draw(many[::-1], SEED) == sheet
    for name in FIELDS:
        states = [row.state for row in sheet if row.name == name]
        assert len(states) >= 7 and states.count("stated") >= 5, name


def test_the_sheet_is_blank_and_stays_in_the_ignored_folder(
    drawn: list[ReaderField], recorded: Settings
) -> None:
    path, rows = sheet(recorded, drawn)
    assert path.is_relative_to(recorded.work)
    assert len(rows) == len(drawn)
    assert all(row["agrees"] == row["note"] == row["checked_by"] == "" for row in rows)
    assert refcheck.read_sheet(path.read_text(), drawn) == []
    assert not refcheck.checked_path(recorded).exists()
    with pytest.raises(ValueError, match="exists"):
        sheet(recorded, drawn)


def test_a_synthetic_row_is_refused(drawn: list[ReaderField], recorded: Settings) -> None:
    _, rows = sheet(recorded, drawn)
    with pytest.raises(ValueError, match="marked synthetic"):
        refcheck.read_sheet(filled(rows), drawn)
    checks = refcheck.read_sheet(filled(rows), drawn, accept_synthetic=True)
    assert [(check.checked_by, check.agrees) for check in checks] == [("owner", True)]


@pytest.mark.parametrize(
    ("cells", "problem"),
    [
        ({"checked_by": "an agent"}, "must be owner"),
        ({"checked_by": ""}, "must be owner"),
        ({"checked_by": "agent-7"}, "names an agent"),
        ({"note": "filled in by agent-7"}, "names an agent"),
        ({"agrees": "perhaps"}, "yes or no"),
        ({"content_hash": "sha256:" + "0" * 64}, "not one of the fields drawn"),
        ({"value": '"another"'}, "not the reference value"),
    ],
)
def test_bad_rows_are_refused(
    cells: dict[str, str], problem: str, drawn: list[ReaderField], recorded: Settings
) -> None:
    _, rows = sheet(recorded, drawn)
    with pytest.raises(ValueError, match=problem):
        refcheck.read_sheet(filled(rows, **cells), drawn, accept_synthetic=True)


def test_the_command_refuses_synthetic_and_empty_sheets(
    drawn: list[ReaderField], recorded: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typer.testing import CliRunner

    monkeypatch.setattr(cli_fields, "load_settings", lambda: recorded)
    run = CliRunner()
    assert run.invoke(cli_fields.app, ["refcheck", "export"]).exit_code == 0
    path = refcheck.folder(recorded) / "sheet.csv"
    assert run.invoke(cli_fields.app, ["refcheck", "import"]).exit_code == 2
    path.write_text(filled(list(csv.DictReader(io.StringIO(path.read_text())))))
    assert run.invoke(cli_fields.app, ["refcheck", "import"]).exit_code == 2
    assert not refcheck.checked_path(recorded).exists()


def test_a_cell_from_a_posting_never_runs_as_a_formula() -> None:
    assert refcheck._safe("=1+1") == "'=1+1"


def test_stored_checks_come_from_the_owner_and_match_the_draw() -> None:
    settings = load_settings()
    checks = refcheck.load(settings)
    print(f"checked by a person: {len(checks)} of {refcheck.DRAWN}")
    assert len(checks) <= refcheck.DRAWN
    assert {check.checked_by for check in checks} <= {"owner"}
