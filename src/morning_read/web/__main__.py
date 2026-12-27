"""`python -m morning_read.web`: serve the demo from an already built database."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
import uvicorn

from morning_read.cli_base import explained
from morning_read.config import load_settings
from morning_read.web.app import create_app
from morning_read.web.demo import load


def serve(
    host: Annotated[str, typer.Option(help="Address to listen on.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port to listen on.")] = 8000,
    database: Annotated[
        Path | None, typer.Option(help="Default: data/build/morning.sqlite")
    ] = None,
) -> None:
    """Serve the pages. Reads committed files and the database, writes nothing."""
    with explained():
        app = create_app(load(load_settings(), database))
    typer.echo(
        f"morning-read is ready at http://{'localhost' if host == '0.0.0.0' else host}:{port}"
    )
    # No access log: a request line could hold something that a visitor typed.
    uvicorn.run(app, host=host, port=port, access_log=False, log_level="warning")


if __name__ == "__main__":
    typer.run(serve)
