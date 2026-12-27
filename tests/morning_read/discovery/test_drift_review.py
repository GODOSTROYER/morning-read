"""Independent controls for the feed replay, using invented openings."""

from dataclasses import replace

from morning_read.discovery.drift import HYBRID_TEXT, REMOTE_TEXT, Opening, replay


def test_same_tag_changes_with_and_without_confirming_prose() -> None:
    home = Opening("home", "remote", REMOTE_TEXT)
    office = Opening("office", "hybrid", HYBRID_TEXT)
    spare = Opening("spare", "remote", REMOTE_TEXT)
    before = [home, office, spare]
    swap = [replace(office, tag="remote"), replace(home, tag="hybrid"), spare]
    confirmed = [replace(swap[0], text=REMOTE_TEXT), replace(swap[1], text=HYBRID_TEXT), spare]

    disputed = replay(before, swap, limit=1)
    updated = replay(before, confirmed, limit=1)
    assert disputed.before_counts == disputed.after_counts == updated.after_counts
    assert disputed.proposed == updated.proposed == ("office",)
    assert disputed.reversals == disputed.review == ("office", "home")
    assert disputed.exposed == ("office",)
    assert disputed.kept == ()
    assert disputed.final == disputed.replacements == ("spare",)
    assert updated.review == updated.reversals == updated.exposed == updated.replacements == ()
    assert updated.final == updated.kept == ("office",)
    assert disputed.empty == updated.empty == 0
    assert disputed.lost == updated.lost == ("home",)


def test_text_alone_can_block_a_previously_confirmed_choice() -> None:
    role = Opening("role", "remote", REMOTE_TEXT)
    result = replay([role], [replace(role, text=HYBRID_TEXT)], limit=1)
    assert result.before_counts == result.after_counts
    assert result.previous == result.proposed == result.exposed == ("role",)
    assert result.conflicts == result.review == result.lost == ("role",)
    assert result.reversals == result.final == ()
    assert result.empty == 1


def test_refill_can_restore_an_original_without_erasing_its_initial_loss() -> None:
    first = Opening("first", "remote", REMOTE_TEXT)
    second = Opening("second", "remote", REMOTE_TEXT)
    new = Opening("new", "remote", HYBRID_TEXT)
    missing = Opening("missing", None, REMOTE_TEXT)
    unclear = Opening("unclear", "remote", REMOTE_TEXT + " Terms may change.")
    before = [first, second]
    after = [new, first, missing, unclear, second]

    strict = replay(before, after, limit=2)
    assert strict.proposed == ("new", "first")
    assert strict.exposed == ("new",)
    assert strict.kept == ("first",)
    assert strict.lost == strict.replacements == ("second",)
    assert strict.previous == strict.final == ("first", "second")
    assert strict.reversals == ()

    flexible = replay(before, after, limit=2, remote_only=False)
    assert flexible.review == strict.review == ("new", "missing", "unclear")
    assert flexible.kept == flexible.final == ("new", "first")
    assert flexible.exposed == flexible.replacements == ()
