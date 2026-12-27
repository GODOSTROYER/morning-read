"""What a test needs to know of a page: its numbers, its words, its links."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

from morning_read.web.demo import NO_MODEL

VOID = {"meta", "link", "input", "br", "img", "line", "circle", "hr"}


@dataclass
class Page(HTMLParser):
    """`numbers` holds (pointer, text) for each published number, `files` the file of each. `loose` holds every other text
    in which a digit would be a number without a source: not a fact, a job, a person or a day."""

    numbers: list[tuple[str, str]] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    loose: list[str] = field(default_factory=list)
    text: list[str] = field(default_factory=list)
    loads: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    ids: set[str] = field(default_factory=set)
    _open: list[tuple[str, dict[str, str | None]]] = field(default_factory=list)

    def __post_init__(self) -> None:
        super().__init__()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        given = dict(attrs)
        if given.get("id"):
            self.ids.add(str(given["id"]))
        if tag == "a":
            self.links.append(given.get("href") or "")
        elif given.get("src") or given.get("href"):
            self.loads.append(given.get("src") or given.get("href") or "")
        if "data-figure" in given:
            self.numbers.append((str(given["data-figure"]), ""))
            self.files.append(given.get("data-file") or "report.json")
        if tag not in VOID:
            self._open.append((tag, given))

    def handle_endtag(self, tag: str) -> None:
        if tag not in VOID:
            opened, _ = self._open.pop()
            assert opened == tag, f"<{opened}> closed by </{tag}>"

    def handle_data(self, data: str) -> None:
        inside = [tag for tag, _ in self._open]
        if "style" in inside:
            return
        if data.strip():
            self.text.append(" ".join(data.split()))
        around = [given for _, given in self._open]
        if any("data-figure" in given for given in around):
            pointer, text = self.numbers[-1]
            self.numbers[-1] = (pointer, text + data)
        elif data.strip() and not any(_sourced(given) for given in around):
            self.loose.append(" ".join(data.split()))

    @property
    def words(self) -> str:
        return " ".join(self.text)


def _sourced(given: dict[str, str | None]) -> bool:
    href = given.get("href") or ""
    named = href.startswith(("/?person=", "/morning/"))
    return "data-fact" in given or named or given.get("class") == "facts"


def read(html: str) -> Page:
    page = Page()
    page.feed(html)
    page.close()
    assert not page._open, f"never closed: {[tag for tag, _ in page._open]}"
    return page


def assert_ranked(path: str, html: str) -> None:
    """Without the label build, all routes still return 200 but the morning table is absent."""
    assert NO_MODEL not in html, path
    if path == "/changes/mornings":
        assert re.search(r'<tbody>\s*<tr><th scope="row"><a href="/morning/', html)


def look_up(report: Any, pointer: str) -> Any:
    """A JSON pointer, as RFC 6901 has it."""
    for part in pointer.split("/")[1:]:
        report = report[int(part)] if isinstance(report, list) else report[part]
    return report


def says(text: str, value: float) -> bool:
    """Whether a printed number is this value, rounded no further than its last digit."""
    plain = text.strip().replace(",", "").replace("\u2212", "-").replace("+", "")
    found = re.fullmatch(r"(-?\d+)(?:\.(\d+))?(%?)", plain)
    if not found:
        return False
    scale = 100 if found[3] else 1
    # A dropped ".0" or ".00" still promises one decimal of a share and two of a count.
    digits = len(found[2]) if found[2] else (1 if found[3] else 2)
    number = float(plain.rstrip("%"))
    return abs(number - value * scale) <= 0.5 * 10**-digits + 1e-9


def strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    children = (
        value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    )
    return [text for child in children for text in strings(child)]
