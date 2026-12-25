"""A temporary project folder with three invented postings and answers invented for the tests."""

import json
import shutil
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

from evals import posting_items
from morning_read.capture import _store
from morning_read.config import Settings, load_settings
from morning_read.corpus import write_corpus
from morning_read.fields.build import load_postings, save_refs
from morning_read.packs import export, import_answers, write_items
from morning_read.schemas import Opening, RawPosting

REAL = load_settings()
TODAY = "2026-12-25"
POSTINGS = {
    "one": ("Backend Engineer", "Pune, India",
            "<p>We make lamps.</p><ul><li>7+ years of experience in backend development</li>"
            "<li>Python and PostgreSQL</li></ul><p>This is a full-time role, three days a week in the office.</p>"),
    "two": ("Product Manager", "Remote - India",
            "<p>Own the roadmap for our toy shop.</p><p>4-6 years of product experience.</p>"
            "<p>Salary: 30-40 LPA</p>"),
    "three": ("Account Executive", "Kochi", "<p>Sell lamps to hotels, with care.</p>"),
}  # fmt: skip
Answers = dict[str, dict[str, Any]]


def field(name: str, value: Any = None, quote: str | None = None, state: str | None = None) -> Any:
    state = state or ("not_stated" if value is None else "stated")
    return {"name": name, "value": value, "state": state, "quote": quote}


def years(low: float, high: float | None = None, scope: str = "overall") -> dict[str, Any]:
    alternative = {"min": low, "max": high, "condition": None}
    return {"alternatives": [alternative], "scope": scope}


def answers() -> Answers:
    """Title to the seven fields a careful reader would note."""
    india = {"country": "India", "city": None}
    return {
        "Backend Engineer": {
            "location": field("location", [{**india, "city": "Pune"}], "Location: Pune, India"),
            "work_mode": field("work_mode", "hybrid", "three days a week in the office"),
            "experience_years": field("experience_years", years(7), "7+ years of experience"),
            "pay": field("pay"),
            "employment_type": field("employment_type", "full_time", "This is a full-time role"),
            "role_family": field("role_family", "software", "Title: Backend Engineer"),
            "skills": field("skills", ["Python3".lower(), "postgres"]),
        },
        "Product Manager": {
            "location": field("location", [india], "Location: Remote - India"),
            "work_mode": field("work_mode", "remote", "Remote"),
            "experience_years": field("experience_years", years(4, 6), "4-6 years of product"),
            "pay": field(
                "pay",
                {"min": 3000000, "max": 4000000, "currency": "INR", "period": "year"},
                "Salary: 30-40 LPA",
            ),
            "employment_type": field("employment_type"),
            "role_family": field("role_family", "product", "Title: Product Manager"),
            "skills": field("skills", ["roadmapping"]),
        },
        "Account Executive": {
            "location": field("location", [{**india, "city": "Kochi"}], "Kochi"),
            "work_mode": field("work_mode"),
            "experience_years": field("experience_years"),
            "pay": field("pay"),
            "employment_type": field("employment_type"),
            "role_family": field("role_family", "gtm", "Sell lamps to hotels"),
            "skills": field("skills"),
        },
    }


def title_of(block: str) -> str:
    return block.rpartition("\nTitle: ")[2].partition("\n")[0]


def record(
    settings: Settings, task: str, answer: Callable[[str, int, Mapping[str, str]], list[Any]]
) -> None:
    """Export every open item of a task, answer it by a function of title and run, and import."""
    from morning_read.packs import read_items

    for pack_id in export(settings, task, read_items(settings, task), f"{task}@1"):
        pack = json.loads((settings.packs / f"{pack_id}.json").read_text())
        mapping = json.loads((settings.packs / f"{pack_id}.map.json").read_text())
        found = {
            item["item_id"]: {
                "task": task,
                "fields": answer(
                    title_of(item["blocks"]["posting_text"]),
                    mapping["items"][item["item_id"]]["replicate"],
                    item["blocks"],
                ),
            }
            for item in pack["items"]
        }
        settings.answers.mkdir(parents=True, exist_ok=True)
        (settings.answers / f"{pack_id}.json").write_text(
            json.dumps(
                {"pack_id": pack_id, "agent_run_id": mapping["agent_run_id"], "answers": found}
            )
        )
    report = import_answers(settings, task, TODAY)
    assert report.rejected == []


@pytest.fixture
def project(tmp_path: Path) -> Settings:
    """Raw texts and openings, prompts and data files. No answers yet."""
    settings = Settings(tmp_path)
    shutil.copytree(REAL.prompts, settings.prompts)
    settings.data.mkdir()
    for name in ("cities.yaml", "skills.yaml", "title_families.yaml"):
        shutil.copy(REAL.data / name, settings.data / name)
    openings = []
    for key, (title, place, html) in POSTINGS.items():
        about: dict[str, Any] = {"ats": "invented", "board": "toy", "title": title}
        about |= {"opening_id": f"invented:toy:{key}", "location_text": place}
        about |= {
            "url": "https://example.com/job",
            "published_at": TODAY,
            "published_is_last": False,
        }
        raw = RawPosting.model_validate(
            {**about, "raw_text": html, "structured": {"workplaceType": None}}
        )
        openings.append(
            Opening.model_validate(
                {**about, "company": "Toy", "captured_at": TODAY, "last_seen_live_at": TODAY,
                 "content_hash": _store(settings, raw), "synthetic": True}
            )
        )  # fmt: skip
    write_corpus(settings, openings, "invented", TODAY)
    return settings


@pytest.fixture
def recorded(project: Settings) -> Settings:
    """The same with a system read, two reference reads that differ on two fields, and a third."""
    postings = load_postings(project)
    truth = answers()
    for task, runs in (("read_posting", [0]), ("reference_read", [0, 1])):
        write_items(project, task, posting_items.read_items(project, postings, runs, task))
    save_refs(project, postings)

    def model(title: str, run: int, blocks: Mapping[str, str]) -> list[Any]:
        return list(truth[title].values())

    def reference(title: str, run: int, blocks: Mapping[str, str]) -> list[Any]:
        fields = dict(truth[title])
        if title == "Backend Engineer" and run == 1:
            fields["work_mode"] = field("work_mode")
        if title == "Account Executive" and run == 1:
            del fields["pay"]
        return list(fields.values())

    record(project, "read_posting", model)
    record(project, "reference_read", reference)
    items, hashes = posting_items.adjudicate_items(project, postings)
    write_items(project, "adjudicate", items)
    save_refs(project, postings, hashes)

    def settle(title: str, run: int, blocks: Mapping[str, str]) -> list[Any]:
        names = [entry["name"] for entry in json.loads(blocks["read_a"])]
        return [{**truth[title][name], "chosen": "a"} for name in names]

    record(project, "adjudicate", settle)
    return project
