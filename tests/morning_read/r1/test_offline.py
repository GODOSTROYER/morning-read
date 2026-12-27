"""The offline wrapper keeps the active interpreter and passes on child failures."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

WRAPPER = Path(__file__).with_name("offline.py")


def wrapper() -> ModuleType:
    spec = importlib.util.spec_from_file_location("offline_process_test", WRAPPER)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_python_child_keeps_the_active_environment() -> None:
    code = "import json, sys; print(json.dumps(sys.executable))"
    result = subprocess.run(
        [sys.executable, str(WRAPPER), "python", "-c", code],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    executable = json.loads(result.stdout.splitlines()[-1])
    assert Path(executable).resolve() == Path(sys.executable).resolve()


def test_windows_resolves_the_command_from_the_active_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    module = wrapper()
    expected = str(tmp_path / "active" / "python.exe")
    called: list[list[str]] = []

    def run(command: list[str]) -> subprocess.CompletedProcess[str]:
        called.append(command)
        return subprocess.CompletedProcess(command, 3)

    monkeypatch.delenv("MR_R1_URL", raising=False)
    monkeypatch.setattr(module, "WINDOWS", True)
    monkeypatch.setattr(module.shutil, "which", lambda name: expected if name == "python" else None)
    monkeypatch.setattr(module.subprocess, "run", run)
    assert module.main(["python", "-c", "raise SystemExit(3)"]) == 3
    assert called == [[expected, "-c", "raise SystemExit(3)"]]
