"""The rules of `evals/planted_changes.md` that a program can check, applied to the syntax tree.

A later change is scanned before it is imported, so a module that breaks a rule is never run.
Every name in the sets below is stated in the Rules section of the contract. The scan guards
against mistakes by an author who follows the contract. It is not a sandbox.

To see what a dotted name refers to, the scan imports modules, but only those it allows.
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
import inspect
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Final, NamedTuple

STANDARD: Final = frozenset(
    {
        "__future__", "abc", "bisect", "collections", "collections.abc", "copy", "dataclasses",
        "datetime", "decimal", "enum", "fractions", "functools", "heapq", "itertools", "math",
        "numbers", "operator", "re", "statistics", "string", "typing",
    }
)  # fmt: skip
NUMPY: Final = frozenset({"numpy", "numpy.linalg", "numpy.typing"})
OURS: Final = frozenset(
    {
        "morning_read", "morning_read.checks", "morning_read.engine", "morning_read.hashing",
        "morning_read.schemas", "morning_read.world",
    }
)  # fmt: skip
MODULES: Final = STANDARD | NUMPY | OURS
"""The only modules a later change may import."""

BUILTINS: Final = frozenset(
    {
        "breakpoint", "compile", "delattr", "eval", "exec", "getattr", "globals", "hash", "id",
        "input", "locals", "open", "setattr", "vars",
    }
)  # fmt: skip
"""Built-in names that may not be used. No name that starts with `__` may be used either."""

ATTRIBUTES: Final = frozenset(
    {
        "now", "today", "utcnow",
        "random",
        "DataSource", "fromfile", "genfromtxt", "load", "loadtxt", "memmap", "save", "savetxt",
        "savez", "savez_compressed", "tofile",
        "setflags", "writeable",
        "attrgetter", "methodcaller",
        "seterr", "set_printoptions",
    }
)  # fmt: skip
"""Names that may not follow a dot or be imported. Nor may any name that starts with `_`."""

CHANGES: Final = frozenset(
    {
        "add", "append", "clear", "discard", "extend", "fill", "insert", "itemset", "pop",
        "popitem", "put", "remove", "resize", "reverse", "setdefault", "sort", "update",
    }
)  # fmt: skip
"""Methods that change a value in place. They may not be called on a value a module holds."""

_MISSING: Final = object()
_TOPS: Final = frozenset(name.partition(".")[0] for name in STANDARD | NUMPY)


def scan(path: Path) -> list[str]:
    """Every rule the file breaks, as `name, line n: what`, in order of line. Empty if none."""
    if path.suffix != ".py":
        return [f"{path.name} is not a Python file"]
    try:
        tree = ast.parse(path.read_text("utf-8"), path.name)
    except (OSError, UnicodeDecodeError):
        return [f"{path.name} cannot be read"]
    except SyntaxError as error:
        return [f"{path.name}, line {error.lineno or 0}: the file does not parse"]
    found = sorted(set(_Scan(tree).problems))
    return [f"{path.name}, line {line}: {what}" for line, _, what in found]


class _Chain(NamedTuple):
    root: str | None
    """The name the chain starts at, or None if it starts at something else."""
    names: list[str]
    """The names after dots, from the root to the first subscript or call."""
    called: bool
    """Whether a call is part of the chain, so that its value is a new one."""


def _chain(node: ast.expr) -> _Chain:
    names: list[str] = []
    called = False
    while True:
        if isinstance(node, ast.Attribute):
            names.append(node.attr)
            node = node.value
        elif isinstance(node, ast.Subscript):
            names.clear()
            node = node.value
        elif isinstance(node, ast.Call):
            names.clear()
            called = True
            node = node.func
        elif isinstance(node, ast.Name):
            return _Chain(node.id, names[::-1], called)
        else:
            return _Chain(None, [], called)


class _Scan:
    def __init__(self, tree: ast.Module) -> None:
        self.problems: list[tuple[int, int, str]] = []
        self.bound: dict[str, str] = {}
        """Names bound by an import, to the dotted path that each stands for."""
        # Imports first, so that a name is known wherever it is used.
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                self.plain(node)
            elif isinstance(node, ast.ImportFrom):
                self.from_(node)
        for node in ast.walk(tree):
            self.visit(node)

    def refuse(self, node: ast.AST, what: str) -> None:
        self.problems.append((getattr(node, "lineno", 0), getattr(node, "col_offset", 0), what))

    # --- imports ---

    def plain(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name not in MODULES:
                self.refuse(node, f"`{alias.name}` may not be imported")
                continue
            top = alias.name.partition(".")[0]
            self.bound[alias.asname or top] = alias.name if alias.asname else top

    def from_(self, node: ast.ImportFrom) -> None:
        if node.level:
            self.refuse(node, "a relative import may not be used")
            return
        module = node.module or ""
        if module not in MODULES:
            self.refuse(node, f"`{module}` may not be imported")
            return
        for alias in node.names:
            if alias.name == "*":
                self.refuse(node, f"`from {module} import *` may not be used")
                continue
            if self.named(node, alias.name):
                continue
            full = f"{module}.{alias.name}"
            if full not in MODULES and _is_module(module, alias.name):
                self.refuse(node, f"`{full}` may not be imported")
                continue
            value = _MISSING if module == "__future__" else _value(full)
            if value is not _MISSING and self.reached(node, full, value):
                continue
            self.bound[alias.asname or alias.name] = full

    # --- every other node ---

    def visit(self, node: ast.AST) -> None:
        if isinstance(node, ast.Name):
            if node.id in BUILTINS or node.id.startswith("__"):
                self.refuse(node, f"`{node.id}` may not be used")
        elif isinstance(node, ast.Attribute):
            if not self.named(node, node.attr):
                self.dotted(node)
        elif isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.Delete)):
            targets = node.targets if isinstance(node, (ast.Assign, ast.Delete)) else [node.target]
            for target in targets:
                for each in _unpacked(target):
                    if isinstance(each, (ast.Attribute, ast.Subscript)):
                        self.changed(each, _chain(each))
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in CHANGES
        ):
            self.changed(node.func, _chain(node.func.value))

    def named(self, node: ast.AST, name: str) -> bool:
        """Refuse a name, after a dot or in an import, that the rules forbid."""
        if name in ATTRIBUTES:
            self.refuse(node, f"`{name}` may not be used")
            return True
        if name.startswith("_"):
            self.refuse(node, f"`{name}` is private and may not be used")
            return True
        return False

    def dotted(self, node: ast.Attribute) -> None:
        """A dotted name that starts at an import may reach only what the rules allow."""
        root, names, _ = _chain(node)
        if root not in self.bound or not names:
            return
        if any(name in ATTRIBUTES or name.startswith("_") for name in names):
            return  # refused where that name stands
        path = self.bound[root]
        value = _value(path)
        for name in names:
            if value is _MISSING:
                return
            found = inspect.getattr_static(value, name, _MISSING)
            if found is _MISSING and isinstance(value, ModuleType):
                full = f"{value.__name__}.{name}"
                if full in MODULES:
                    found = importlib.import_module(full)
                elif _is_module(value.__name__, name):
                    self.refuse(node, f"`{path}.{name}` is the module `{full}`, which may not be imported")  # fmt: skip
                    return
                else:
                    self.refuse(node, f"`{path}.{name}` is not a name in `{value.__name__}`")
                    return
            path, value = f"{path}.{name}", found
            if value is not _MISSING and self.reached(node, path, value):
                return

    def reached(self, node: ast.AST, path: str, value: object) -> bool:
        """Refuse a module, class or function that comes from a module the rules forbid."""
        if isinstance(value, ModuleType):
            origin: object = value.__name__
        elif inspect.isclass(value) or inspect.isroutine(value):
            origin = getattr(value, "__module__", None)
        else:
            return False
        if not isinstance(origin, str) or _allowed_origin(origin):
            return False
        self.refuse(node, f"`{path}` comes from `{origin}`, which may not be imported")
        return True

    def changed(self, node: ast.AST, chain: _Chain) -> None:
        """Refuse a change in place to a value that an imported module holds."""
        if chain.root not in self.bound or chain.called:
            return
        value = _value(self.bound[chain.root])
        for name in chain.names:
            if value is _MISSING:
                break
            value = inspect.getattr_static(value, name, _MISSING)
        loaded = isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load)
        if loaded and (isinstance(value, ModuleType) or inspect.isclass(value)):
            return  # a function of a module or a class, such as `np.sort(a)`
        self.refuse(node, f"`{chain.root}` was imported, and nothing in it may be changed")


def _unpacked(target: ast.expr) -> Iterator[ast.expr]:
    if isinstance(target, (ast.Tuple, ast.List)):
        for each in target.elts:
            yield from _unpacked(each)
    elif isinstance(target, ast.Starred):
        yield from _unpacked(target.value)
    else:
        yield target


def _allowed_origin(origin: str) -> bool:
    if origin in MODULES:
        return True
    top = origin.partition(".")[0]
    return top != "morning_read" and top.lstrip("_") in _TOPS


def _value(path: str) -> object:
    """What an allowed dotted path refers to. Only allowed modules are imported."""
    if path in MODULES:
        return importlib.import_module(path)
    module, _, name = path.rpartition(".")
    if module not in MODULES:
        return _MISSING
    return inspect.getattr_static(importlib.import_module(module), name, _MISSING)


def _is_module(package: str, name: str) -> bool:
    """Whether `package.name` is a module. `package` is allowed, so it may be imported."""
    try:
        return importlib.util.find_spec(f"{package}.{name}") is not None
    except (ImportError, ValueError, AttributeError):
        return False
