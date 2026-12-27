from morning_read.web.labs import Output, hinglish


def _run(**changes: str) -> Output:
    defaults = {field.name: field.default for field in hinglish.FIELDS}
    return hinglish.run(defaults | changes)


def test_refusal_compares_proposals_without_applying_the_existing_rules() -> None:
    result = _run()
    assert result.heading == "Show only the remote job"
    assert result.rows == (
        ("Before", "Include", "Shown", "Shown"),
        ("Existing rules (preview)", "Include with unread words", "Shown", "Shown"),
        ("Whole phrase", "Exclude", "Shown", "Hidden"),
    )
    assert _run(answer="yes") == result


def test_editable_examples_distinguish_no_problem_from_not_possible() -> None:
    field = next(field for field in hinglish.FIELDS if field.name == "phrase")
    assert not field.options
    assert field.default == "Hybrid possible nahi hai"
    for phrase in ("Hybrid possible hai", "Hybrid se problem nahi hai"):
        assert phrase in field.hint
        result = _run(phrase=phrase, previous="no", answer="no")
        assert result.heading == "Show both jobs"
        assert result.rows[-1] == ("Whole phrase", "Include", "Shown", "Shown")


def test_qualified_phrase_requires_an_explicit_answer_to_change_either_setting() -> None:
    phrase = "Hybrid possible hai if nearby"
    for previous, answer in (("yes", "no"), ("no", "yes")):
        skipped = _run(phrase=phrase, previous=previous)
        assert "Should hybrid jobs be included?" in skipped.summary
        assert skipped.rows[-1] == ("If skipped", "Keep previous", *skipped.rows[0][2:])
        answered = _run(phrase=phrase, previous=previous, answer=answer)
        assert answered.rows[:-1] == skipped.rows
        assert answered.rows[-1] == (
            "Your answer",
            "Include" if answer == "yes" else "Exclude",
            "Shown",
            "Shown" if answer == "yes" else "Hidden",
        )
        assert phrase not in repr(answered)
