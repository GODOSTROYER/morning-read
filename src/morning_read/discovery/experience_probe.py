"""Mechanical checks of the tech years field. No judgments about job fit."""

import csv
from collections.abc import Iterator
from io import TextIOWrapper
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from . import sources
from .experience import check_experience


def _cells(path: Path) -> Iterator[str]:
    member = "job_dataset.csv"
    field = "YearsOfExperience"
    try:
        with ZipFile(path) as archive:
            if archive.namelist().count(member) != 1:
                raise ValueError("Expected one tech CSV.")
            with TextIOWrapper(archive.open(member), encoding="utf-8-sig", newline="") as text:
                rows = csv.reader(text, strict=True)
                header = next(rows, [])
                if header.count(field) != 1:
                    raise ValueError("Expected one years column.")
                index = header.index(field)
                for row in rows:
                    if not row:
                        continue
                    if len(row) != len(header):
                        raise ValueError("Invalid tech CSV row width.")
                    yield row[index]
    except (BadZipFile, UnicodeError, csv.Error):
        raise ValueError("Invalid tech archive or CSV.") from None


def _reference(cell: str) -> tuple[str, int | None]:
    """Read one or two ASCII digits, optionally followed by + or a nondecreasing
    hyphen/en dash range. Units are optional space-separated year or years.
    Ignore case and collapse whitespace. Only blank cells count as missing.
    """
    text = " ".join(cell.lower().split())
    if not text:
        return "missing", None
    text = text.replace("\u2013", "-")
    if text.endswith((" year", " years")):
        text = text.rsplit(" ", 1)[0]
    parts = [part.strip() for part in text.split("-")] if "-" in text else [text.removesuffix("+")]
    if len(parts) <= 2 and all(p.isascii() and p.isdigit() and len(p) <= 2 for p in parts):
        lower = int(parts[0])
        if len(parts) == 1:
            return "single", lower
        if lower <= int(parts[1]):
            return "ranges", lower
    return "ambiguous", None


def probe(path: Path) -> dict[str, int]:
    """Count field and boundary disagreements across all tech.zip CSV records.

    Compare each normalized minimum, including abstentions. Test the adapter
    output at the independently read lower bound and one month below if positive.
    No upper bound or other posting fields enter these checks.
    """
    counts = dict.fromkeys(
        (
            "rows",
            "single",
            "ranges",
            "ambiguous",
            "missing",
            "minimum_mismatches",
            "at_checks",
            "at_mismatches",
            "below_checks",
            "below_mismatches",
        ),
        0,
    )
    for cell in _cells(path):
        category, lower = _reference(cell)
        counts["rows"] += 1
        counts[category] += 1
        parsed = sources.minimum_experience(cell)
        if lower is None:
            counts["minimum_mismatches"] += bool(parsed)
            continue
        expected = "1 year" if lower == 1 else f"{lower} years"
        counts["minimum_mismatches"] += parsed != expected
        counts["at_checks"] += 1
        at = check_experience(parsed, lower, None, None, None)
        counts["at_mismatches"] += at.status != "pass"
        if lower > 0:
            counts["below_checks"] += 1
            below = check_experience(parsed, lower - 1 / 12, None, None, None)
            counts["below_mismatches"] += below.status != "fail"
    if not counts["rows"]:
        raise ValueError("No tech CSV records.")
    return counts
