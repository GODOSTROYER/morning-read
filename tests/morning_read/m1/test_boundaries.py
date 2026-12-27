"""The four boundary rules of docs/ARCHITECTURE.md section 2, and a run with `evals/` absent.

The rules are checked on the import graph, read from the source with `ast`. Imports inside
functions count, and so do indirect ones. Every module is found by walking the folder, so a
module added later is covered without touching this file.
"""

import ast
import re
import shutil
import subprocess
import sys
from itertools import pairwise
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[3] / "src"
PACKAGE = "morning_read"
WEB_MAY_NOT_REACH = ("model_client", "packs", "capture", "fields.read", "prefs.read")
# Names of the sealed answers. No file of the package may hold one, not even in a comment. The one
# exception is the English phrase "the truth", which pages need to say what an interval holds.
SEALED = {
    "truth": re.compile(r"(?<!\bthe )truth", re.I),
    **{name: re.compile(re.escape(name), re.I) for name in ("cards.jsonl", "wide.jsonl")},
    "tables.yaml": re.compile(r"tables\.yaml", re.I),
}
Graph = dict[str, set[str]]


def import_graph(src: Path) -> Graph:
    """Module name to everything it imports, with names resolved to modules where they are ones."""
    files = {}
    for path in sorted((src / PACKAGE).rglob("*.py")):
        parts = path.relative_to(src).with_suffix("").parts
        files[".".join(parts[:-1] if parts[-1] == "__init__" else parts)] = path
    graph: Graph = {}
    for module, path in files.items():
        found: set[str] = set()
        package = module if path.name == "__init__.py" else module.rpartition(".")[0]
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Import):
                found |= {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    parents = package.split(".")
                    parents = parents[: len(parents) - node.level + 1]
                    base = ".".join([*parents, *([base] if base else [])])
                found.add(base)
                found |= {f"{base}.{a.name}" for a in node.names if f"{base}.{a.name}" in files}
            elif (  # with a fixed name it is an import like any other, and is followed as one
                isinstance(node, ast.Call)
                and ast.unparse(node.func).rpartition(".")[2] in ("import_module", "__import__")
                and node.args
            ):
                target = node.args[0]
                literal = isinstance(target, ast.Constant) and isinstance(target.value, str)
                found.add(target.value if literal else "<computed import>")  # type: ignore[attr-defined]
        # Importing a.b.c also runs a and a.b.
        for name in list(found):
            pieces = name.split(".")
            found |= {".".join(pieces[:n]) for n in range(1, len(pieces))}
        graph[module] = found - {module}
    return graph


def reach(graph: Graph, start: str) -> dict[str, list[str]]:
    """Everything a module imports, directly or not, with one path to each."""
    paths = {start: [start]}
    queue = [start]
    while queue:
        module = queue.pop()
        for name in sorted(graph.get(module, ())):
            if name not in paths:
                paths[name] = [*paths[module], name]
                queue.append(name)
    return paths


def inside(name: str, module: str) -> bool:
    return name == module or name.startswith(module + ".")


def hidden_imports(tree: ast.AST) -> list[str]:
    """Ways to load a module that the import graph cannot follow, and commands that run evals."""
    found = []
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
    }
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or "", *(alias.name for alias in node.names)]
            if node.module == "importlib" and set(names[1:]) <= {"resources", "metadata"}:
                continue
        elif isinstance(node, ast.Name):
            names = [node.id]
        elif isinstance(node, ast.Attribute):
            names = [node.attr]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in docstrings:
                continue
            names = [node.value]
            if re.search(r"\bevals\.\w|\bevals/\S+\.py\b|-m\s+evals\b", node.value):
                found.append("runs evals")
        elif isinstance(node, ast.List | ast.Tuple):
            texts = [e.value if isinstance(e, ast.Constant) else None for e in node.elts]
            if any(a == "-m" and str(b).startswith("evals") for a, b in pairwise(texts)):
                found.append("runs evals")
        found += [
            f"uses {loader}"
            for name in names
            for loader in ("importlib", "import_module", "__import__", "runpy")
            if name.split(".")[0] == loader
            and name not in ("importlib.resources", "importlib.metadata")
        ]
    return sorted(set(found))


def breaches(src: Path) -> list[str]:
    graph = import_graph(src)
    problems = []
    for module, imports in graph.items():
        if any(inside(name, "evals") for name in imports):
            problems.append(f"{module} imports evals")
        if "<computed import>" in imports:
            problems.append(f"{module} imports a computed name")
        if any(inside(name, "anthropic") for name in imports) and module != (
            f"{PACKAGE}.model_client"
        ):
            problems.append(f"{module} imports anthropic")
        if inside(module, f"{PACKAGE}.web"):
            for name, path in reach(graph, module).items():
                if any(inside(name, f"{PACKAGE}.{part}") for part in WEB_MAY_NOT_REACH):
                    problems.append(" -> ".join(path))
        if module == f"{PACKAGE}.stats":
            for name in reach(graph, module):
                top = name.split(".")[0]
                own = name in (module, PACKAGE)
                if not own and top != "numpy" and top not in sys.stdlib_module_names:
                    problems.append(f"{module} imports {name}")
    for path in sorted((src / PACKAGE).rglob("*.py")):
        for problem in hidden_imports(ast.parse(path.read_text("utf-8"))):
            problems.append(f"{path.relative_to(src)} {problem}")
    for path in sorted((src / PACKAGE).rglob("*")):
        if path.is_file() and path.suffix != ".pyc":
            text = path.read_text("utf-8", errors="replace")
            if re.search(r"evals\W{1,6}truth", text):
                problems.append(f"{path.relative_to(src)} contains the path evals/truth")
            problems += [
                f"{path.relative_to(src)} names {name}"
                for name, pattern in SEALED.items()
                if pattern.search(text)
            ]
    return problems


def test_the_package_keeps_its_boundaries() -> None:
    assert f"{PACKAGE}.model_client" in import_graph(SRC)
    assert breaches(SRC) == []


CLEAN = {
    "__init__.py": "",
    "model_client.py": "def ask():\n    import anthropic\n",
    "stats.py": "import math\nimport numpy as np\n",
    "engine.py": "from morning_read import stats\n",
    "web/__init__.py": "",
    "web/app.py": "from ..engine import stats\n",
}


def plant(tmp_path: Path, files: dict[str, str]) -> Path:
    for name, text in {**CLEAN, **files}.items():
        path = tmp_path / PACKAGE / (name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return tmp_path


def test_plain_words_about_evals_pass(tmp_path: Path) -> None:
    text = '"""Nothing here imports evals. The evals score it."""\nHELP = "see evals"\nRULE = "evals/verdict_rule.yaml"\n'
    text += 'NOTE = "intervals that hold the truth"\n'
    assert breaches(plant(tmp_path, {"risk.py": text})) == []


def test_a_clean_tree_passes(tmp_path: Path) -> None:
    assert breaches(plant(tmp_path, {})) == []


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"risk.py": "from evals.score import grade\n"}, "risk imports evals"),
        ({"risk.py": "def f():\n    import evals.score\n"}, "risk imports evals"),
        ({"risk.py": "P = 'evals/truth/cards.jsonl'\n"}, "contains the path evals/truth"),
        ({"risk.py": "P = root / 'evals' / 'truth'\n"}, "contains the path evals/truth"),
        ({"risk.py": "P = root / 'evals'\nQ = P / ('tr' 'uth')\nR = P / 'Truth'\n"}, "names truth"),
        ({"risk.py": "for path in root.glob('*/truth/*'): pass\n"}, "names truth"),
        ({"risk.py": "FOUND = root.rglob('cards.jsonl')\n"}, "names cards.jsonl"),
        ({"risk.py": "FOUND = root.rglob('wide.jsonl')\n"}, "names wide.jsonl"),
        ({"web/page.html": "<a href='tables.yaml'>"}, "names tables.yaml"),
        ({"risk.py": "from anthropic import Anthropic\n"}, "risk imports anthropic"),
        ({"risk.py": "import importlib\nimportlib.import_module(x)\n"}, "computed name"),
        ({"risk.py": "from importlib import import_module as load\nload('json')\n"}, "importlib"),
        ({"risk.py": "import importlib as i\ni.import_module(name='evals')\n"}, "importlib"),
        ({"risk.py": "import importlib\nf = importlib.import_module\n"}, "importlib"),
        ({"risk.py": "f = getattr(importlib, 'import_module')\n"}, "import_module"),
        ({"risk.py": "importlib.import_module('.score', package='evals')\n"}, "import_module"),
        ({"risk.py": "f = __import__\n"}, "__import__"),
        ({"risk.py": "import builtins\nbuiltins.__import__(name='evals')\n"}, "__import__"),
        ({"risk.py": "import runpy\nrunpy.run_module(x)\n"}, "runpy"),
        ({"risk.py": "run(['python', '-m', 'evals.simulate'])\n"}, "runs evals"),
        ({"risk.py": "run('python -m evals.simulate', shell=True)\n"}, "runs evals"),
        ({"risk.py": "ARGS = ('-m', 'evals')\n"}, "runs evals"),
        ({"risk.py": "ARGS = f'{python} evals/run.py'\n"}, "runs evals"),
        ({"stats.py": "import pandas\n"}, "stats imports pandas"),
        (
            {"stats.py": "from . import helper\n", "helper.py": "import yaml\n"},
            "stats imports yaml",
        ),
        (
            {"web/app.py": "import morning_read.packs\n", "packs.py": ""},
            "web.app -> morning_read.packs",
        ),
        (
            {
                "engine.py": "def f():\n    from .deep import x\n",
                "deep.py": "from . import model_client\n",
            },
            "web.app -> morning_read.engine -> morning_read.deep -> morning_read.model_client",
        ),
        (
            {
                "engine.py": "from .fields import merge\n",
                "fields/merge.py": "",
                "fields/read.py": "",
            }
            | {"fields/__init__.py": "from . import read\n"},
            "morning_read.fields -> morning_read.fields.read",
        ),
        (
            {"engine.py": "import importlib\nimportlib.import_module('morning_read.capture')\n"}
            | {"capture.py": ""},
            "morning_read.engine -> morning_read.capture",
        ),
    ],
)
def test_each_planted_breach_is_found(tmp_path: Path, files: dict[str, str], expected: str) -> None:
    problems = breaches(plant(tmp_path, files))
    assert any(expected in problem for problem in problems), problems


# What docs/ARCHITECTURE.md section 2 lets the modules of this milestone import.
MAY_IMPORT = {
    "schemas": set(),
    "text": {"schemas"},
    "config": {"schemas"},
    "model_client": {"schemas", "config"},
    "packs": {"model_client", "text"},
}


@pytest.mark.parametrize("module", sorted(MAY_IMPORT))
def test_first_modules_import_only_what_the_table_allows(module: str) -> None:
    imports = import_graph(SRC)[f"{PACKAGE}.{module}"]
    own = {name.removeprefix(f"{PACKAGE}.") for name in imports if name.startswith(f"{PACKAGE}.")}
    assert own <= MAY_IMPORT[module]


# Builds the database and decides a week for the dev people, and stops at any touch of `evals`.
DECIDE = """
import sys
from pathlib import Path

root = Path(sys.argv[1])
sys.path.insert(0, str(root / "src"))


def refuse(event, args):
    if event == "import" and str(args[0]).split(".")[0] == "evals":
        raise RuntimeError("the package imported evals")
    if event in ("open", "os.listdir", "os.scandir") and "evals" in Path(str(args[0])).parts:
        raise RuntimeError("the package opened evals")


sys.addaudithook(refuse)
import morning_read
from morning_read import build_db, db, engine, risk
from morning_read.config import load_settings
from morning_read.policies import load_policies
from morning_read.world import Scene, panel_from_events

assert Path(morning_read.__file__).is_relative_to(root), morning_read.__file__
settings = load_settings({"MR_ROOT": str(root)})
path = build_db.build(settings, root / "dev.sqlite", ("dev",)).path
database = db.connect(path)
corpus = db.load_corpus(database, settings.data)
scene = Scene(corpus, panel_from_events(db.load_people(database), corpus.dates))
size = len(risk.FEATURES)
model = risk.RiskModel("risk@1", -1.0, (0.0,) * size, (0.0,) * size, (1.0,) * size)
run = engine.run(scene, load_policies(root / "policies")["base"], model, 0.5, seed=1)
print("sent", int(run.sent.sum()))
"""


def test_the_package_decides_with_evals_absent(tmp_path: Path) -> None:
    repo = SRC.parent
    shutil.copytree(SRC, tmp_path / "src", ignore=shutil.ignore_patterns("__pycache__"))
    for part in ("data/frozen", "fixtures", "policies", "prompts"):
        shutil.copytree(repo / part, tmp_path / part)
    for path in (repo / "data").glob("*.*"):
        shutil.copy(path, tmp_path / "data")
    done = subprocess.run(
        [sys.executable, "-I", "-c", DECIDE, str(tmp_path)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert int(done.stdout.split()[-1]) > 0
