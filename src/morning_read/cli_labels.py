"""`mr labels export|import|withdraw`: grades from independent people."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from morning_read.cli_base import explained, today
from morning_read.config import load_settings
from morning_read.labels import grades, packet

app = typer.Typer()
labels_app = typer.Typer(no_args_is_help=True, help="Grades from independent people.")
app.add_typer(labels_app, name="labels")


@labels_app.command("export")
def labels_export(
    payment: Annotated[
        str,
        typer.Option(
            "--payment", help="A sentence for the consent sheet, e.g. 'This is not paid.'"
        ),
    ],
    allow_missing: Annotated[
        bool, typer.Option("--allow-missing", help="Leave out slots whose posting text is gone.")
    ] = False,
) -> None:
    """Write one offline page per rater under work/labels/. Needs the raw posting texts."""
    with explained():
        done = packet.export(load_settings(), payment=payment, allow_missing=allow_missing)
    for rater, path in done.pages.items():
        low, high = done.hours[rater]
        typer.echo(f"{path}: {done.pairs[rater]} pairs, about {low} to {high} hours")
    typer.echo(f"slots: {done.slots}  left out for missing text: {done.without_text}")
    typer.echo("Send each person one page. Never send the owner_only folder or commit either.")


@labels_app.command("import")
def labels_import(
    files: Annotated[list[Path], typer.Argument(help="Files that raters sent back.")],
) -> None:
    """Check raters' files and store their grades in evals/human/grades.jsonl."""
    settings = load_settings()
    for path in files:
        with explained():
            try:
                read, stored = grades.import_file(settings, path, today())
            except ValueError as error:
                raise ValueError(f"{path}: {error}") from error
        full = sum(row.saw_full_text for row in read.rows)
        typer.echo(
            f"{read.rater}: {read.pairs} of {read.asked} pairs graded, {len(read.rows)} rows "
            f"stored, {full} with the full text seen, {read.removed} left out (posting removed)"
        )
        typer.echo(f"human labels: {grades.collected(stored)} of {packet.PLANNED} planned")
        missing = grades.still_missing(packet.read_key(settings), stored)
    typer.echo("No report was changed.")
    if missing:
        typer.echo(f"{missing} slots still have no grade from their main rater. Wait for them:")
        typer.echo("an estimate from part of the sample would be wrong.")
    else:
        typer.echo("Every slot in the packet has its grade. Run `make report` to use them.")


@labels_app.command("withdraw")
def labels_withdraw(rater: Annotated[str, typer.Argument(help="r1, r2 or r3")]) -> None:
    """Delete every stored grade of one rater, at that person's request."""
    settings = load_settings()
    with explained():
        if rater not in packet.RATERS:
            raise ValueError(f"rater must be one of {', '.join(packet.RATERS)}")
        before = len(grades.load(settings))
        left = grades.store(settings, rater, [])
    typer.echo(f"{rater}: {before - len(left)} rows deleted; delete the file they sent as well")
    typer.echo(f"human labels: {grades.collected(left)} of {packet.PLANNED} planned")
