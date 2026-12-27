"""`docs/HANDOVER.md` and `README.md`: every owner action is there, and what they name exists."""

import importlib.util
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
import typer.main

from morning_read import cli

REPO = Path(__file__).resolve().parents[3]
HANDOVER = REPO / "docs" / "HANDOVER.md"
README = REPO / "README.md"
BOTH = pytest.mark.parametrize("path", [HANDOVER, README], ids=lambda path: path.name)
MAY_BE_MISSING = {REPO / "docs" / "RESULTS.md"}
"""Generated from the report, which may not exist yet."""

# MILESTONES section 3, item 5: key words of each owner action, all in one heading.
ACTIONS = (
    ("wrong pick", "by hand"),
    ("50", "reference fields"),
    ("three labellers",),
    ("daily capture",),
    ("jth authors",),
    ("host", "container"),
    ("video", "message"),
)


def code(text: str) -> Iterator[str]:
    """Every command line in a code block, and every inline piece of code."""
    fence = re.compile(r"^ *```.*?\n(.*?)^ *```", re.M | re.S)
    for block in fence.findall(text):
        for line in block.replace("\\\n", " ").splitlines():
            yield line.split(" #")[0].strip()
    yield from re.findall(r"`([^`\n]+)`", fence.sub("", text))


def unknown_mr(command: str) -> str | None:
    """What is wrong with one `mr ...` command, or None."""
    words = command.split()
    found = typer.main.get_command(cli.app)
    while hasattr(found, "commands") and words != ["--help"]:
        if not words or words[0] not in found.commands:
            return f"no command {words[0] if words else '(none given)'!r}"
        found = found.commands[words.pop(0)]
    options = {name for param in found.params for name in param.opts} | {"--help"}
    wrong = [word for word in words if word.startswith("--") and word not in options]
    return f"no option {wrong}" if wrong else None


def make_targets() -> set[str]:
    return set(re.findall(r"^([a-z][\w-]*):", (REPO / "Makefile").read_text("utf-8"), re.M))


@pytest.mark.parametrize("words", ACTIONS, ids=lambda words: words[0])
def test_each_owner_action_has_a_heading(words: tuple[str, ...]) -> None:
    headings = re.findall(r"^#{2,3} (.+)$", HANDOVER.read_text("utf-8"), re.M)
    matching = [h for h in headings if all(word in h.lower() for word in words)]
    assert len(matching) == 1, headings


@BOTH
def test_every_mr_command_exists(path: Path) -> None:
    found = [
        rest
        for piece in code(path.read_text("utf-8"))
        for rest in re.findall(r"(?:^|\s)mr (.+)", piece)
    ]
    assert found or path == README
    assert {c: problem for c in found if (problem := unknown_mr(c))} == {}


def test_a_command_that_does_not_exist_is_noticed() -> None:
    assert unknown_mr("labels export --payment 'This is not paid.'") is None
    assert unknown_mr("labels --help") is None
    assert "make setup" in list(code("1. Run:\n\n   ```\n   make setup\n   ```\n"))
    assert unknown_mr("labels invent")
    assert unknown_mr("labels")
    assert unknown_mr("labels export --free")


@BOTH
def test_every_make_target_and_module_exists(path: Path) -> None:
    pieces = list(code(path.read_text("utf-8")))
    targets = {t for piece in pieces for t in re.findall(r"(?:^|\s)make ([a-z][\w-]*)", piece)}
    assert targets
    assert targets <= make_targets()
    modules = {m for piece in pieces for m in re.findall(r"python -m ([\w.]+)", piece)}
    assert [m for m in sorted(modules) if importlib.util.find_spec(m) is None] == []


@BOTH
def test_every_relative_link_points_to_a_file(path: Path) -> None:
    links = re.findall(r"\]\(([^)\s]+)\)", path.read_text("utf-8"))
    local = [link.partition("#")[0] for link in links if not re.match(r"https?:|#", link)]
    targets = {(path.parent / link).resolve() for link in local}
    assert targets
    assert {t for t in targets if not t.exists()} <= MAY_BE_MISSING


@BOTH
def test_no_percent_figure_and_no_email_address(path: Path) -> None:
    text = path.read_text("utf-8")
    assert re.findall(r"\d\s*(?:%|per ?cent)", text, re.I) == []
    assert re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", text) == []


def test_both_files_pass_the_claims_check(tmp_path: Path) -> None:
    """The script reads README.md but not the handover, so both are given to it as a README."""
    for path in (HANDOVER, README):
        (tmp_path / "README.md").write_text(path.read_text("utf-8"), "utf-8")
        script = [sys.executable, str(REPO / "scripts" / "check_claims.py")]
        done = subprocess.run([*script, "--root", str(tmp_path)], capture_output=True, text=True)
        assert done.returncode == 0, f"{path.name}\n{done.stdout}"


def test_the_readme_is_short_and_links_the_handover() -> None:
    text = README.read_text("utf-8")
    assert len(text.splitlines()) < 120
    assert "(docs/HANDOVER.md)" in text
    assert "(docs/RESULTS.md)" in text


def status_done() -> dict[str, bool]:
    """Each step of the status table, and whether the repository shows it as done."""
    makefile = (REPO / "Makefile").read_text("utf-8")
    in_check = re.search(r"^IN_CHECK := (.*)$", makefile, re.M)
    assert in_check
    done = {
        "Freeze of the check": (REPO / "evals" / "GATE_FROZEN.json").is_file(),
        "Self-test on planted changes": (REPO / "reports" / "selftest.json").is_file(),
        "Judging of fit by a model": any((REPO / "fixtures" / "judge_fit").glob("*.jsonl")),
        "Scored run on the 120 evaluation people": (REPO / "docs" / "RESULTS.md").is_file(),
        "Full demo (M8)": "m8" in in_check[1].split(),
    }
    # It fails while any of these is open, so it cannot be done before them.
    return {**done, "`make verify` passes": all(done.values())}


def test_the_status_table_claims_nothing_that_is_not_there() -> None:
    """ "Done" needs its evidence. "Not yet" may lag behind: judging, for one, takes many commits."""
    section = HANDOVER.read_text("utf-8").split("\n## Status\n")[1].split("\n## ")[0]
    rows = dict(re.findall(r"^\| (.+?) \| (Not yet|Done) \|", section, re.M))
    done = status_done()
    assert rows.keys() == done.keys()
    assert [step for step, state in rows.items() if state == "Done" and not done[step]] == []


def test_the_readme_points_to_the_status_table() -> None:
    assert "(docs/HANDOVER.md#status)" in README.read_text("utf-8")
