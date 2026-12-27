"""Small, stateless experiments presented as accessible HTML forms."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    default: str
    options: tuple[tuple[str, str], ...] = ()
    hint: str = ""
    limit: int = 200


@dataclass(frozen=True)
class Output:
    heading: str
    summary: str
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    note: str
