"""Invented checks for a Pune hybrid exception and a later move."""

import pytest

from morning_read.discovery.scope import ScopePlan


@pytest.mark.parametrize(
    ("choice", "permitted"),
    [
        ("none", ()),
        ("local", ("Pune",)),
        ("current", ("Pune", "Kochi")),
        ("future", ("Pune", "Kochi", "Jaipur")),
    ],
)
def test_preview_confirmation_and_next_day(choice: str, permitted: tuple[str, ...]) -> None:
    original = ScopePlan()
    proposal = original.propose(choice)
    assert original.scope == "none"
    assert not proposal.allows("Pune", "hybrid")
    assert not original.allows("Pune", "hybrid")
    saved = original.confirm(proposal)
    assert saved.scope == choice
    assert saved.cities == ("Pune", "Kochi")
    assert not saved.allows("Jaipur", "hybrid")
    assert not saved.allows("Jaipur", "remote")

    later = saved.add_city("Jaipur")
    assert later.cities == ("Pune", "Kochi", "Jaipur")
    assert tuple(c for c in later.cities if later.allows(c, "hybrid")) == permitted
    for city in later.cities:
        assert later.allows(city, "remote")
        assert not later.allows(city, "remote", blocked=True)
        assert not later.allows(city, "hybrid", blocked=True)
        assert not later.allows(city, "onsite")
        assert not later.allows(city, "unknown")
    assert later.undo() == original.add_city("Jaipur")


def test_explicit_preview_distinguishes_current_from_future() -> None:
    plan = ScopePlan()
    assert "Pune" in plan.propose("local").description
    current = plan.propose("current").description
    assert "Pune" in current and "Kochi" in current
    assert "future" in plan.propose("future").description
    assert "Jaipur" in plan.add_city("Jaipur").propose("current").description


def test_pending_narrowing_holds_conflicts_and_undo_restores_snapshot() -> None:
    plan = ScopePlan()
    both = plan.confirm(plan.propose("current"))
    local = both.propose("local")
    assert both.allows("Kochi", "hybrid")
    assert not local.allows("Kochi", "hybrid")
    assert local.allows("Kochi", "remote")
    assert local.allows("Pune", "hybrid")
    assert not local.allows("Pune", "hybrid", blocked=True)
    narrowed = both.confirm(local).add_city("Jaipur")
    assert not narrowed.allows("Kochi", "hybrid")
    restored = narrowed.undo()
    assert restored.allows("Kochi", "hybrid")
    assert not restored.allows("Jaipur", "hybrid")
    assert restored.undo().scope == "none"


def test_old_proposal_cannot_overwrite_a_new_city_or_new_decision() -> None:
    plan = ScopePlan()
    pending = plan.propose("current")
    moved = plan.add_city("Jaipur")
    with pytest.raises(ValueError):
        moved.confirm(pending)
    assert moved.confirm(moved.propose("current")).allows("Jaipur", "hybrid")
    local = plan.confirm(plan.propose("local"))
    with pytest.raises(ValueError):
        local.confirm(pending)
    with pytest.raises(ValueError):
        local.undo().confirm(pending)


def test_withdrawal_repetition_and_bad_input() -> None:
    plan = ScopePlan()
    assert plan.undo() == plan
    assert plan.add_city("Pune") == plan
    for city in ("", " ", " Jaipur", "Kochi "):
        with pytest.raises(ValueError):
            plan.add_city(city)
        with pytest.raises(ValueError):
            ScopePlan(cities=("Pune", city))
    for choice in ("", "yes", "all", "local,future"):
        with pytest.raises(ValueError):
            plan.propose(choice)
    broad = plan.confirm(plan.propose("future"))
    assert broad.confirm(broad.propose("none")).scope == "none"
    assert broad.confirm(broad.propose("future")).undo() == plan
