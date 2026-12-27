"""Check explicit hybrid rules on invented clauses and quoted text."""

import pytest

from morning_read.discovery.hinglish import parse_hybrid


@pytest.mark.parametrize("negation", ["nahi", "nahin", "nhi", "नहीं"])
def test_negating_possible_and_negating_problem_have_opposite_effects(negation: str) -> None:
    refusal = parse_hybrid(f"Hybrid possible {negation} hai")
    acceptance = parse_hybrid(f"Hybrid se problem {negation} hai")
    assert refusal.decision == "exclude"
    assert acceptance.decision == "allow"
    for previous in (True, False):
        assert refusal.allows_hybrid(previous) is False
        assert acceptance.allows_hybrid(previous) is True


@pytest.mark.parametrize(
    "text",
    [
        '"Hybrid possible hai"',
        "“Hybrid possible nahi hai”",
        "They said 'Hybrid se problem nahi hai'",
        "Hybrid possible nahee hai",
        "Hybrid possible नहीं tha",
        "Hybrid possible hai\nHybrid possible nahi hai",
        "Hybrid possible nahi hai\nHybrid possible hai",
        "Hybrid possible nahi hai, lekin hybrid se problem nahi hai",
    ],
)
def test_uncertain_clauses_require_an_answer_to_change_the_filter(text: str) -> None:
    reading = parse_hybrid(text)
    assert reading.decision == "ask"
    assert reading.baseline is None
    assert reading.baseline_unread is None
    for previous in (True, False):
        assert reading.allows_hybrid(previous) is previous
        assert reading.allows_hybrid(previous, confirmation=True) is True
        assert reading.allows_hybrid(previous, confirmation=False) is False
