from pathlib import Path
from zipfile import ZipFile

import pytest

from morning_read.discovery import experience_probe, sources


def _archive(folder: Path, body: str) -> Path:
    path = folder / "tech.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr("job_dataset.csv", body)
    return path


def test_only_experience_field_and_thresholds(tmp_path: Path) -> None:
    path = _archive(
        tmp_path,
        "\ufeffOther,YearsOfExperience\r\n"
        '"ignored,\n9+",0\r\n'
        "ignored,1 YEAR\r\n"
        "ignored, 12+  years \r\n"
        "ignored,2 - 5 years\r\n"
        "ignored,03\u201303\r\n"
        "ignored,\r\n"
        "ignored,  \r\n"
        "ignored,5-3\r\n"
        "ignored,2.5\r\n"
        "ignored,1 or 3 years\r\n"
        "ignored,2 year years\r\n"
        "ignored,100+\r\n"
        "ignored,3 +\r\n",
    )
    assert experience_probe.probe(path) == {
        "rows": 13,
        "single": 3,
        "ranges": 2,
        "ambiguous": 6,
        "missing": 2,
        "minimum_mismatches": 0,
        "at_checks": 5,
        "at_mismatches": 0,
        "below_checks": 4,
        "below_mismatches": 0,
    }


def test_thresholds_are_independent_of_adapter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _archive(tmp_path, "YearsOfExperience\n1+\n3-6\npreferred\n")
    monkeypatch.setattr(sources, "minimum_experience", lambda _: "2 years")
    counts = experience_probe.probe(path)
    assert counts["minimum_mismatches"] == 3
    assert counts["at_checks"] == counts["below_checks"] == 2
    assert counts["at_mismatches"] == counts["below_mismatches"] == 1


@pytest.mark.parametrize(
    "body",
    [
        "other\nignored\n",
        "YearsOfExperience,YearsOfExperience\n1,2\n",
        "YearsOfExperience\n",
        "YearsOfExperience\n1\n2,ignored\n",
        'YearsOfExperience\n"ignored\n',
    ],
)
def test_invalid_csv_has_no_partial_counts_or_raw_text(tmp_path: Path, body: str) -> None:
    with pytest.raises(ValueError) as error:
        experience_probe.probe(_archive(tmp_path, body))
    assert "ignored" not in str(error.value)
