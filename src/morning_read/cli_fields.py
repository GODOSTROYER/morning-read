"""`mr fields build|rebuild` and `mr refcheck export|import`."""

from __future__ import annotations

from typing import Annotated

import typer

from morning_read.cli_base import explained
from morning_read.config import SEED, Settings, load_settings
from morning_read.corpus import lock_problems, read_openings
from morning_read.fields import build, refcheck
from morning_read.fields.read import load_guide
from morning_read.model_client import FixtureMissing, read_jsonl
from morning_read.schemas import ReaderField

app = typer.Typer()
fields_app = typer.Typer(no_args_is_help=True, help="Typed fields of the frozen postings.")
refcheck_app = typer.Typer(no_args_is_help=True, help="The owner's hand check of reference fields.")
app.add_typer(fields_app, name="fields")
app.add_typer(refcheck_app, name="refcheck")


@fields_app.command("build")
def fields_build(
    allow_missing: Annotated[
        bool, typer.Option("--allow-missing", help="Go on without answers given up on.")
    ] = False,
) -> None:
    """Merge all readings into data/frozen/fields.jsonl and reader_fields.jsonl. Needs raw text."""
    settings = load_settings()
    with explained():
        try:
            built = build.build(settings, allow_missing)
        except FixtureMissing as error:
            raise ValueError(f"{error}; import it, or use --allow-missing") from error
        build.save(settings, built)
    for line in built.missing:
        typer.echo(f"missing: {line}")
    typer.echo(
        f"merged: {len(built.merged)} fields  readings: {len(built.readers)}  "
        f"missing answers: {len(built.missing)}"
    )
    if (settings.frozen / "LOCK.json").is_file() and not lock_problems(settings):
        typer.echo("the files are as frozen")


@fields_app.command("rebuild")
def fields_rebuild(
    write: Annotated[
        bool, typer.Option("--write", help="Replace the frozen files. This works once.")
    ] = False,
) -> None:
    """Rebuild the frozen fields from all raw texts and count what changes. Without --write, only
    count."""
    with explained():
        done = build.rebuild(load_settings(), write)
    typer.echo(f"merged values changed: {sum(done.changed.values())} of {done.fields}")
    for title, counts in (("field", done.changed), ("reader", done.reader_rows_changed)):
        for name, count in counts.items():
            typer.echo(f"  by {title}: {name} {count}")
    typer.echo(f"third readings that their quote does not hold: {done.unheld}")
    typer.echo("missing answers: 0")
    typer.echo("the frozen files are replaced and locked" if write else "dry run: nothing written")


def _drawn(settings: Settings) -> list[ReaderField]:
    path = settings.frozen / build.READER_FILE
    if not path.is_file():
        raise ValueError(f"{path} does not exist yet; run `mr fields build` first")
    return refcheck.draw([ReaderField.model_validate(row) for row in read_jsonl(path)], SEED)


@refcheck_app.command("export")
def refcheck_export() -> None:
    """Write the sheet of 50 fields for the owner to check by hand."""
    settings = load_settings()
    with explained():
        drawn = _drawn(settings)
        postings, _ = build.find_postings(settings)
        openings = read_openings(settings)
        path = refcheck.export(settings, drawn, postings, openings, load_guide(settings.prompts))
    gone = [row for row in drawn if row.content_hash not in postings]
    if gone:
        lost = {row.content_hash for row in gone}
        for opening in openings:
            if opening.content_hash in lost:
                typer.echo(f"{refcheck.GONE}: {opening.opening_id}")
        typer.echo(f"{len(gone)} of {len(drawn)} drawn fields cannot be checked; none was redrawn")
    typer.echo(f"{path}: {len(drawn) - len(gone)} fields to check; see README.txt beside it")


@refcheck_app.command("import")
def refcheck_import() -> None:
    """Check the sheet the owner filled in and store it. Only the owner may fill it in."""
    settings = load_settings()
    with explained():
        text = (refcheck.folder(settings) / "sheet.csv").read_text("utf-8")
        drawn = _drawn(settings)
        checks = refcheck.read_sheet(text, drawn)
        gone = refcheck.unavailable(text, drawn)
        if not checks:
            raise ValueError("no row is filled in")
        refcheck.store(settings, checks, gone)
    typer.echo(refcheck.progress(len(checks), len(gone)))
