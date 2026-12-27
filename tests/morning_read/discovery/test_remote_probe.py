import csv
from io import StringIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from morning_read.discovery.remote_probe import probe


def _archive(path: Path, rows: list[tuple[str, str, str, str]]) -> Path:
    stream = StringIO()
    writer = csv.writer(stream)
    writer.writerow(
        [
            "job_id",
            "job_title",
            "industry",
            "location",
            "salary_usd",
            "skills_required",
            "remote_option",
            "company_size",
            "posting_date",
        ]
    )
    for job_id, title, skills, remote in rows:
        writer.writerow((job_id, title, "Glass", "Potter", "", skills, remote, "", ""))
    with ZipFile(path, "w") as archive:
        archive.writestr("future_jobs_dataset.csv", stream.getvalue())
    return path


def test_recover_five_slots_with_stable_ties_and_only_one_query(tmp_path: Path) -> None:
    flags = ["Yes", "No", "No", "No", "", "Hybrid"] + ["Yes"] * 6
    rows = [(f"job{i:02}", "Potter", "kilns", flag) for i, flag in enumerate(flags)]
    path = tmp_path / "synthetic.zip"
    counts = probe(_archive(path, rows))
    assert counts == probe(_archive(path, rows[::-1]))
    assert counts == {
        "rows": 12,
        "yes": 7,
        "no": 3,
        "unknown": 2,
        "queries": 1,
        "raw_slots": 5,
        "raw_violations": 5,
        "raw_unsafe_queries": 1,
        "before_slots": 5,
        "after_slots": 0,
        "lost_slots": 5,
        "before_violations": 0,
        "after_violations": 0,
        "more": 1,
        "same": 0,
        "fewer": 0,
        "before_empty": 0,
        "after_empty": 1,
        "recovered": 1,
    }


def test_unsafe_slots_are_only_lost_if_eligible_matches_exist(tmp_path: Path) -> None:
    rows = [
        ("a", "Potter", "", "Yes"),
        ("b", "Painter", "glaze, potter", " Yes "),
        ("c", "", "potter", "maybe"),
        ("d", "Glass", "blowing", "No"),
    ]
    counts = probe(_archive(tmp_path / "skills.zip", rows))
    assert counts["queries"] == counts["same"] == 3
    assert counts["before_empty"] == counts["after_empty"] == 2
    assert counts["raw_slots"] == 2
    assert counts["raw_violations"] == counts["raw_unsafe_queries"] == 1
    assert counts["before_slots"] == counts["after_slots"] == 1
    assert counts["lost_slots"] == counts["recovered"] == 0


def test_sparse_and_partial_truncation_with_bm25_length_normalization(tmp_path: Path) -> None:
    rows = [("0", "Welder", "", "No")]
    rows += [(str(i), "Welder", "torch", "No") for i in range(3, 7)]
    rows += [("1", "Welder", "torch flame heat", "Yes"), ("2", "Welder", "", "Yes")]
    counts = probe(_archive(tmp_path / "partial.zip", rows))
    assert counts["before_slots"] == 2
    assert counts["after_slots"] == counts["lost_slots"] == counts["more"] == 1
    assert counts["recovered"] == 0


@pytest.mark.parametrize(
    "rows",
    [
        [("x", "Potter", "", "No"), (" x ", "Painter", "", "Yes")],
        [(" ", "Potter", "", "Yes")],
        [("x", "", "clay", "Yes")],
    ],
)
def test_missing_query_or_ambiguous_identity(
    tmp_path: Path, rows: list[tuple[str, str, str, str]]
) -> None:
    with pytest.raises(ValueError):
        probe(_archive(tmp_path / "bad.zip", rows))
