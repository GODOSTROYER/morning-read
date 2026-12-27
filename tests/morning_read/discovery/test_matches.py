"""Acceptance checks for the invented duty search."""

import pytest

from morning_read.discovery.matches import DUTIES, ORIGINAL, compare


def test_recover_work_under_a_different_title() -> None:
    result = compare(DUTIES[0])
    assert all(duty in ORIGINAL for duty in DUTIES)
    first = result.duty[0]
    assert first.title == "Platform Engineer"
    assert (
        first.duty == "Replay failed events and monitor streaming pipelines for a payment service."
    )
    assert set(first.words) == {"streaming", "pipelines", "replay", "failed", "events"}
    assert (first.whole_rank, first.duty_rank) == (3, 1)
    assert result.whole[2].title == first.title
    assert result.whole[2].duty_rank == 1
    assert "engineer" in result.whole[2].words
    assert result.limitation


def test_office_and_unconfirmed_remote_jobs_never_enter_either_ranking() -> None:
    result = compare(DUTIES[0])
    original = result.blocked[0]
    assert original.title == "Data Engineer"
    assert "onsite" in original.reason.lower()
    assert DUTIES[0] in original.duty
    excluded = {job.title for job in result.blocked}
    assert excluded == {
        "Data Engineer",
        "Streaming Engineer",
        "Cloud Data Engineer",
        "Event Operations Lead",
    }
    assert all(job.reason for job in result.blocked)
    for job in result.blocked:
        both = compare(job.title + " " + job.duty)
        assert excluded.isdisjoint(hit.title for hit in both.whole + both.duty)


def test_ambiguous_words_can_lift_a_video_role_and_displace_another_role() -> None:
    result = compare(DUTIES[0])
    video = next(hit for hit in result.duty if hit.title == "Playback Developer")
    assert set(video.words) == {"streaming", "replay", "events"}
    assert video.warning and "video" in video.warning.lower()
    assert len(result.duty) == len(result.whole) == 5
    assert result.displaced
    shown = {hit.title for hit in result.duty}
    assert result.displaced == tuple(hit for hit in result.whole if hit.title not in shown)
    assert all(hit.duty_rank is None or hit.duty_rank > 5 for hit in result.displaced)


@pytest.mark.parametrize("query", ["", "   ", "…!?", "of the and", "quasar", "onsite"])
def test_no_duty_hits_does_not_fill_from_the_whole_posting(query: str) -> None:
    result = compare(query)
    assert result.duty == ()
    assert result.whole and result.displaced == result.whole
    assert all(hit.duty_rank is None for hit in result.whole)


def test_query_choices_and_free_text_use_the_same_search() -> None:
    assert compare(DUTIES[1]).duty[0].title == "Revenue Analyst"
    assert compare(DUTIES[2]).duty[0].title == "Database Specialist"
    result = compare("streaming pipelines")
    assert result.duty[0].title == "Platform Engineer"
    assert result == compare("Pipelines, STREAMING! and streaming")
    baseline = compare(ORIGINAL)
    assert baseline.whole == baseline.duty
    assert not baseline.displaced


def test_custom_posting_changes_only_the_whole_query() -> None:
    result = compare("streaming pipelines", "video")
    assert [hit.title for hit in result.whole] == ["Playback Developer"]
    assert result.duty[0].title == "Platform Engineer"
    assert result.duty[0].whole_rank is None
    assert compare("streaming pipelines", "").whole == ()


def test_explicit_exclusions_apply_before_both_searches() -> None:
    title = "Platform Engineer"
    reason = "Insufficient overlap in winter."
    result = compare("streaming pipelines", "payment", excluded={title: reason})
    assert all(hit.title != title for hit in result.whole + result.duty)
    assert next(role.reason for role in result.blocked if role.title == title) == reason
    assert result.duty[0].duty_rank == result.whole[0].whole_rank == 1
    assert compare("streaming pipelines").duty[0].title == title
