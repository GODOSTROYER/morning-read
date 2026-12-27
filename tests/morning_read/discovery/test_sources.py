import sys
from pathlib import Path
from zipfile import ZipFile

import pytest

from morning_read.discovery import sources


def test_source_rows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        sources,
        "_roles",
        lambda path: iter([("  CS   Lead ", ' "Coach for 5 years." | None '), ("Empty", None)]),
    )
    with ZipFile(tmp_path / "tech.zip", "w") as archive:
        archive.writestr(
            "job_dataset.csv",
            "\ufeffTitle,Responsibilities,Skills,YearsOfExperience,Contact,Location\r\n"
            'Engineer,"Build,\nship",C#; SQL,2-5 years,unused,unused\r\n'
            "Analyst,Read reports,,3\u20136,unused,unused\r\n"
            "Writer,Edit,,5+,unused,unused\r\n"
            "Intern,Observe,,0,unused,unused\r\n"
            "Manager,Manage,,6-2,unused,unused\r\n"
            "Designer,Design,,2 years preferred,unused,unused\r\n"
            ",Missing title,,3,unused,unused\r\n",
        )
    with ZipFile(tmp_path / "onet.zip", "w") as archive:
        archive.writestr(
            "db_31_1_csv/task_statements.csv",
            "Title,Task\nCook,Prep food\nCook,Make sauces\n",
        )

    assert list(sources.source_rows(tmp_path)) == [
        ("roles", "CS Lead", "Coach for 5 years.", ""),
        ("tech", "Engineer", "Build, ship. Skills: C#; SQL", "2 years"),
        ("tech", "Analyst", "Read reports", "3 years"),
        ("tech", "Writer", "Edit", "5 years"),
        ("tech", "Intern", "Observe", "0 years"),
        ("tech", "Manager", "Manage", ""),
        ("tech", "Designer", "Design", ""),
        ("onet", "Cook", "Prep food", ""),
        ("onet", "Cook", "Make sauces", ""),
    ]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["onet.zip", "tech.zip"]


def test_missing_parquet_extra(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", None)
    with pytest.raises(RuntimeError, match="pyarrow"):
        next(sources.source_rows(tmp_path))
