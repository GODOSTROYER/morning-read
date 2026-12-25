"""`canonical_text`, `find_quote`, span limits and `redact`."""

import hashlib
import html
import time
import unicodedata

import pytest
from hypothesis import given
from hypothesis import strategies as st

from morning_read.text import canonical_text, find_quote, redact, repeats_words, span_problem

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


@given(st.text(min_size=1, max_size=60), st.data())
def test_any_slice_of_canonical_text_is_found(raw: str, data: st.DataObject) -> None:
    text = canonical_text(raw)
    if not text:
        return
    start = data.draw(st.integers(0, len(text) - 1))
    end = data.draw(st.integers(start + 1, len(text)))
    quote = text[start:end]
    ref = find_quote(text, quote)
    if quote.strip():
        assert ref is not None
        assert "".join(text[ref.start : ref.end].split()) == "".join(quote.split())
    else:
        assert ref is None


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
