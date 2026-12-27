"""Check one-question decisions against intersections of fully specified mornings."""

from itertools import combinations, product

import pytest

from morning_read.discovery.question import Role, choose_question


def test_all_inventories_against_complete_mornings() -> None:
    # Field teams only work early. No shift implies a particular contract.
    mornings = [
        {"team": team, "shift": shift, "contract": contract}
        for team, shift, contract in product(
            ("desk", "field"), ("early", "late"), ("fixed", "open")
        )
        if (team, shift) != ("field", "late")
    ]
    pool = (
        Role("Dispatch", True, {"team": "desk"}),
        Role("Survey", True, {"team": "field", "shift": "early"}),
        Role("Support", True, {"shift": "late"}),
        Role("Delivery", True, {"shift": "early"}),
        Role("Design", True, {"contract": "fixed"}),
        Role("Layout", True, {"contract": "fixed"}),
        Role("Research", True, {"contract": "fixed"}),
        Role("Review", True, {"contract": "open", "shift": "early"}),
    )
    blocked = Role("Office", False, {})
    impossible = Role("Night patrol", True, {"team": "field", "shift": "late"})
    for size in range(len(pool) + 1):
        for roles in combinations(pool, size):
            plan = choose_question(iter((*roles, blocked, impossible)), iter(mornings))
            eligible = []
            for morning in mornings:
                titles = {
                    role.title
                    for role in roles
                    if all(morning[k] == value for k, value in role.requires.items())
                }
                eligible.append((morning, titles))
            assert [q.prompt for q in plan.options] == list(mornings[0])
            scores = {}
            for question in plan.options:
                key = question.prompt
                expected = {
                    answer: set.intersection(
                        *(titles for m, titles in eligible if m[key] == answer)
                    )
                    for answer in {m[key] for m in mornings}
                }
                assert question.outcomes.keys() == expected.keys()
                for answer, titles in expected.items():
                    assert sorted(question.outcomes[answer]) == sorted(titles)
                counts = list(map(len, expected.values()))
                scores[key] = min(counts), max(counts)
                assert (question.minimum, question.maximum) == scores[key]

            winner = max(scores, key=scores.__getitem__)
            if scores[winner][1] == 0:
                assert plan.chosen is None
                with pytest.raises(ValueError):
                    plan.resolve("desk")
            else:
                assert plan.chosen is not None and plan.chosen.prompt == winner
                for answer, result in plan.chosen.outcomes.items():
                    assert plan.resolve(answer) == result
                    assert plan.resolve(None) == ()
            assert plan.resolve(None) == plan.baseline == ()


def test_last_answer_can_remove_the_guarantee() -> None:
    scenarios = [
        {"shift": shift, "term": term}
        for shift, term in product(("am", "pm", "night"), ("short", "long"))
    ]
    roles = [
        Role("Morning", True, {"shift": "am"}),
        Role("Afternoon", True, {"shift": "pm"}),
        Role("Evening", True, {"shift": "pm"}),
        Role("Overnight", False, {"shift": "night"}),
        Role("Temp", True, {"term": "short"}),
        Role("Staff", True, {"term": "long"}),
    ]
    plan = choose_question(roles, scenarios)
    assert plan.chosen is not None and plan.chosen.prompt == "term"
    with pytest.raises(ValueError):
        plan.resolve("night")
    assert plan.resolve(None) == ()
    assert plan.resolve("short") == ("Temp",)


@pytest.mark.parametrize(
    "roles, baseline",
    [
        ([], ()),
        (
            [Role("Design", True, {"term": "open"}), Role("Survey", True, {"team": "field"})],
            ("Design",),
        ),
    ],
)
def test_fixed_answer_preserves_baseline_on_skip(
    roles: list[Role], baseline: tuple[str, ...]
) -> None:
    scenarios = [{"term": "open", "team": team} for team in ("desk", "field")]
    plan = choose_question(roles, scenarios)
    assert plan.chosen is None
    assert plan.resolve(None) == plan.baseline == baseline
    with pytest.raises(ValueError):
        plan.resolve("field")
    assert plan.resolve(None) == baseline
