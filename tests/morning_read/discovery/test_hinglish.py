"""Invented examples of edits to a hybrid filter."""

import pytest

from morning_read.discovery.hinglish import parse_hybrid


def test_one_word_changes_the_shortlist_even_when_the_baseline_adds_hybrid() -> None:
    allowed = parse_hybrid("Hybrid possible hai")
    refused = parse_hybrid("Hybrid possible nahi hai")
    restored = parse_hybrid("Hybrid se problem nahi hai")
    assert refused.baseline == allowed.baseline == "add"
    assert refused.baseline_unread is True
    assert restored.baseline == "none"
    assert (allowed.decision, refused.decision, restored.decision) == ("allow", "exclude", "allow")
    assert allowed.explanation != restored.explanation
    previous = False
    for reading, expected in [
        (allowed, ["remote", "hybrid"]),
        (refused, ["remote"]),
        (restored, ["remote", "hybrid"]),
    ]:
        previous = reading.allows_hybrid(previous)
        assert [mode for mode in ("remote", "hybrid") if mode == "remote" or previous] == expected


@pytest.mark.parametrize(
    ("allowed", "refused"),
    [
        ("HYBRID   possible hai!", "Hybrid possible NAHIN hai."),
        ("Hybrid theek hai", "Hybrid theek nhi hai"),
        ("Hybrid possible है", "Hybrid possible नहीं है।"),
        ("Hybrid chalega", "Hybrid nahi chalega"),
        ("Mere liye hybrid possible hai", "Mere liye hybrid possible nahi hai"),
        ("Hybrid se koi problem nahi hai", "Hybrid se problem hai"),
        ("Hybrid se issue nahi hai", "Hybrid se issue hai"),
        ("Hybrid is possible", "Hybrid is not possible"),
    ],
)
def test_complete_phrases_have_opposite_meanings(allowed: str, refused: str) -> None:
    assert parse_hybrid(allowed).allows_hybrid(False)
    assert not parse_hybrid(refused).allows_hybrid(True)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "hybrid",
        "Hybrid possible hai?",
        "Hybrid possible hai na",
        "Hybrid possible nahi nahi hai",
        "Hybrid impossible nahi hai",
        "Hybrid se problem nahi hai, par hybrid nahi chalega",
        "Hybrid possible hai if nearby",
        "Hybrid possible hai. Remote only.",
        "Maybe hybrid possible hai",
        "Hybrid possible hai in Pune",
        "Hybrid possible hai" + " " * 110,
        "Hybrid possible hai because of private-note",
        "Remote possible hai",
    ],
)
def test_unresolved_words_never_propose_an_edit_or_echo_input(text: str) -> None:
    reading = parse_hybrid(text)
    assert reading.decision == "ask"
    assert reading.baseline is reading.baseline_unread is None
    assert "private-note" not in repr(reading)
    for previous in (True, False):
        assert reading.allows_hybrid(previous) is previous
        for answer in (True, False):
            assert reading.allows_hybrid(previous, answer) is answer


def test_only_an_explicit_answer_can_change_an_unclear_preference() -> None:
    reading = parse_hybrid("Hybrid maybe")
    with pytest.raises(TypeError):
        reading.allows_hybrid(False, "no")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        reading.allows_hybrid(1)  # type: ignore[arg-type]
