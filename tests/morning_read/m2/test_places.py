"""Names that contain a city or a country and mean something else."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from morning_read import capture, corpus
from morning_read.config import Settings
from morning_read.fields.rules import RulesReader
from morning_read.text import Cities

ROOT = Path(__file__).resolve().parents[3]
SETTINGS = Settings(ROOT)
DATA = yaml.safe_load((SETTINGS.data / "cities.yaml").read_text("utf-8"))
CITIES = Cities(DATA)
WITHOUT = Cities({name: value for name, value in DATA.items() if name != "not_places"})


@pytest.mark.parametrize("text", DATA["not_places"])
def test_a_name_that_only_contains_a_place_is_no_place(text: str) -> None:
    assert WITHOUT.find(f"Based in {text}.") != []
    assert CITIES.find(f"Based in {text}.") == []


@pytest.mark.parametrize(
    ("text", "city"),
    [("Dublin, Ireland", "Dublin"), ("Hyderabad, India", "Hyderabad"), ("Delhi NCR", "Delhi NCR")],
)
def test_the_places_themselves_are_still_found(text: str, city: str) -> None:
    assert CITIES.find(text)[0].place.city == city


def test_the_list_changes_nothing_that_is_frozen() -> None:
    texts = [row.location_text for row in corpus.read_openings(SETTINGS)]
    people = SETTINGS.frozen / "people.jsonl"
    for line in people.read_text("utf-8").splitlines():
        texts += [turn["text"] for turn in json.loads(line)["turns"]]
    assert [CITIES.find(text) for text in texts] == [WITHOUT.find(text) for text in texts]


def test_the_list_changes_no_rules_reading_of_the_corpus() -> None:
    rows = corpus.read_openings(SETTINGS)
    texts = {row.opening_id: capture.raw_text(row.content_hash, SETTINGS) for row in rows}
    if None in texts.values():
        pytest.skip("needs the raw text, which is never committed")
    reader = RulesReader.load(SETTINGS.data)
    before = replace(reader, cities=WITHOUT)
    for row in rows:
        text = texts[row.opening_id] or ""
        about = (text, row.title, row.location_text)
        assert reader.read(*about) == before.read(*about), row.opening_id
