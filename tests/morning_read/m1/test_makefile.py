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
