"""The `mr` command. Only the command modules read the clock."""

from __future__ import annotations

import json
from typing import Annotated

import httpx
import typer

from morning_read import cli_capture, cli_db, cli_fields, cli_jth, cli_labels, packs, preflight
from morning_read.cli_base import explained, today
from morning_read.config import Settings, load_settings
from morning_read.model_client import TASKS, lock_prompt, prompt_problems, write_file

app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False)
packs_app = typer.Typer(no_args_is_help=True, help="Work packs for recording agents.")
prompts_app = typer.Typer(no_args_is_help=True, help="Prompt templates and their lock.")
app.add_typer(packs_app, name="packs")
app.add_typer(prompts_app, name="prompts")
app.add_typer(cli_capture.app)
app.add_typer(cli_fields.app)
app.add_typer(cli_jth.app)
app.add_typer(cli_db.app)
app.add_typer(cli_labels.app)


@app.callback()
def main() -> None:
    """morning-read: a release check for what a career agent decides to send."""


@app.command("preflight")
def preflight_command() -> None:
    """Ask each host the build needs for one reply. Needs network."""
    with httpx.Client(timeout=20, follow_redirects=False) as client:
        results = preflight.check_hosts(client)
    for host, check in results.items():
        typer.echo(f"{host}: {check.status} ({check.detail})")
    write_file(load_settings().reports / "preflight.json", preflight.report(results, today()))


# --------------------------------------------------------------------------------------
# Packs
# --------------------------------------------------------------------------------------

TaskOption = Annotated[str, typer.Option("--task", help="One of the nine tasks.")]
PromptOption = Annotated[
    str | None, typer.Option("--prompt", help="Prompt version. Default: the newest locked one.")
]


def newest_prompt(settings: Settings, task: str) -> str:
    path = settings.prompts / "LOCK.json"
    locked = json.loads(path.read_text("utf-8")) if path.exists() else {}
    numbers = [int(v.partition("@")[2]) for v in locked if v.partition("@")[0] == task]
    if not numbers:
        raise ValueError(f"no locked prompt for {task}; add one with `mr prompts lock {task}@1`")
    return f"{task}@{max(numbers)}"


def _known(task: str) -> None:
    if task not in TASKS:
        raise ValueError(f"no task called {task!r}; tasks are {', '.join(sorted(TASKS))}")


@packs_app.command("plan")
def packs_plan(task: TaskOption, prompt: PromptOption = None) -> None:
    """Count the items, per group and against the cap. Writes nothing."""
    settings = load_settings()
    with explained():
        _known(task)
        version = prompt or newest_prompt(settings, task)
        plan = packs.plan(settings, task, packs.read_items(settings, task), version)
    typer.echo(f"task: {task}  prompt: {version}")
    typer.echo(f"items: {plan.items}  cap: {plan.cap or 'none'}  within cap: {plan.within_cap}")
    for group in plan.groups:
        name = "-" if group.group is None else group.group
        typer.echo(f"  group {name}: {group.items} items, {group.within_cap} within the cap")
    typer.echo(f"done: {plan.done}  out: {plan.waiting}  unlabelled: {plan.unlabelled}")
    typer.echo(f"to export: {plan.to_export} in {plan.packs} packs")


@packs_app.command("export")
def packs_export(task: TaskOption, prompt: PromptOption = None) -> None:
    """Write packs for every item that has no answer yet."""
    settings = load_settings()
    with explained():
        _known(task)
        version = prompt or newest_prompt(settings, task)
        ids = packs.export(settings, task, packs.read_items(settings, task), version)
    for pack_id in ids:
        typer.echo(f"{settings.packs / pack_id}.json -> {settings.answers / pack_id}.json")
    typer.echo(f"exported: {len(ids)} packs" if ids else "nothing to export")


@packs_app.command("import")
def packs_import(
    task: TaskOption,
    astra: Annotated[
        bool, typer.Option("--astra", help="These judge packs were answered by GPT-6.3 Astra High.")
    ] = False,
    close: Annotated[
        list[str] | None,
        typer.Option(
            "--close",
            metavar="PACK_ID",
            help="Close a pack whose agent is done but whose answer file is broken or missing. "
            "Its items go back out. May be given more than once.",
        ),
    ] = None,
) -> None:
    """Check finished answers and store the ones that pass."""
    with explained():
        report = packs.import_answers(load_settings(), task, today(), close or (), astra=astra)
    for rejection in report.rejected:
        typer.echo(f"rejected {rejection.pack_id} {rejection.item_id or '-'}: {rejection.reason}")
    typer.echo(
        f"packs: {len(report.packs)}  accepted: {report.accepted}  rejected: {len(report.rejected)}"
    )


@packs_app.command("status")
def packs_status(
    task: Annotated[str | None, typer.Option("--task", help="Default: every task.")] = None,
) -> None:
    """Answers stored, still out, to retry and given up, per task."""
    with explained():
        rows = packs.status(load_settings(), task)
    typer.echo(f"{'task':16}{'done':>8}{'out':>8}{'retry':>8}{'unlabelled':>12}")
    for row in rows:
        typer.echo(
            f"{row.task:16}{row.done:>8}{row.waiting:>8}{row.to_retry:>8}{row.unlabelled:>12}"
        )


@packs_app.command("short-quotes")
def packs_short_quotes() -> None:
    """Count stored answers whose quote is shorter than import allows now. Changes nothing."""
    with explained():
        rows = packs.short_quotes(load_settings())
    typer.echo(f"{'task':16}{'answers':>9}{'quotes':>9}{'short':>7}{'answers':>9}{'no text':>9}")
    for row in rows:
        typer.echo(
            f"{row.task:16}{row.answers:>9}{row.quotes:>9}{row.short:>7}"
            f"{row.short_answers:>9}{row.unread:>9}"
        )


# --------------------------------------------------------------------------------------
# Prompts
# --------------------------------------------------------------------------------------


@prompts_app.command("lock")
def prompts_lock(version: str) -> None:
    """Record a new template, for example judge_fit@2. A locked version never changes."""
    with explained():
        lock_prompt(load_settings().prompts, version)
    typer.echo(f"locked {version}")


@prompts_app.command("check")
def prompts_check() -> None:
    """Compare every template with prompts/LOCK.json."""
    problems = prompt_problems(load_settings().prompts)
    for problem in problems:
        typer.echo(problem)
    if problems:
        raise typer.Exit(1)
    typer.echo("prompts match their lock")


if __name__ == "__main__":
    app()
