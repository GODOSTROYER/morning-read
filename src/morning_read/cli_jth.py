"""`mr jth`: the opt-in hiring-outcome stress test. Owner only; the owner supplies the file."""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path
from typing import Annotated

import typer

from morning_read.adapters import jth
from morning_read.cli_base import explained
from morning_read.config import SEED, load_settings

app = typer.Typer()


@app.command("jth")
def jth_command(
    data: Annotated[Path | None, typer.Option("--data", help="Your local CSV.")] = None,
    as_of: Annotated[
        str | None,
        typer.Option("--as-of", help="Last day the file covers. Default: its latest date."),
    ] = None,
) -> None:
    """Stress test on recorded hiring outcomes. Owner only. Needs MR_ACCEPT_JTH_NC=1."""
    typer.echo(jth.NOTICE)
    if os.environ.get("MR_ACCEPT_JTH_NC") != "1":
        typer.echo("Not run: set MR_ACCEPT_JTH_NC=1 to acknowledge these terms.", err=True)
        raise typer.Exit(3)
    out = load_settings().reports / "private"
    with explained():
        if data is None:
            raise ValueError("give the file with --data PATH")
        end = dt.date.fromisoformat(as_of) if as_of else None
        jth.run(data, out, SEED, typer.echo, end)
    typer.echo(f"written to {out}. Keep it out of git and out of any application.")
