"""What raters get: their page, and nothing on it that says why a pair was chosen."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from morning_read.cli import app
from morning_read.config import Settings
from morning_read.labels import packet
from morning_read.labels.grades import read_file
from morning_read.schemas import CANARIES, Person
from morning_read.text import load_colleges, person_text

from ._labels_world import REPO, page_data, panel, posting, sample, write_world

PAID = "This is not paid."


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    settings = write_world(tmp_path_factory.mktemp("labels"))
    packet.write_sample(settings, sample(*panel()), accept_synthetic=True)
    packet.export(settings, payment=PAID)
    return settings


def pages(settings: Settings) -> dict[str, Path]:
    return {rater: packet.page_path(settings, rater) for rater in packet.RATERS}


def test_the_packet_holds_every_slot_with_its_chance_and_one_primary_rater(world: Settings) -> None:
    key = packet.read_key(world)
    slots = [slot for question in key.questions for slot in question.slots]
    assert len(slots) == packet.PLANNED == 240
    assert {slot.sample for slot in slots} == {"H1", "H2"}
    assert all(0 < slot.inclusion_prob <= 1 and slot.primary in packet.RATERS for slot in slots)
    asked: dict[str, set[str]] = {}
    for rater, path in pages(world).items():
        for group in page_data(path)["groups"]:
            for item in group["items"]:
                asked.setdefault(item["id"], set()).add(rater)
    assert asked == {q.item_id: {q.slots[0].primary, *q.slots[0].others} for q in key.questions}


def test_a_page_shows_the_words_the_full_posting_and_the_policy_only(world: Settings) -> None:
    key = {question.item_id: question.slots[0] for question in packet.read_key(world).questions}
    policy = (REPO.root / packet.POLICY).read_text("utf-8")
    colleges = load_colleges(REPO.data / "colleges.yaml")
    rows = [json.loads(line) for line in (world.frozen / "people.jsonl").open(encoding="utf-8")]
    people = {row["person_id"]: Person.model_validate(row) for row in rows}
    for path in pages(world).values():
        data = page_data(path)
        assert set(data) == {"rater", "groups", "synthetic"}
        for group in data["groups"]:
            assert set(group) == {"person", "items"}
            for item in group["items"]:
                assert set(item) == {"id", "posting", "hash"}
                slot = key[item["id"]]
                number = int(slot.opening_id[-3:])
                assert item["posting"] == (
                    f"{posting(number)}\nTitle: Desk lead {number}\nLocation: Pune"
                )
                person = people[slot.person_id]
                words = person_text(person.turns, person.display_name, colleges)
                assert group["person"] == words and "Asha" not in words
        shown = re.sub(r"</?strong>", "", packet.policy_html(policy))
        shown = re.sub(r"<[^>]+>", " ", shown)
        plain = re.sub(r"[#*`]|(?m:^- )", "", policy)
        assert " ".join(shown.split()) == " ".join(
            plain.replace("'", "&#x27;").replace('"', "&quot;").split()
        )
        assert packet.policy_html(policy) in path.read_text("utf-8")


def test_nothing_on_a_page_says_why_a_pair_was_chosen(world: Settings) -> None:
    key = packet.read_key(world)
    slots = [slot for question in key.questions for slot in question.slots]
    secrets = {slot.slot_id for slot in slots} | {slot.person_id for slot in slots}
    secrets |= {slot.opening_id for slot in slots} | set(CANARIES.values())
    secrets |= {"stretch-1y", "inclusion", "is_primary", "H1", "H2", "base-0", "new-0", "lambda"}
    for path in pages(world).values():
        text = path.read_text("utf-8")
        assert sorted(word for word in secrets if word in text) == []
        numbers = {str(slot.inclusion_prob) for slot in slots if slot.inclusion_prob < 1}
        assert not any(number in text for number in numbers)


@pytest.mark.parametrize("name", sorted(CANARIES))
def test_a_record_of_the_system_in_a_text_stops_the_export(tmp_path: Path, name: str) -> None:
    settings = write_world(tmp_path, lambda n: f"Desk {n}. {CANARIES[name]}")
    packet.write_sample(settings, sample(*panel()), accept_synthetic=True)
    with pytest.raises(ValueError, match="canary"):
        packet.export(settings, payment=PAID)
    assert not packet.key_path(settings).exists()
    assert not packet.page_path(settings, "r1").exists()


@pytest.mark.parametrize("extra", ["judge_grade", "policy_id", "action", "added"])
def test_a_slot_cannot_carry_a_grade_or_a_decision(extra: str) -> None:
    row = sample(*panel()).slots[0].row()
    with pytest.raises(ValidationError):
        packet.Slot.model_validate({**row, extra: 1})


def test_the_page_opens_with_the_consent_sheet(world: Settings) -> None:
    text = pages(world)["r2"].read_text("utf-8")
    sheet = text[text.index('id="consent"') : text.index('id="guide"')]
    for needed in ("a job application", " hours</strong>", PAID, "<strong>r2</strong>"):
        assert needed in sheet
    assert "To withdraw, give your code" in sheet and "publication" in sheet
    assert "I agree to take part" in sheet
    assert text.index('id="consent"') < text.index('id="guide"') < text.index('id="work"')
    assert not re.search(r"\{\{[A-Z]+\}\}", sheet)


def test_the_page_needs_no_network_and_asks_for_nothing_personal(world: Settings) -> None:
    for path in pages(world).values():
        text = path.read_text("utf-8")
        frame = text[: text.index('id="data"')] + text[text.index("</script>") :]
        assert "default-src 'none'" in frame
        assert not re.search(r"https?:|//cdn|src=|<link|@import|url\(|fetch\(|XMLHttp", frame)
        assert re.findall(r'<input[^>]*type="(\w+)"', frame) == ["checkbox", "file"]
        assert "<textarea" not in frame
        # A posting cannot close the element it stands in: only the page's own two scripts end.
        assert text.count("</script>") == 2


def test_export_never_overwrites_a_packet_and_the_draw_stays(world: Settings) -> None:
    before = packet.page_path(world, "r1").read_bytes()
    with pytest.raises(ValueError, match="already be with raters"):
        packet.export(world, payment=PAID)
    packet.write_sample(world, sample(*panel()), accept_synthetic=True)  # the same draw is fine
    with pytest.raises(ValueError, match="another draw"):
        packet.write_sample(world, sample(*panel(seed=9)), accept_synthetic=True)
    assert packet.page_path(world, "r1").read_bytes() == before


def test_the_stored_draw_holds_ids_chances_and_codes_only(world: Settings) -> None:
    path = packet.sample_path(world)
    assert path == world.root / "evals" / "label_sample.json"
    data = json.loads(path.read_text("utf-8"))
    assert set(data) == {
        "seed", "label_source", "base_run", "new_run", "mornings_able", "people_able",
        "changed_pairs", "synthetic", "slots",
    }  # fmt: skip
    for slot in data["slots"]:
        assert set(slot) == {
            "slot_id", "sample", "morning", "person_id", "opening_id", "inclusion_prob",
            "primary", "others",
        }  # fmt: skip
    ignored = subprocess.run(
        ["git", "check-ignore", "-q", "evals/label_sample.json"], cwd=REPO.root
    )
    assert ignored.returncode == 1


def test_an_invented_draw_is_never_stored_by_the_report_path(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="never stored"):
        packet.write_sample(Settings(tmp_path), sample(*panel()))
    assert not packet.sample_path(Settings(tmp_path)).exists()


def test_a_missing_text_stops_the_export_unless_allowed(tmp_path: Path) -> None:
    settings = write_world(tmp_path)
    drawn = sample(*panel())
    packet.write_sample(settings, drawn, accept_synthetic=True)
    gone = drawn.slots[0].opening_id
    rows = [json.loads(line) for line in (settings.frozen / "openings.jsonl").open()]
    digest = next(row["content_hash"] for row in rows if row["opening_id"] == gone)
    (settings.raw / "text" / f"{digest.removeprefix('sha256:')}.txt").unlink()
    with pytest.raises(ValueError, match="mr refetch"):
        packet.export(settings, payment=PAID)
    done = packet.export(settings, payment=PAID, allow_missing=True)
    lost = sum(slot.opening_id == gone for slot in drawn.slots)
    kept = [slot for question in packet.read_key(settings).questions for slot in question.slots]
    assert done.without_text == lost > 0 and len(kept) == 240 - lost


def test_the_command_writes_only_under_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = write_world(tmp_path)
    monkeypatch.setenv("MR_ROOT", str(tmp_path))
    run = CliRunner()
    early = run.invoke(app, ["labels", "export", "--payment", PAID])
    assert early.exit_code == 2 and "first scored run" in early.output
    packet.write_sample(settings, sample(*panel()), accept_synthetic=True)
    before = {p for p in tmp_path.rglob("*") if p.is_file()}
    done = run.invoke(app, ["labels", "export", "--payment", PAID])
    assert done.exit_code == 0, done.output
    new = {p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file()}
    new -= {p.relative_to(tmp_path).as_posix() for p in before}
    assert new == {
        "work/labels/owner_only/key.json",
        *(f"work/labels/for_raters/{rater}.html" for rater in packet.RATERS),
    }
    ignored = subprocess.run(
        ["git", "check-ignore", "-q", "work/labels/for_raters/r1.html"], cwd=REPO.root
    )
    assert ignored.returncode == 0


# --------------------------------------------------------------------------------------
# In a browser
# --------------------------------------------------------------------------------------


def _playwright() -> dict[str, str] | None:
    """The environment in which node finds a browser driver, or None where there is none."""
    node, npm = shutil.which("node"), shutil.which("npm")
    if node is None or npm is None:
        return None
    root = subprocess.run([npm, "root", "-g"], capture_output=True, text=True).stdout.strip()
    env = {**os.environ, "NODE_PATH": root}
    found = subprocess.run([node, "-e", "require('playwright')"], env=env, capture_output=True)
    return env if found.returncode == 0 else None


@pytest.mark.browser
@pytest.mark.parametrize("width", [390, 1280])
def test_the_page_works_by_keyboard_and_saves_a_file(
    world: Settings, tmp_path: Path, width: int
) -> None:
    env = _playwright()
    if env is None:
        pytest.skip("no node with playwright")
    script = Path(__file__).with_name("labels_page.cjs")
    done = subprocess.run(
        ["node", str(script), str(pages(world)["r1"]), str(width), str(tmp_path)],
        env=env, capture_output=True, text=True, timeout=240,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["errors"] == [] and set(out["requests"]) <= {"file", "blob"}
    assert out["opens_with_consent"] and out["stopped_without_consent"] and out["then_the_policy"]
    assert all(out["fits"]), "the page scrolls sideways"
    assert out["too_early"][0].startswith("0 of") and "end of the posting" in out["too_early"][1]
    assert out["pressed"].startswith("2:") and out["title"].startswith("Pair 1 of")
    assert out["after_reload"].startswith("2 of") and out["loaded"].startswith("2 of")
    assert out["name"] == "labels-r1.jsonl"
    rows = [json.loads(line) for line in out["file"].splitlines()]
    assert sorted((row["cannot_tell"], row["grade"]) for row in rows) == [(False, 2), (True, None)]
    # Drawn from an invented world, so every row says so, and the import refuses the file.
    assert all(row["synthetic"] is True and row["consent"] is True for row in rows)
    key = packet.read_key(world)
    today = rows[0]["consent_date"]
    with pytest.raises(ValueError, match="invented"):
        read_file(out["file"], key, today)
    assert read_file(out["file"], key, today, accept_synthetic=True).pairs == 2


@pytest.mark.browser
def test_grades_outlast_a_reload_on_which_the_browser_store_comes_back_empty(
    world: Settings,
) -> None:
    env = _playwright()
    if env is None:
        pytest.skip("no node with playwright")
    script = Path(__file__).with_name("labels_page_reload.cjs")
    done = subprocess.run(
        ["node", str(script), str(pages(world)["r1"])],
        env=env, capture_output=True, text=True, timeout=240,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["before"].startswith("1 of")
    assert out["blank"][0] and out["blank"][1].startswith("1 of")
    assert out["graded_there"].startswith("2 of")
    assert out["store_back"][0] and out["store_back"][1].startswith("2 of")
