"""`mr labels export|import|status|withdraw|replace`: grades from independent people."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from morning_read.cli_base import explained, today
from morning_read.config import Settings, load_settings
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
    typer.echo("Send each person one page. Never send the owner_only folder, and commit neither.")


@labels_app.command("import")
def labels_import(
    files: Annotated[list[Path], typer.Argument(help="Files that raters sent back.")],
) -> None:
    """Check raters' files and store their grades in evals/human/grades.jsonl."""
    settings = load_settings()
    for path in files:
        with explained():
            try:
                read = grades.import_file(settings, path, today())
            except ValueError as error:
                raise ValueError(f"{path}: {error}") from error
        full = sum(row.saw_full_text for row in read.rows)
        typer.echo(
            f"{read.rater}: {read.pairs} of {read.asked} pairs graded, {len(read.rows)} rows "
            f"stored, {full} with the full text seen, {read.removed} left out (posting removed)"
        )
    _status(settings)
    typer.echo("No report was changed.")


@labels_app.command("status")
def labels_status() -> None:
    """How many grades are back, and which slots are still open, by rater code."""
    _status(load_settings())


def _status(settings: Settings) -> None:
    with explained():
        key = packet.read_key(settings)
        stored = grades.load(settings)
        found = grades.counts(packet.read_sample(settings), stored)
        waiting = grades.still_open(settings, key)
    for rater in waiting:
        name = f"{rater.rater} (withdrawn)" if rater.withdrawn else rater.rater
        typer.echo(f"{name}: {len(rater.main)} main and {len(rater.shared)} shared slots not back")
        for what, open_slots in (("main", rater.main), ("shared", rater.shared)):
            if open_slots:
                typer.echo(f"  {what}: {' '.join(open_slots)}")
    if key.without_text:
        typer.echo(f"on no page, because the posting text is gone: {len(key.without_text)}")
    for count in found:
        typer.echo(count.line())
    if not stored:
        typer.echo(f"human labels 0 of {packet.PLANNED} planned")
        return
    if any(rater.main and not rater.withdrawn for rater in waiting):
        typer.echo("Some grades may still come. A report made now counts them as lost.")
    else:
        typer.echo("Nothing more is expected. To use the grades, follow")
        typer.echo('"How a new input reaches the page" in docs/HANDOVER.md.')


@labels_app.command("withdraw")
def labels_withdraw(rater: Annotated[str, typer.Argument(help="For example r2")]) -> None:
    """Delete every stored grade of one rater, at that person's request."""
    settings = load_settings()
    with explained():
        deleted = grades.withdraw_rater(settings, rater)
    typer.echo(f"{rater}: {deleted} rows deleted, page deleted. Delete the file they sent as well.")
    typer.echo(f"Their slots count as lost. Optional: `mr labels replace {rater}` makes a page for")
    typer.echo("another person, who then grades the same pairs under a new code.")
    _status(settings)


@labels_app.command("replace")
def labels_replace(rater: Annotated[str, typer.Argument(help="A code that has withdrawn")]) -> None:
    """Optional: give the pairs of a rater who withdrew to another person, under a new code."""
    settings = load_settings()
    with explained():
        _, new, page = packet.replace(settings, rater)
    low, high = page.hours
    path = packet.page_path(settings, new)
    typer.echo(f"{path}: {page.pairs} pairs, about {low} to {high} hours")
    _status(settings)
