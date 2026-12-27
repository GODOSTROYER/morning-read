import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from morning_read.discovery import sources

_HEADER = "Title,Responsibilities,Skills,YearsOfExperience,Contact\n"
_TECH = _HEADER + "Pilot,Fly,Maps,3+,private\n"
_ONET = "Title,Task,Contact\nPilot,Check gauges,private\n"


@pytest.mark.parametrize(
    ("cell", "minimum"),
    [
        (" 1 \u2013 4\n YEARS ", "1 year"),
        ("0", "0 years"),
        ("5+ years", "5 years"),
        ("2 years or equivalent", ""),
        ("4-1", ""),
        ('"2"', ""),
        ("3 | None", ""),
        ("2 months", ""),
        ("", ""),
    ],
)
def test_experience_cell(cell: str, minimum: str) -> None:
    assert sources.minimum_experience(cell) == minimum


def _zip(folder: Path, name: str, body: str) -> None:
    member = "job_dataset.csv" if name == "tech" else "db_31_1_csv/task_statements.csv"
    with ZipFile(folder / f"{name}.zip", "w") as archive:
        archive.writestr(member, body)


@pytest.fixture
def inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(sources, "_roles", lambda path: iter([("Chef", "Cook")]))
    _zip(tmp_path, "tech", _TECH)
    _zip(tmp_path, "onet", _ONET)
    return tmp_path


@pytest.mark.parametrize(
    "body",
    [
        "",
        _HEADER,
        _HEADER + " ,Fly,Maps,3+,private\n",
        _HEADER.replace("Skills", "Other"),
        _HEADER.replace("Contact", "Responsibilities") + "Pilot,Fly,Maps,3+,private\n",
        _HEADER + "Pilot,Fly,Maps,private\n",
        _HEADER + "Pilot,Fly,Maps,3+,private,extra\n",
        _HEADER + 'Pilot,Fly,Maps,3+,"private\n',
        _HEADER + "Pilot,Fly\x00more,Maps,3+,private\n",
    ],
)
def test_reject_broken_csv(inputs: Path, body: str) -> None:
    _zip(inputs, "tech", body)
    with pytest.raises(ValueError) as error:
        list(sources.source_rows(inputs))
    assert "private" not in str(error.value)


def test_only_roles_descriptions_have_formatting_artifacts(inputs: Path) -> None:
    _zip(inputs, "tech", _HEADER + 'Pilot,"Test ""ready""",,2.5,private\n')
    _zip(inputs, "onet", 'Title,Task\nPilot,"Check ""ready"" | None"\n')
    assert list(sources.source_rows(inputs)) == [
        ("roles", "Chef", "Cook", ""),
        ("tech", "Pilot", 'Test "ready"', ""),
        ("onet", "Pilot", 'Check "ready" | None', ""),
    ]


def test_kaggle_responsibilities_without_skills_or_onet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _zip(tmp_path, "tech", _TECH)
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", None)
    assert list(sources.source_rows(tmp_path, ("tech",), include_skills=False)) == [
        ("tech", "Pilot", "Fly", "3 years")
    ]
    assert list(sources.source_rows(tmp_path, ())) == []
    with pytest.raises(ValueError):
        list(sources.source_rows(tmp_path, ("tech", "other")))
    with pytest.raises(FileNotFoundError):
        list(sources.source_rows(tmp_path, ("onet",)))


def test_kaggle_only(inputs: Path) -> None:
    assert list(sources.source_rows(inputs, ("roles", "tech"))) == [
        ("roles", "Chef", "Cook", ""),
        ("tech", "Pilot", "Fly. Skills: Maps", "3 years"),
    ]


@pytest.mark.parametrize("invalid", [0, False, b"text", ["text"]])
def test_reject_non_string_roles(
    inputs: Path, monkeypatch: pytest.MonkeyPatch, invalid: object
) -> None:
    monkeypatch.setattr(sources, "_roles", lambda path: iter([("Chef", invalid), ("Cook", "Prep")]))
    with pytest.raises(ValueError):
        list(sources.source_rows(inputs))


def test_parquet_projection_and_schema(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def batches(batch_size: int, columns: list[str]) -> list[SimpleNamespace]:
        assert columns == ["job_title", "description"]
        data = {"job_title": ["Chef"], "description": ['Mix "salt" | None']}
        return [SimpleNamespace(to_pydict=lambda: data)]

    schema = SimpleNamespace(names=["job_title", "description", "contact"])
    table = SimpleNamespace(schema_arrow=schema, iter_batches=batches)
    parquet = SimpleNamespace(ParquetFile=lambda path: nullcontext(table))
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", parquet)
    assert list(sources.source_rows(tmp_path, ("roles",))) == [("roles", "Chef", 'Mix "salt"', "")]
    schema.names.remove("description")
    with pytest.raises(ValueError):
        list(sources.source_rows(tmp_path, ("roles",)))
