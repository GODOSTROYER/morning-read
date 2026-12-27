"""`mr build-db`."""

from __future__ import annotations

import typer

from morning_read import build_db
from morning_read.cli_base import explained
from morning_read.config import load_settings
from morning_read.model_client import FixtureMissing

app = typer.Typer()


@app.command("build-db")
def build_db_command() -> None:
    """Build data/build/morning.sqlite from committed files. Replaces the old file."""
    with explained():
        try:
            built = build_db.build(load_settings())
        except FixtureMissing as error:
            raise ValueError(str(error)) from error
    for name, count in built.rows.items():
        typer.echo(f"{name}: {count} rows")
    typer.echo(f"wrote {built.path}")
