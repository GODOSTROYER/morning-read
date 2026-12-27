"""Every target that the Makefile promises does something or says that it is not built."""

import re
import subprocess
from pathlib import Path

import pytest

MAKEFILE = Path(__file__).resolve().parents[3] / "Makefile"
TEXT = MAKEFILE.read_text("utf-8").replace("\\\n", " ")
PROMISED = [name for line in re.findall(r"^\.PHONY:(.*)$", TEXT, re.M) for name in line.split()]


@pytest.mark.parametrize("target", sorted(set(PROMISED)))
def test_a_promised_target_has_a_rule(target: str) -> None:
    """Without one, make says "nothing to be done" and exits 0, which looks like a pass."""
    rule = re.search(rf"^{re.escape(target)}:([^\n]*)\n(\t[^\n]+)?", TEXT, re.M)
    assert rule and (rule[1].strip() or rule[2])


def test_a_target_that_is_not_built_yet_fails(tmp_path: Path) -> None:
    pending = re.findall(r"^([\w-]+):\n\t@echo \"not built yet", TEXT, re.M)
    for target in pending:
        done = subprocess.run(
            ["make", "-f", str(MAKEFILE), target], cwd=tmp_path, capture_output=True, text=True
        )
        assert done.returncode != 0 and "not built yet" in done.stdout


def _folders(variable: str) -> list[str]:
    line = re.search(rf"^{variable} := *(.*)$", TEXT, re.M)
    assert line, f"the Makefile has no list called {variable}"
    return line[1].split()


def test_every_test_folder_is_in_check_or_named_as_being_built() -> None:
    """A new folder cannot fall outside `make check` without anyone saying so."""
    in_check, being_built = _folders("IN_CHECK"), _folders("BEING_BUILT")
    here = {path.parent.name for path in MAKEFILE.parent.glob("tests/morning_read/*/test_*.py")}
    assert sorted(in_check + being_built) == sorted(here)
    assert "r1" in in_check


def test_check_runs_its_list_of_folders_in_fast_mode() -> None:
    done = subprocess.run(
        ["make", "-n", "check"], cwd=MAKEFILE.parent, capture_output=True, text=True, check=True
    )
    [run] = [line for line in done.stdout.splitlines() if "pytest" in line]
    assert "MR_FAST=1" in run
    assert re.findall(r"tests/morning_read\S*", run) == [
        f"tests/morning_read/{name}" for name in _folders("IN_CHECK")
    ]
