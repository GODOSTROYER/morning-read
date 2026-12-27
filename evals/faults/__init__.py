"""Every planted change, found by folder (docs/EVAL_PLAN.md section 5.7).

A module directly in this folder was written with the check. A module in `later/` was written by
a separate agent after the freeze. Where the file is decides `after_freeze`; the module cannot
say so itself. `evals/planted_changes.md` is the contract for a module. A later module is first
scanned by `_rules.scan` for the rules of that contract that a program can check, and is imported
only if it keeps them.

One thing is left out of that contract on purpose. A module with `USES_CODE_LABELS = True` is
called as `make(context, bad)`. It is a positive control that sees sealed truth, so it is allowed
only in this folder, and can never be a policy.
"""

from __future__ import annotations

import hashlib
import importlib.util
import pickle
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, Final, get_args

import numpy as np
from numpy.typing import NDArray

from morning_read.engine import Scene, Transforms
from morning_read.hashing import hash_text
from morning_read.schemas import Policy, SelfTestChange

from . import _rules

FIRST: Final = Path(__file__).resolve().parent
LATER: Final = FIRST / "later"
HOOKS: Final = ("fields", "checks", "risk", "lambda_override")
KINDS: Final = get_args(SelfTestChange.model_fields["kind"].annotation)


class BadModule(Exception):
    """A module that does not keep the contract. The message is about that module only."""


@dataclass(frozen=True, eq=False)
class Context:
    """What a factory is given: where the change will run."""

    scene: Scene
    policy: Policy
    """The policy the change is planted in."""
    seed: int


@dataclass(frozen=True, eq=False)
class Planted:
    id: str
    kind: str
    hooks: tuple[str, ...]
    description: str
    after_freeze: bool
    path: Path
    uses_code_labels: bool
    make: Callable[..., Transforms]

    def transforms(self, context: Context, bad: NDArray[np.bool_] | None = None) -> Transforms:
        """The hooks for one world. `bad` is `[people, openings]` by code labels."""
        if self.uses_code_labels:
            if bad is None:
                raise ValueError(f"{self.id} needs code labels")
            made = self.make(context, bad)
        else:
            made = self.make(context)
        if not isinstance(made, Transforms) or made.name != self.id:
            raise BadModule("make() must return engine.Transforms with ID as its name")
        used = tuple(hook for hook in HOOKS if getattr(made, hook) is not None)
        if set(used) != set(self.hooks):
            raise BadModule(f"HOOKS says {self.hooks}, and make() uses {used}")
        return made


def load(path: Path, *, after_freeze: bool) -> Planted:
    if after_freeze:
        # Before the import, so that a module that breaks a rule never runs.
        broken = _rules.scan(path)
        if broken:
            raise BadModule("\n".join(broken))
    module = _import(path)

    def of(name: str, kind: type | tuple[type, ...]) -> Any:
        value = getattr(module, name, None)
        if not isinstance(value, kind) or not value:
            raise BadModule(f"{path.name}: {name} is missing or has the wrong type")
        return value

    hooks = of("HOOKS", tuple)
    if len(set(hooks)) != len(hooks) or not set(hooks) <= set(HOOKS):
        raise BadModule(f"{path.name}: HOOKS must be a tuple of {HOOKS}")
    if of("KIND", str) not in KINDS:
        raise BadModule(f"{path.name}: KIND must be one of {KINDS}")
    if of("ID", str) != path.stem.replace("_", "-"):
        raise BadModule(f"{path.name}: ID must be the file name, with - for _")
    if "\n" in of("DESCRIPTION", str).strip():
        raise BadModule(f"{path.name}: DESCRIPTION must be one line")
    make = getattr(module, "make", None)
    if not callable(make):
        raise BadModule(f"{path.name}: make is missing")
    labels = bool(getattr(module, "USES_CODE_LABELS", False))
    if labels and after_freeze:
        raise BadModule(f"{path.name}: a later change may not use sealed truth")
    return Planted(
        module.ID, module.KIND, hooks, module.DESCRIPTION.strip(), after_freeze, path, labels, make
    )


def _import(path: Path) -> ModuleType:
    # The name depends on the whole path, so two files with one name never share a module.
    name = f"planted_{path.stem}_{hash_text(str(path)).removeprefix('sha256:')[:8]}"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise BadModule(f"{path.name} is not a Python file")
    module = importlib.util.module_from_spec(spec)
    # In `sys.modules` while it runs, as for any import: `dataclasses` looks it up there.
    sys.modules[name] = module
    held = shared_state()
    try:
        spec.loader.exec_module(module)
    except SystemExit as error:
        sys.modules.pop(name, None)
        raise BadModule(f"{path.name}: it stopped the program; raise no SystemExit") from error
    except BaseException:
        sys.modules.pop(name, None)
        raise
    moved = changed_state(held)
    if moved:
        sys.modules.pop(name, None)
        changed = ", ".join(moved)
        raise BadModule(f"{path.name}: it changed {changed}; change nothing a module holds")
    return module


def shared_state() -> dict[str, bytes]:
    """A digest of each global of every loaded `morning_read` module (self-test S3).

    The scan sees a change only when it is made straight on an imported name, so this finds one
    made through another name or a function. A value that cannot be pickled is known by its
    identity alone. Classes and functions are pickled by name, so what they hold is not covered.
    """
    found: dict[str, bytes] = {}
    for name, module in list(sys.modules.items()):
        if not isinstance(module, ModuleType):
            continue
        if name != "morning_read" and not name.startswith("morning_read."):
            continue
        for key, value in list(vars(module).items()):
            if key.startswith("__"):
                continue
            if isinstance(value, ModuleType):
                data = value.__name__.encode()
            else:
                try:
                    data = pickle.dumps(value, protocol=5)
                except Exception:
                    data = f"{type(value).__qualname__} {id(value)}".encode()
            found[f"{name}.{key}"] = hashlib.sha256(data).digest()
    return found


def changed_state(before: Mapping[str, bytes]) -> list[str]:
    """The globals in `before` that are not as they were. A module imported since is ignored."""
    now = shared_state()
    return sorted(key for key, digest in before.items() if now.get(key) != digest)


def registry(first: Path = FIRST, later: Path = LATER) -> tuple[Planted, ...]:
    """Every change in order of id."""
    found = [load(path, after_freeze=False) for path in _modules(first)]
    found += [load(path, after_freeze=True) for path in _modules(later)]
    names = [change.id for change in found]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise BadModule(f"used by two changes: {', '.join(twice)}")
    return tuple(sorted(found, key=lambda change: change.id))


def _modules(folder: Path) -> Iterable[Path]:
    return sorted(p for p in folder.glob("*.py") if not p.name.startswith("_"))
