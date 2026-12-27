"""Stream role examples from the three local discovery datasets."""

import csv
import re
from collections.abc import Iterator
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

_SOURCES = ("roles", "tech", "onet")


def _roles(path: Path) -> Iterator[tuple[str | None, str | None]]:
    try:
        from pyarrow.parquet import ParquetFile
    except ImportError as exc:
        raise RuntimeError("Install pyarrow to read the discovery file roles.bin.") from exc
    with ParquetFile(path) as table:
        columns = ["job_title", "description"]
        if any(table.schema_arrow.names.count(column) != 1 for column in columns):
            raise ValueError("Missing or ambiguous columns in roles.bin")
        for batch in table.iter_batches(batch_size=2048, columns=columns):
            data = batch.to_pydict()
            yield from zip(data["job_title"], data["description"], strict=True)


def _csv(path: Path, member: str, columns: tuple[str, ...]) -> Iterator[dict[str, str]]:
    with ZipFile(path) as archive:
        if archive.namelist().count(member) != 1:
            raise ValueError(f"Expected one {member} in {path.name}")
        with TextIOWrapper(archive.open(member), encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            try:
                header = next(reader, [])
                if len(header) != len(set(header)) or not set(columns).issubset(header):
                    raise ValueError(f"Missing or ambiguous columns in {member}")
                positions = {key: header.index(key) for key in columns}
                for row in reader:
                    if not row:
                        continue
                    if len(row) != len(header):
                        raise ValueError(
                            f"Wrong column count in {member} at line {reader.line_num}"
                        )
                    yield {key: _clean(row[i]) for key, i in positions.items()}
            except csv.Error as exc:
                raise ValueError(f"Malformed CSV in {member} at line {reader.line_num}") from exc


def _clean(value: object) -> str:
    if value is None:
        return ""
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError("Expected text without NUL characters")
    return " ".join(value.split())


def _description(value: str | None) -> str:
    text = _clean(value).removesuffix("| None").rstrip()
    if text.startswith('"') and text.endswith('"'):
        text = text[1:-1].strip()
    return text


def minimum_experience(value: str) -> str:
    """Read a tech YearsOfExperience cell as years, returning empty text if unclear."""
    value = _clean(value)
    match = re.fullmatch(
        r"([0-9]{1,2})(?:\s*[-\u2013]\s*([0-9]{1,2})|\+)?(?: years?)?", value, re.I
    )
    if not match or (match[2] and int(match[2]) < int(match[1])):
        return ""
    years = int(match[1])
    return "1 year" if years == 1 else f"{years} years"


def _rows(folder: Path, source: str, include_skills: bool) -> Iterator[tuple[str, str, str]]:
    if source == "roles":
        for title, description in _roles(folder / "roles.bin"):
            yield _clean(title), _description(description), ""
    elif source == "tech":
        columns = ("Title", "Responsibilities", "Skills", "YearsOfExperience")
        for row in _csv(folder / "tech.zip", "job_dataset.csv", columns):
            duties = row["Responsibilities"]
            if duties and include_skills and (skills := row["Skills"]):
                duties = f"{duties.rstrip('.')}. Skills: {skills}"
            yield row["Title"], duties, minimum_experience(row["YearsOfExperience"])
    else:
        member = "db_31_1_csv/task_statements.csv"
        for row in _csv(folder / "onet.zip", member, ("Title", "Task")):
            yield row["Title"], row["Task"], ""


def source_rows(
    folder: Path, sources: tuple[str, ...] = _SOURCES, *, include_skills: bool = True
) -> Iterator[tuple[str, str, str, str]]:
    """Yield source, title, duties and minimum in canonical source order.

    Disable include_skills for the tech responsibilities alone. Exhaust the
    iterator before publishing to catch malformed or empty sources.
    """
    if not isinstance(sources, tuple) or any(source not in _SOURCES for source in sources):
        raise ValueError("Expected a tuple of known discovery sources")
    if not isinstance(include_skills, bool):
        raise TypeError("include_skills must be a boolean")
    for source in _SOURCES:
        if source not in sources:
            continue
        found = False
        for name, duties, minimum in _rows(folder, source, include_skills):
            if name and duties:
                found = True
                yield source, name, duties, minimum
        if not found:
            raise ValueError(f"No usable records in {source}")
