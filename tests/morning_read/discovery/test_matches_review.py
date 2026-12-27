"""Adversarial checks for the two views of the invented duty catalogue."""

import re

import pytest

from morning_read.discovery.matches import DUTIES, ORIGINAL, compare


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", text.lower()))


def test_pasting_excluded_sources_cannot_reinstate_them() -> None:
    blocked = compare("").blocked
    assert blocked and all(row.reason.strip() for row in blocked)
    excluded = {row.title for row in blocked}
    for row in blocked:
        result = compare(f"{row.title} {row.duty}")
        assert result.blocked == blocked
        for view in (result.whole, result.duty, result.displaced):
            assert excluded.isdisjoint(hit.title for hit in view)
    # "Cloud" is only in an excluded title and "recover" only in an excluded duty.
    assert not compare("cloud recover").duty


def test_title_only_ties_and_positive_hits_below_the_cutoff() -> None:
    result = compare("engineer")
    # Equal length, one occurrence each. Catalogue order breaks the tie.
    assert [hit.title for hit in result.duty[1:3]] == [
        "Platform Engineer",
        "Reliability Engineer",
    ]
    assert all(hit.words == ("engineer",) for hit in result.duty)
    sixth = next(hit for hit in result.displaced if hit.title == "Data Infrastructure Engineer")
    assert sixth.duty_rank == 6
    assert any(hit.duty_rank is None for hit in result.displaced)


@pytest.mark.parametrize("query", [" \t\n", "!!!—…", "zyxqwx", "upstreaming", "replaying"])
def test_empty_or_false_prefix_has_no_fallback(query: str) -> None:
    baseline = compare(ORIGINAL)
    assert baseline.whole == baseline.duty
    assert not baseline.displaced
    result = compare(query)
    assert not result.duty
    assert result.displaced == result.whole
    assert all(hit.duty_rank is None for hit in result.whole)
    assert [(hit.title, hit.duty, hit.words) for hit in result.whole] == [
        (hit.title, hit.duty, hit.words) for hit in baseline.whole
    ]


@pytest.mark.parametrize("query", DUTIES)
def test_ranks_and_evidence_survive_interleaved_searches(query: str) -> None:
    result = compare(query)
    compare("unrelated")
    assert compare(query) == result
    duty_titles = {hit.title for hit in result.duty}
    assert result.displaced == tuple(hit for hit in result.whole if hit.title not in duty_titles)
    for view, text in ((result.whole, ORIGINAL), (result.duty, query)):
        assert 0 < len(view) == len({hit.title for hit in view}) <= 5
        for rank, hit in enumerate(view, 1):
            assert (hit.whole_rank if text == ORIGINAL else hit.duty_rank) == rank
            assert hit.words and hit.words == tuple(sorted(set(hit.words)))
            assert set(hit.words) <= _tokens(text) & _tokens(f"{hit.title} {hit.duty}")
            for other, position in ((result.whole, hit.whole_rank), (result.duty, hit.duty_rank)):
                if position is not None and position <= 5:
                    assert position >= 1
                    peer = other[position - 1]
                    assert (peer.title, peer.duty) == (hit.title, hit.duty)
                    assert (peer.whole_rank, peer.duty_rank) == (hit.whole_rank, hit.duty_rank)
                else:
                    assert all(peer.title != hit.title for peer in other)


def test_ambiguous_word_evidence_and_warning_follow_the_source() -> None:
    hits = compare("STREAMING, streaming!").duty
    assert hits and all(hit.words == ("streaming",) for hit in hits)
    video = next(hit for hit in hits if hit.title == "Playback Developer")
    assert video.warning and video.warning.strip()
    preset = next(hit for hit in compare(DUTIES[0]).duty if hit.title == video.title)
    assert video.duty == preset.duty and video.warning == preset.warning


def test_custom_posting_and_exclusions_keep_evidence_separate() -> None:
    original = compare("").blocked[0]
    excluded = {
        "Platform Engineer": "Unavailable hours",
        original.title: "New reason",
        "Unknown role": "Unavailable hours",
    }
    result = compare("streaming", "video", excluded=excluded)
    assert result.blocked[0] == original
    assert all(row.title != "Unknown role" for row in result.blocked)
    platform = next(row for row in result.blocked if row.title == "Platform Engineer")
    assert platform.reason == excluded[platform.title]
    (whole,) = result.whole
    (duty,) = result.duty
    assert whole.title == duty.title == "Playback Developer"
    assert whole.words == ("video",) and duty.words == ("streaming",)
    assert duty.duty_rank == whole.whole_rank == 1
    assert not result.displaced


def test_no_fallback_when_every_positive_match_is_excluded() -> None:
    excluded = {"Platform Engineer": "Hours unavailable", "Playback Developer": "Hours unknown"}
    result = compare("streaming", "replay", excluded=excluded)
    assert result.duty == result.whole == result.displaced == ()
    assert set(excluded) <= {row.title for row in result.blocked}
