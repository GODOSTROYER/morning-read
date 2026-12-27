"""`mr corpus-verify --texts`: are the texts on this disk those the corpus was built from?"""

from collections.abc import Callable
from pathlib import Path

import pytest
from typer.testing import CliRunner

from morning_read import capture, cli, corpus
from morning_read.config import Settings
from tests.morning_read.m2.test_corpus import captured

ONE, TWO = "lever:tools:job-1", "lever:tools:job-2"


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("MR_ROOT", str(tmp_path))
    return captured(tmp_path)[0]


def files(settings: Settings, opening_id: str) -> tuple[Path, Path]:
    rows = {row.opening_id: row.content_hash for row in corpus.read_openings(settings)}
    return capture.raw_paths(settings, rows[opening_id])


def run(*options: str) -> tuple[int, str]:
    result = CliRunner().invoke(cli.app, ["corpus-verify", *options])
    return result.exit_code, result.output


def test_captured_texts_all_match(settings: Settings) -> None:
    found = corpus.check_texts(settings)
    assert (len(found.matching), found.missing, found.altered) == (12, (), ())


ALTER: list[Callable[[Path, Path], object]] = [
    lambda text, about: text.write_text(text.read_text() + " "),
    lambda text, about: text.write_bytes(text.read_bytes().replace(b"\n", b"\r\n") + b"\r\n"),
    lambda text, about: text.write_bytes(b"\xff"),
    lambda text, about: text.write_text(""),
    lambda text, about: about.write_text(about.read_text().replace("Engineer", "Cook")),
    lambda text, about: about.write_text("{"),
    lambda text, about: about.write_text("[]"),
]


@pytest.mark.parametrize("alter", ALTER)
def test_an_altered_text_or_field_is_found(
    settings: Settings, alter: Callable[[Path, Path], object]
) -> None:
    alter(*files(settings, ONE))
    found = corpus.check_texts(settings)
    assert (len(found.matching), found.missing, found.altered) == (11, (), (ONE,))


@pytest.mark.parametrize("part", [0, 1])
def test_a_posting_without_either_file_is_missing(settings: Settings, part: int) -> None:
    files(settings, TWO)[part].unlink()
    found = corpus.check_texts(settings)
    assert (len(found.matching), found.missing, found.altered) == (11, (TWO,), ())


def test_a_text_stored_under_another_hash_is_altered(settings: Settings) -> None:
    for own, other in zip(files(settings, ONE), files(settings, TWO), strict=True):
        own.write_bytes(other.read_bytes())
    assert corpus.check_texts(settings).altered == (ONE,)


def test_the_command_fails_on_altered_and_only_on_request_on_missing(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Twelve openings are too few for the floors, which are tested elsewhere.
    monkeypatch.setattr(corpus, "verify", lambda settings: corpus.Verified())
    assert run("--texts")[0] == run("--texts", "--require-all")[0] == 0
    for path in files(settings, TWO):
        path.unlink()
    code, output = run("--texts")
    assert code == 0
    assert "raw texts: 11 match, 1 missing, 0 altered" in output
    assert f"missing: {TWO}" in output and "corpus-verify: passed" in output
    code, output = run("--texts", "--require-all")
    assert code == 1 and "corpus-verify: FAILED" in output
    assert run("--require-all")[0] == 1  # it asks about texts, so it checks them

    files(settings, ONE)[0].write_text("Other words.")
    code, output = run("--texts")
    assert code == 1
    assert "raw texts: 10 match, 1 missing, 1 altered" in output
    assert f"altered: {ONE}" in output and "corpus-verify: FAILED" in output
    assert "Other words" not in output

    assert run() == (0, "corpus-verify: passed\n")  # as before, without the option
