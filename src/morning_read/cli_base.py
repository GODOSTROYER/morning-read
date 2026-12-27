"""What every command module shares: today's date and one-line errors."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from contextlib import contextmanager

import typer


def today() -> str:
    return dt.datetime.now(dt.UTC).date().isoformat()


@contextmanager
def explained() -> Iterator[None]:
    """Show an expected problem as one line and exit 2."""
    try:
        yield
    except (ValueError, OSError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(2) from error
