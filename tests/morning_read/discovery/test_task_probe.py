import csv
from io import StringIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from morning_read.discovery.task_probe import task_split


def _archive(path: Path, rows: list[tuple[str, str, str]], code: str = "O*NET-SOC Code") -> Path:
    stream = StringIO()
    writer = csv.writer(stream)
    writer.writerow((code, "Title", "Task"))
    writer.writerows(rows)
    with ZipFile(path, "w") as archive:
        archive.writestr("db_31_1_csv/task_statements.csv", stream.getvalue())
    return path


def test_one_query_per_code_and_separate_masked_documents(tmp_path: Path) -> None:
    rows = [
        ("11-1111.00", "Clock Maker", "Clock-maker, inspect springs 11-1111.00."),
        ("11-1111.00", "Clock Maker", "Oil bearings."),
        ("11-1111.00", "Clock Maker", "Polish dials."),
        ("22-2222.00", "Clock Maker", "Cast brass."),
        ("22-2222.00", "Clock Maker", "Repair molds."),
    ]
    path = tmp_path / "onet.zip"
    split = task_split(_archive(path, rows))
    assert split == task_split(_archive(path, rows[::-1]))
    assert sorted(q.code for q in split.queries) == ["11-1111.00", "22-2222.00"]
    assert sorted(d.code for d in split.gallery) == ["11-1111.00", "11-1111.00", "22-2222.00"]
    assert {t.duties for t in split.queries + split.gallery} == {
        "inspect springs",
        "oil bearings",
        "polish dials",
        "cast brass",
        "repair molds",
    }


def test_shared_before_and_after_masking_and_complete_accounting(tmp_path: Path) -> None:
    rows = [
        ("a1", "Potter", "Potter shapes clay."),
        ("b2", "Painter", "Potter shapes CLAY"),
        ("a1", "Potter", "Potter checks stock"),
        ("b2", "Painter", "Painter checks stock"),
        ("a1", "Potter", "Fire pots"),
        ("a1", "Potter", "FIRE pots."),
        ("b2", "Painter", "Mix paints"),
        ("b2", "Painter", "Prime walls"),
        ("b2", "Painter", "Painter"),
        ("", "Painter", "Remove dust"),
    ]
    split = task_split(_archive(tmp_path / "onet.zip", rows))
    assert {t.duties for t in split.gallery + split.queries} == {"mix paints", "prime walls"}
    assert split.counts == dict(
        input=10,
        missing=2,
        shared=4,
        duplicate=1,
        singleton=1,
        capped=0,
        near=0,
        unsupported=0,
        queries=1,
        gallery=1,
        occupations=2,
        eligible_occupations=1,
        capped_occupations=0,
    )


def test_near_template_cannot_support_a_query(tmp_path: Path) -> None:
    rows = [
        ("a1", "Mechanic", "Repair broken steam valves"),
        ("a1", "Mechanic", "Repair broken steam valves daily"),
    ]
    split = task_split(_archive(tmp_path / "onet.zip", rows))
    assert split.queries == split.gallery == ()
    assert split.counts["near"] == split.counts["unsupported"] == 1


def test_masking_cannot_reveal_a_code_or_hide_a_shared_task(tmp_path: Path) -> None:
    rows = [
        ("11-1111.00", "Clock Maker", "11 Clock Maker 1111.00 Inspect springs"),
        ("11-1111.00", "Clock Maker", "Polish dials"),
        ("11-1111.00", "Clock Maker", "Clock Maker"),
        ("22-2222.00", "Metal Worker", "Clock Maker"),
        ("22-2222.00", "Metal Worker", "Cut brass"),
    ]
    split = task_split(_archive(tmp_path / "onet.zip", rows))
    assert {t.duties for t in split.gallery + split.queries} == {"inspect springs", "polish dials"}
    assert split.counts["shared"] == split.counts["missing"] == split.counts["singleton"] == 1


def test_cap_ignores_labels(tmp_path: Path) -> None:
    rows = [(str(i), "Trade", f"{work} batch{i}") for i in range(1001) for work in ("test", "pack")]
    path = tmp_path / "onet.zip"
    split = task_split(_archive(path, rows))
    other = task_split(_archive(path, [(str(1000 - int(c)), t, d) for c, t, d in rows]))
    assert len(split.queries) == len(split.gallery) == 1000
    assert split.counts["capped"] == 2 and split.counts["capped_occupations"] == 1
    assert [q.duties for q in split.queries] == [q.duties for q in other.queries]


def test_requires_explicit_unambiguous_labels(tmp_path: Path) -> None:
    rows = [("a1", "Pilot", "Fly aircraft"), ("a1", "Painter", "Mix paints")]
    path = tmp_path / "onet.zip"
    with pytest.raises(ValueError):
        task_split(_archive(path, rows, code="Task ID"))
    with pytest.raises(ValueError):
        task_split(_archive(path, rows))
