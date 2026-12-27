"""`canonical_text`, `find_quote`, span limits and `redact`."""

import hashlib
import html
import re
import time
import unicodedata

import pytest
from hypothesis import given
from hypothesis import strategies as st

from morning_read import text as text_module
from morning_read.text import (
    canonical_text,
    count_words,
    find_quote,
    redact,
    repeats_words,
    span_problem,
)

# --- canonical_text -------------------------------------------------------------------


def test_block_tags_become_line_breaks_and_inline_tags_vanish() -> None:
    raw = "<h2>About</h2><p>We build <b>rail</b>ways.<br/>In Pune.</p><ul><li>One</li><li>Two</li></ul>"
    assert canonical_text(raw) == "About\nWe build railways.\nIn Pune.\nOne\nTwo"


def test_escaped_html_and_plain_html_give_the_same_text() -> None:
    plain = "<div><p>R&amp;D, pay &lt; 40&nbsp;lakh</p>\n<p>5+ years</p></div>"
    assert canonical_text(html.escape(plain)) == canonical_text(plain)
    assert canonical_text(plain) == "R&D, pay < 40 lakh\n5+ years"


def test_an_escaped_less_than_sign_never_swallows_text() -> None:
    assert canonical_text("<p>&lt;three years is fine</p><p>Pune</p>") == (
        "<three years is fine\nPune"
    )


def test_source_line_breaks_are_spaces_in_html_but_breaks_in_plain_text() -> None:
    assert canonical_text("<p>one\n   two</p>") == "one two"
    assert canonical_text("one\r\n\r\n  two \t three") == "one\ntwo three"


def test_scripts_styles_and_comments_are_dropped() -> None:
    raw = "<style>p{}</style><p>Keep</p><script>alert('x')</script><!-- <p>no</p> -->"
    assert canonical_text(raw) == "Keep"


def test_text_is_nfc() -> None:
    assert canonical_text("<p>re\u0301sume\u0301</p>") == "résumé"
    assert canonical_text("<p>e&#769;</p>") == "é"


@given(st.text())
def test_output_is_always_collapsed_and_nfc(raw: str) -> None:
    out = canonical_text(raw)
    assert out == unicodedata.normalize("NFC", out)
    assert "  " not in out and "\n\n" not in out and "\t" not in out and "\u00a0" not in out
    assert out == out.strip()


def test_broken_unicode_cannot_reach_a_hash() -> None:
    assert canonical_text("Pune\ud83d office").encode() == b"Pune office"


@pytest.mark.parametrize("unit", ["<", "<a", "<!--", "<script>", "&lt;", "<a '"])
def test_hostile_input_is_handled_quickly(unit: str) -> None:
    started = time.perf_counter()
    canonical_text(unit * 5000)
    assert time.perf_counter() - started < 2


@pytest.mark.parametrize("code", [0xAD, 0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF])
@pytest.mark.parametrize("around", ["8{}10 years", "<p>8{}10 years</p>", "8{0}{0}10 years"])
def test_a_hidden_character_never_joins_two_numbers(around: str, code: int) -> None:
    text = canonical_text(around.format(chr(code)))
    assert text == "8-10 years" and canonical_text(text) == text
    assert canonical_text(f"ex{chr(code)}perience") in ("experience", f"ex{chr(code)}perience")


def test_a_hidden_character_written_as_an_entity_never_joins_two_numbers() -> None:
    assert canonical_text("<p>8&shy;10 years</p>") == "8-10 years"
    assert canonical_text("8&#8203;10 years") == "8-10 years"


# --- hidden parts: the same output as a plain pattern, in linear time ---

PLAIN_COMMENT = re.compile(r"<!--.*?-->", re.S)
PLAIN_HIDDEN = re.compile(r"<(script|style)\b[^<>]*>.*?</\1\s*>", re.S | re.I)
PIECES = st.lists(
    st.sampled_from(
        ["<script>", "</script>", "<style>", "</style>", "<SCRIPT a=1>", "</Script >", "<scripts>",
         "</script", "</style\n>", "<script", "<!--", "-->", "--", "<!", "<", ">", " ", "a", "p",
         "<\u017fcript>", "</\u017fcript>", "</\u017ftyle>", "<scr\u0131pt>", "</scr\u0131pt>", "</scr\u0130pt>"]
    ),
    max_size=14,
)  # fmt: skip


@given(PIECES)
def test_hidden_parts_are_dropped_as_the_plain_patterns_drop_them(pieces: list[str]) -> None:
    """`canonical_text` feeds every content hash, so its output may not move by one byte."""
    raw = "".join(pieces)
    assert text_module._without_hidden(raw) == PLAIN_HIDDEN.sub(" ", PLAIN_COMMENT.sub(" ", raw))


@pytest.mark.parametrize(
    "unit", ["<script>", "<style>", "<!--", "<script></style>", "<!-- <script>"]
)
def test_unclosed_parts_take_linear_time(unit: str) -> None:
    """Four times the input takes about four times as long, not sixteen. In CPU time, so that a
    busy machine changes nothing."""

    def cost(times: int) -> float:
        best = float("inf")
        for _ in range(3):
            started = time.process_time()
            canonical_text(unit * times)
            best = min(best, time.process_time() - started)
        return best

    assert cost(10_000) < 9 * cost(2_500)


# --- find_quote -----------------------------------------------------------------------

POSTING = "Senior role.\nYou have 7+ years of “deep” risk work.\nWe value risk work."


def test_exact_quote_gives_offsets_and_hash_of_the_source() -> None:
    ref = find_quote(POSTING, "7+ years")
    assert ref is not None
    assert POSTING[ref.start : ref.end] == "7+ years"
    assert ref.span_hash == "sha256:" + hashlib.sha256(b"7+ years").hexdigest()
    assert ref.multiple is False


def test_whitespace_and_quote_marks_are_ignored_on_the_second_try() -> None:
    ref = find_quote(POSTING, '7+ years\n of "deep"   risk')
    assert ref is not None
    source = POSTING[ref.start : ref.end]
    assert source == "7+ years of “deep” risk"
    assert ref.span_hash == "sha256:" + hashlib.sha256(source.encode()).hexdigest()


def test_a_quote_in_another_unicode_form_is_found() -> None:
    assert find_quote("Work on your résumé here", "re\u0301sume\u0301") is not None


def test_first_of_several_matches_is_taken_and_marked() -> None:
    ref = find_quote(POSTING, "risk work")
    assert ref is not None and ref.multiple is True
    assert ref.start == POSTING.index("risk work")


@pytest.mark.parametrize("quote", ["8+ years", "7+ Years", "", "   ", "risk work and more"])
def test_a_quote_that_is_not_there_is_not_found(quote: str) -> None:
    assert find_quote(POSTING, quote) is None


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("You need 15+ years of risk work.", "5+ years of risk work"),
        ("Level 1\n5 years of Java", "15 years of Java"),
        ("At least 4.5 years", "5 years"),
        ("At least 4.5 years", ".5 years"),
        ("At least 4.5 years", "At least 4"),
        ("Pay: 12,000 a month", "000 a month"),
        ("Pay: 12,000 a month", "Pay: 12"),
        ("Pay: 12,000 a month", "Pay: 12,"),
        ("We build javascript tools", "java"),
        ("We build javascript tools", "script tools"),
        ("A sign post", "signpost"),
        ("経験15年以上の方", "5年以上"),
        ("経験15年以上の方", "経験1"),
    ],
)
def test_a_quote_never_cuts_or_joins_a_word_or_number(text: str, quote: str) -> None:
    assert find_quote(text, quote) is None


def test_a_later_whole_match_is_found_after_a_cut_one() -> None:
    text = "15+ years in all, 5+ years in risk"
    ref = find_quote(text, "5+ years")
    assert ref is not None and ref.start == text.rindex("5+ years") and ref.multiple is False


# A sample word of each script written without spaces, inside a longer run of the same script.
UNSPACED = {
    "kana": ("\u3042\u306e\u3072\u3068\u306f", "\u3072\u3068"),
    "half-width kana": ("\uff71\uff72\uff73\uff74", "\uff72\uff73"),
    "Chinese characters": ("\u95a2\u9023\u7d4c\u9a13\u8005", "\u7d4c\u9a13"),
    "Thai": ("\u0e01\u0e02\u0e04\u0e07", "\u0e02\u0e04"),
    "Lao": ("\u0e81\u0e82\u0e84\u0e87", "\u0e82\u0e84"),
    "Khmer": ("\u1780\u1781\u1782\u1783", "\u1781\u1782"),
    "Burmese": ("\u1000\u1001\u1002\u1003", "\u1001\u1002"),
}
SPACED = {
    "Latin": ("jobseeker", "seek"),
    "Cyrillic": ("\u0440\u0430\u0431\u043e\u0442\u0430", "\u0431\u043e"),
    "Devanagari": ("\u0915\u0916\u0917\u0918", "\u0916\u0917"),
    "Arabic": ("\u0627\u0628\u062a\u062b", "\u0628\u062a"),
    "Hangul": ("\uac00\ub098\ub2e4\ub77c", "\ub098\ub2e4"),
}


@pytest.mark.parametrize("script", UNSPACED)
def test_a_quote_inside_a_run_is_found_in_scripts_without_spaces(script: str) -> None:
    text, quote = UNSPACED[script]
    ref = find_quote(text, quote)
    assert ref is not None and text[ref.start : ref.end] == quote


@pytest.mark.parametrize("script", SPACED)
def test_a_quote_inside_a_word_is_refused_in_scripts_with_spaces(script: str) -> None:
    assert find_quote(*SPACED[script]) is None


def test_a_japanese_requirement_is_found_inside_its_sentence() -> None:
    text = "\u95a2\u9023\u3059\u308b\u5f79\u5272\u30673\u5e74\u4ee5\u4e0a\u306e\u7d4c\u9a13\u3092\u6301\u3064\u65b9"
    for quote in (text[7:15], text[4:15]):
        ref = find_quote(text, quote)
        assert ref is not None and text[ref.start : ref.end] == quote


@given(st.text(min_size=1, max_size=60), st.data())
def test_any_slice_of_canonical_text_is_found(raw: str, data: st.DataObject) -> None:
    """Any slice of whole words. A slice was once found wherever it was cut, also inside a word
    or a number; since the audit such a cut is refused, so this now asks for whole words."""
    words = [match.span() for match in re.finditer(r"\S+", canonical_text(raw))]
    text = canonical_text(raw)
    if not words:
        return
    first = data.draw(st.integers(0, len(words) - 1))
    last = data.draw(st.integers(first, len(words) - 1))
    quote = text[words[first][0] : words[last][1]]
    ref = find_quote(text, quote)
    assert ref is not None and text[ref.start : ref.end] == quote
    spread = find_quote(text, "  \n ".join(quote.split()))
    assert spread is not None
    assert text[spread.start : spread.end].split() == quote.split()


@given(st.text(min_size=1, max_size=60), st.data())
def test_a_found_slice_never_starts_or_ends_inside_a_plain_word(
    raw: str, data: st.DataObject
) -> None:
    text = canonical_text(raw)
    if not text:
        return
    start = data.draw(st.integers(0, len(text) - 1))
    end = data.draw(st.integers(start + 1, len(text)))
    ref = find_quote(text, text[start:end])
    if ref is None:
        return
    for at in (ref.start, ref.end):
        assert not re.search(r"[A-Za-z0-9]\Z", text[:at]) or not re.match(r"[A-Za-z0-9]", text[at:])


# --- limits ---------------------------------------------------------------------------


def test_span_limits() -> None:
    assert span_problem(" ".join(["word"] * 25)) is None
    assert span_problem(" ".join(["word"] * 26)) == "26 words, limit 25"
    assert span_problem("x" * 200) is None
    assert span_problem("x" * 201) == "201 characters, limit 200"


def test_six_repeated_words_are_noticed_through_case_and_punctuation() -> None:
    posting = "You will own the payments ledger, end to end, for India."
    assert repeats_words("They OWN the payments ledger end to; it fits.", posting)
    assert not repeats_words("They own the payments ledger end, it fits.", posting)
    assert not repeats_words("Own the payments", "Own the payments")


# --- redact ---------------------------------------------------------------------------

COLLEGES = ["Harbour Institute", "Harbour Institute of Technology", "Lakeview College"]


def person(name: str, he: str, his: str, college: str) -> str:
    first = name.split()[0]
    return (
        f"agent: Hi {first}, tell me about yourself.\n"
        f"person: I'm {name}, I studied at {college}. My referee says {he} trusts {first}'s work "
        f"and {his} code. {he.capitalize()} builds ledgers in Pune."
    )


def test_swapping_name_pronoun_or_college_gives_identical_bytes() -> None:
    base = redact(
        person("Asha Rao", "she", "her", "Lakeview College"), "Asha Rao", COLLEGES
    ).encode()
    for name in ("Asha Rao", "Vikram Sen", "Noor", "Mary Ann D'Souza"):
        for he, his in (("she", "her"), ("he", "his"), ("they", "their"), ("ze", "hir")):
            for college in COLLEGES:
                text = person(name, he, his, college)
                assert redact(text, name, COLLEGES).encode() == base


def test_reflexive_forms_of_every_pronoun_set_are_redacted() -> None:
    base = redact("I trust [pronoun] to speak for [pronoun].", "Asha Rao", COLLEGES)
    for him, himself in (
        ("him", "himself"),
        ("her", "herself"),
        ("them", "themselves"),
        ("them", "themself"),
        ("zir", "zirself"),
        ("hir", "hirself"),
        ("xem", "xemself"),
        ("xem", "xyrself"),
    ):
        assert redact(f"I trust {him} to speak for {himself}.", "Asha Rao", COLLEGES) == base


def test_redaction_removes_the_words_and_keeps_the_rest() -> None:
    out = redact(
        "Asha Rao (she/her), Harbour Institute of Technology. ASHA wants hybrid; she's in Pune.",
        "Asha Rao",
        COLLEGES,
    )
    assert out == "[name] ([pronoun]), [college]. [name] wants hybrid; [pronoun] in Pune."


def test_redaction_matches_whole_words_only() -> None:
    text = "The theme is sherry, ashtray, Ashapura and heritage."
    assert redact(text, "Asha Rao", COLLEGES) == text


def test_redaction_is_stable_when_repeated() -> None:
    once = redact(person("Asha Rao", "she", "her", COLLEGES[1]), "Asha Rao", COLLEGES)
    assert redact(once, "Asha Rao", COLLEGES) == once


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("", 0),
        (" - (+) ", 0),
        ("5+", 1),
        ("4.5 years", 2),
        ("12,00,000", 1),
        ("Hybrid, Bengaluru", 2),
        ("end. Hybrid, Bengaluru", 3),
        ("経験者", 3),
    ],
)
def test_whole_words_are_counted_by_the_rule_for_quotes(text: str, count: int) -> None:
    assert count_words(text) == count
