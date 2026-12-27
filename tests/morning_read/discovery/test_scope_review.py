"""Check that editing one hybrid exception cannot silently widen another."""

import pytest

from morning_read.discovery.scope import ScopePlan


def _saved(plan: ScopePlan, choice: str) -> ScopePlan:
    return plan.confirm(plan.propose(choice))


def _check_cities(plan: ScopePlan, hybrid: tuple[str, ...]) -> None:
    assert tuple(c for c in plan.cities if plan.allows(c, "hybrid")) == hybrid
    for city in plan.cities:
        assert plan.allows(city, "remote")
        assert not plan.allows(city, "hybrid", blocked=True)
        assert not plan.allows(city, "remote", blocked=True)


def test_equivalent_permissions_today_diverge_when_a_city_is_added() -> None:
    snapshot = _saved(ScopePlan(), "current")
    broad = _saved(snapshot, "future")
    for plan in (snapshot, broad):
        _check_cities(plan, ("Pune", "Kochi"))
        assert not plan.allows("Jaipur", "hybrid")
    moved = broad.add_city("Jaipur")
    _check_cities(moved, ("Pune", "Kochi", "Jaipur"))
    _check_cities(snapshot.add_city("Jaipur"), ("Pune", "Kochi"))
    _check_cities(moved.undo(), ("Pune", "Kochi"))


def test_undo_restores_the_exact_snapshot_even_after_a_second_current_choice() -> None:
    first = _saved(ScopePlan(), "current").add_city("Jaipur")
    refreshed = _saved(first, "current").add_city("Surat")
    _check_cities(refreshed, ("Pune", "Kochi", "Jaipur"))
    restored = refreshed.undo().add_city("Jaipur")
    assert restored.cities == ("Pune", "Kochi", "Jaipur", "Surat")
    _check_cities(restored, ("Pune", "Kochi"))
    _check_cities(restored.undo(), ())


def test_revoke_then_undo_keeps_new_cities_and_the_original_limits() -> None:
    broad = _saved(ScopePlan(), "future")
    local = _saved(broad, "local").add_city("pune")
    _check_cities(local, ("Pune",))
    revoked = _saved(local, "none").add_city("Jaipur")
    _check_cities(revoked, ())
    _check_cities(revoked.undo(), ("Pune",))
    restored = revoked.undo().undo()
    assert restored.cities == ("Pune", "Kochi", "pune", "Jaipur")
    _check_cities(restored, restored.cities)
    assert not restored.allows("PUNE", "hybrid")
    assert not restored.allows("PUNE", "remote")


def test_pending_expansion_keeps_only_the_already_permitted_cities() -> None:
    plan = _saved(ScopePlan(), "current").add_city("Jaipur")
    pending = plan.propose("future")
    assert pending.allows("Pune", "hybrid")
    assert pending.allows("Kochi", "hybrid")
    assert not pending.allows("Jaipur", "hybrid")
    assert pending.allows("Jaipur", "remote")
    _check_cities(plan.confirm(pending).add_city("Surat"), ("Pune", "Kochi", "Jaipur", "Surat"))
    _check_cities(plan.add_city("Surat"), ("Pune", "Kochi"))


def test_equal_plans_cannot_share_consent() -> None:
    base = ScopePlan()
    first = _saved(base, "local")
    pending = first.propose("future")
    for other in (
        _saved(base, "local"),
        _saved(ScopePlan(), "local"),
        _saved(first, "none").undo(),
    ):
        with pytest.raises(ValueError):
            other.confirm(pending)
        _check_cities(other, ("Pune",))
    _check_cities(first.confirm(pending), ("Pune", "Kochi"))
