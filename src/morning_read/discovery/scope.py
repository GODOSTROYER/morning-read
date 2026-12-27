"""A reversible hybrid exception for an invented remote-only search in Pune and Kochi."""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class _Rule:
    scope: str
    cities: tuple[str, ...] = ()

    def permits_hybrid(self, city: str) -> bool:
        return self.scope == "future" or city in self.cities


@dataclass(frozen=True)
class ScopePlan:
    """Keep the selected cities independent of the history of confirmed hybrid rules."""

    cities: tuple[str, ...] = ("Pune", "Kochi")
    _history: tuple[_Rule, ...] = (_Rule("none"),)

    def __post_init__(self) -> None:
        if not isinstance(self.cities, tuple) or not self.cities:
            raise ValueError("Provide a nonempty tuple of cities.")
        for city in self.cities:
            if not isinstance(city, str) or not city or city != city.strip():
                raise ValueError("Choose a city name without surrounding spaces.")

    @property
    def scope(self) -> str:
        return self._history[-1].scope

    def add_city(self, city: str) -> ScopePlan:
        return self if city in self.cities else replace(self, cities=(*self.cities, city))

    def allows(self, city: str, mode: str, *, blocked: bool = False) -> bool:
        """An independent refusal or an unselected city always takes precedence."""
        if blocked or city not in self.cities:
            return False
        return mode == "remote" or (mode == "hybrid" and self._history[-1].permits_hybrid(city))

    def propose(self, choice: str) -> Proposal:
        match choice:
            case "none" | "future":
                rule = _Rule(choice)
            case "local":
                rule = _Rule(choice, ("Pune",))
            case "current":
                rule = _Rule(choice, self.cities)
            case _:
                raise ValueError("Choose none, local, current or future.")
        return Proposal(self, rule)

    def confirm(self, proposal: Proposal) -> ScopePlan:
        """Require fresh consent if any edit intervened, even a change followed by undo."""
        if proposal._base is not self:
            raise ValueError("The search changed. Review the scope again.")
        if proposal._rule == self._history[-1]:
            return self
        return replace(self, _history=(*self._history, proposal._rule))

    def undo(self) -> ScopePlan:
        if len(self._history) == 1:
            return self
        return replace(self, _history=self._history[:-1])


@dataclass(frozen=True)
class Proposal:
    """Preview an edit without granting permission."""

    _base: ScopePlan
    _rule: _Rule

    @property
    def description(self) -> str:
        if self._rule.scope == "none":
            return "Keep remote work only in every selected city."
        if self._rule.scope == "future":
            return "Allow hybrid work in all current and future selected cities."
        return f"Allow hybrid work only in {', '.join(self._rule.cities)}."

    def allows(self, city: str, mode: str, *, blocked: bool = False) -> bool:
        """While waiting for confirmation, hold jobs that fail under either reading."""
        return self._base.allows(city, mode, blocked=blocked) and (
            mode == "remote" or self._rule.permits_hybrid(city)
        )
