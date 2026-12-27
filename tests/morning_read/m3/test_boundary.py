"""`stats` imports numpy and the standard library only; `gate` adds at most `schemas`."""

from __future__ import annotations

import ast
import sys

import pytest

from ._common import ROOT


def _imports(module: str) -> set[str]:
    tree = ast.parse((ROOT / "src" / "morning_read" / f"{module}.py").read_text())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add("." * node.level + (node.module or ""))
    return names


@pytest.mark.parametrize(
    ("module", "extra"), [("stats", set()), ("gate", {"morning_read.schemas"})]
)
def test_imports(module: str, extra: set[str]) -> None:
    for name in _imports(module):
        top = name.split(".")[0]
        assert top == "numpy" or top in sys.stdlib_module_names or name in extra, name


@pytest.mark.parametrize("module", ["stats", "gate"])
def test_no_clock_and_no_unseeded_randomness(module: str) -> None:
    source = (ROOT / "src" / "morning_read" / f"{module}.py").read_text()
    for banned in ("default_rng()", "np.random.seed", "import random", "datetime", "import time"):
        assert banned not in source
