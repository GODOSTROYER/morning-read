"""`mr capture`, `freeze`, `refetch`, `corpus-verify`, `corpus-lock` and `remove`."""

from __future__ import annotations

import datetime as dt
import time
from collections import Counter
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Annotated, Final

import httpx
import typer

from morning_read import capture, corpus
from morning_read.cli_base import explained, today
from morning_read.config import SEED, Settings, load_settings

app = typer.Typer()

DateOption = Annotated[str | None, typer.Option("--date", help="YYYY-MM-DD. Default: today, UTC.")]


def _date(text: str | None) -> str:
    return dt.date.fromisoformat(text).isoformat() if text else today()


@contextmanager
def _polite(settings: Settings) -> Iterator[capture.PoliteGet]:
    with httpx.Client(timeout=90) as client:
        yield capture.PoliteGet(
            client, settings.raw / "http", time.monotonic, time.sleep, capture.removed_ids(settings)
        )


@app.command("capture")
def capture_command(date: DateOption = None) -> None:
    """Read every board in data/boards.yaml into data/raw/. Needs network, about two minutes."""
    settings = load_settings()
    with explained(), _polite(settings) as get:
        snapshot = capture.capture(settings, _date(date), get, tell=typer.echo)
    counts = Counter(poll.status for poll in snapshot.polls)
    listed = sum(len(poll.openings) for poll in snapshot.polls)
    states = ", ".join(f"{counts[state]} {state}" for state in ("complete", "short", "error"))
    typer.echo(f"{snapshot.capture_date}: {listed} openings on {len(snapshot.polls)} boards")
    typer.echo(f"boards: {states}")
    typer.echo(f"closed so far: {len(capture.closings(capture.read_snapshots(settings)))}")
    if not counts["complete"]:
        raise typer.Exit(1)


@app.command("freeze")
def freeze_command(date: DateOption = None) -> None:
    """Choose the corpus from one day's capture and write data/frozen/. Works once."""
    settings = load_settings()
    with explained():
        report = corpus.freeze(settings, _date(date), SEED)
    choice = report.choice
    typer.echo(f"listed: {report.listed}  in India: {report.in_india}")
    typer.echo(f"India by family: {_counts(report.by_family)}")
    typer.echo(f"after the cap of {choice.cap} per company: {_counts(choice.after_cap)}")
    typer.echo(f"chosen in India: {_counts(choice.chosen)}  outside India: {choice.abroad}")
    typer.echo(f"corpus: {len(choice.openings)} openings")


def _counts(counts: Mapping[str, int]) -> str:
    return ", ".join(f"{name} {number}" for name, number in counts.items())


@app.command("refetch")
def refetch_command(date: DateOption = None) -> None:
    """Restore raw text for frozen openings still online and record which are gone. Needs network."""
    settings = load_settings()
    with explained(), _polite(settings) as get:
        frozen = {row.opening_id: row.content_hash for row in corpus.read_openings(settings)}
        day = _date(date)
        found = capture.refetch(settings, frozen, day, get, tell=typer.echo)
        status = corpus.write_refetch_status(settings, found, day)
    absent = {
        state: [i for i in found.absent if status[i] == state] for state in ("missed", "gone")
    }
    groups = {
        "changed": found.changed, "missed once": absent["missed"], "gone": absent["gone"],
        "unread": found.unread,
    }  # fmt: skip
    for state, ids in groups.items():
        for opening_id in ids:
            typer.echo(f"{state}: {opening_id}")
    for opening_id in found.offices_only:
        typer.echo(f"changed in listed offices only: {opening_id}")
    typer.echo(f"content hashes that still match: {len(found.matching)} of {len(frozen)}")
    typer.echo("  ".join(f"{state}: {len(ids)}" for state, ids in groups.items()))
    if absent["missed"]:
        typer.echo("a job counts as gone after two complete polls: run `mr refetch` again")
    typer.echo("wrote data/refetch_status.jsonl; commit it")


@app.command("corpus-verify")
def corpus_verify_command(
    texts: Annotated[
        bool, typer.Option("--texts", help="Also check the raw texts on this disk.")
    ] = False,
    require_all: Annotated[
        bool, typer.Option("--require-all", help="As --texts, and fail if a text is missing.")
    ] = False,
) -> None:
    """Check data/frozen/ against its lock and the floors of docs/DATA.md section 3."""
    settings = load_settings()
    with explained():
        found = corpus.verify(settings)
        if texts or require_all:
            held = corpus.check_texts(settings)
            for state in ("missing", "altered"):
                found.notes += [f"{state}: {opening_id}" for opening_id in getattr(held, state)]
            found.notes.append(
                f"raw texts: {len(held.matching)} match, {len(held.missing)} missing, "
                f"{len(held.altered)} altered"
            )
            if held.altered:
                found.problems.append("a raw text is not the one the corpus was built from")
            if held.missing and require_all:
                found.problems.append("a raw text is missing")
    for line in (*found.notes, *(f"problem: {problem}" for problem in found.problems)):
        typer.echo(line)
    typer.echo("corpus-verify: FAILED" if found.problems else "corpus-verify: passed")
    if found.problems:
        raise typer.Exit(1)


@app.command("corpus-lock")
def corpus_lock_command() -> None:
    """Add newly frozen files to data/frozen/LOCK.json. Refuses if a listed file changed."""
    with explained():
        new = corpus.lock_new_files(load_settings())
    typer.echo(f"locked: {', '.join(new)}" if new else "nothing new to lock")


@app.command("near-duplicates")
def near_duplicates_command() -> None:
    """List frozen openings that repeat another one. Ids only. Needs the raw text."""
    settings = load_settings()
    with explained():
        groups = corpus.near_duplicates(settings)
        corpus.write_near_duplicates(settings, groups)
    typer.echo(f"groups: {len(groups)}  repeats: {sum(len(group) - 1 for group in groups)}")


BEFORE_SCORING: Final = """\
No scored run exists, so the risk model is fitted and the threshold chosen again, also after the freeze.
1. Correct by hand what is marked so above. Then commit every edited file outside data/raw/ and work/.
2. make after-removal
   makes reports/fields.json, reports/label_rates_dev.json, policies/risk@1.json and
   evals/measured_variances.json again, the database, and reports/wide.json if it exists.
3. make sim
   makes reports/power.json again from the new variances. It takes long: run it in the background.
   python -m evals.selftest power
   makes reports/power_by_change.json again, if it exists. About 40 minutes, in the background too.
4. make report
   if reports/report.json exists.
5. Commit the files that steps 2 to 4 changed. Then run make check, push and deploy a new image."""

AFTER_SCORING: Final = """\
A scored run exists, so nothing is fitted again and no threshold moves.
1. Correct by hand what is marked so above. Then commit every edited file outside data/raw/ and work/.
2. make after-removal
   makes reports/fields.json and reports/label_rates_dev.json again, and the database.
   Commit the two reports.
3. Make a new scored run: 'How a new input reaches the page' in docs/HANDOVER.md.
   It takes the thresholds as scored and says that a posting was removed. Commit what it writes.
4. Run make check, push and deploy a new image.
Keep as scored, and never build again for this: policies/risk@1.json, evals/measured_variances.json,
reports/power.json, reports/power_by_change.json, reports/wide.json, reports/selftest.json
and every threshold."""


def _remedy(path: str) -> str:
    """What to do about a file that still names a removed opening."""
    if path.startswith("data/build/"):
        return "run `mr build-db` again"
    if path in ("evals/label_sample.json", "evals/judge_plan.json"):
        return "leave it as the record of what was drawn"
    if path.startswith("data/frozen/"):
        return "a frozen file, so do not edit it by hand"
    return "make it again" if path.startswith("reports/") else "edit it by hand"


@app.command("remove")
def remove_command(
    opening: Annotated[str, typer.Option("--opening", help="The opening id.")],
    date: DateOption = None,
) -> None:
    """Delete an opening and its spans at its employer's request. See docs/HANDOVER.md."""
    with explained():
        settings = load_settings()
        done = corpus.remove(settings, opening, _date(date))
    for path in done.changed:
        typer.echo(f"edited: {path}")
    for path, line, match in done.matches:
        typer.echo(f"still names it, {_remedy(path)}: {path}:{line}: {match}")
    typer.echo(f"removed {opening}. Now follow 'After a removal' in docs/HANDOVER.md:")
    typer.echo(AFTER_SCORING if corpus.scored(settings) else BEFORE_SCORING)
