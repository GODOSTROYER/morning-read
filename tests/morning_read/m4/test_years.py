"""Years of experience by rules. The examples here are the reader's own; none is held out."""

# Curly marks and dashes are what some of these texts are about.
# ruff: noqa: RUF001

import pytest
from hypothesis import given
from hypothesis import strategies as st

from evals.fields_report import load_sentences, score_sentences, sentence_lines
from morning_read.config import load_settings
from morning_read.fields.rules import RulesReader
from morning_read.text import find_quote

READER = RulesReader.load(load_settings().data)


def years(text: str) -> tuple[str, list[tuple[float | None, float | None, bool]]]:
    """Scope, and per alternative min, max and whether it has a condition."""
    read = READER.read(text)["experience_years"]
    if read.state != "stated":
        assert read.value is None
        return read.state, []
    assert read.quote_ref is not None
    quote = text[read.quote_ref.start : read.quote_ref.end]
    assert find_quote(text, quote) is not None and len(quote.split()) <= 25
    alternatives = read.value["alternatives"]
    return read.value["scope"], [(a["min"], a["max"], bool(a["condition"])) for a in alternatives]


@pytest.mark.parametrize(
    ("text", "low"),
    [
        ("7+ years of experience in risk", 7),
        ("You have at least 4 years in credit underwriting.", 4),
        ("Minimum 6 years of experience.", 6),
        ("Min. 2 yrs of relevant exp required", 2),
        ("3 or more years as a product manager", 3),
        ("Eight years or more in enterprise sales", 8),
        ("5 plus years of backend engineering experience", 5),
        ("12+ yrs exp in program delivery", 12),
        ("5+ years’ experience building data platforms", 5),
        ("A minimum of five (5) years of professional experience", 5),
        ("10 + years of industry experience", 10),
        ("Not less than 9 years of post-qualification experience", 9),
        ("Experience: 4+", 4),
        ("Experience required - 3+ yrs", 3),
        ("Upwards of 6 years building consumer products", 6),
        ("More than 2.5 years of work experience", 2.5),
        ("≥ 5 years of experience in audit", 5),
        ("You should have spent 3 years or longer in customer support.", 3),
        ("We are looking for someone with over 15 years in banking operations.", 15),
        ("18+ months of experience in recruiting", 1.5),
        ("5 years minimum in a similar role", 5),
        ("Candidates need 4 years and above of selling experience.", 4),
        ("6 years of experience in supply chain", 6),
        ("5-7+ years of experience in design", 5),
        ("People with 4+ years under their belt, please", 4),
        ("9+ years of work experience in hospital operations", 9),
        ("ten-plus years of experience in audit", 10),
        ("5+ years of data engineering experience", 5),
        ("7+ years of experience in growth marketing", 7),
        ("We are a small firm and we now want a manager who has 6+ years of experience.", 6),
        ("You will join our team of 9 and bring 4+ years of experience.", 4),
        ("Three and a half years of experience or more", 3.5),
        ("9+ years of experience; a law degree is a plus", 9),
        ("Exp.: 3+ years / Notice: 30 days", 3),
        ("Who you are\n8+ years of experience", 8),
    ],
)
def test_an_open_minimum_has_no_ceiling(text: str, low: float) -> None:
    assert years(text) == ("overall", [(low, None, False)])


@pytest.mark.parametrize(
    ("text", "low", "high"),
    [
        ("3-5 years of experience", 3, 5),
        ("Between 4 and 6 years of product experience", 4, 6),
        ("2 to 4 yrs in account management", 2, 4),
        ("Experience: 6–9 years", 6, 9),
        ("Exp - 1-3", 1, 3),
        ("You bring two to five years of selling software.", 2, 5),
        ("0 - 2 years of relevant experience", 0, 2),
        ("6 to 18 months of work experience", 0.5, 1.5),
        ("Minimum 3 years and maximum 6 years of experience", 3, 6),
        ("At least 3 but no more than 8 years of experience", 3, 8),
        ("4 years minimum, 7 years maximum, in marketing", 4, 7),
        ("Up to 3 years of experience", None, 3),
    ],
)
def test_a_range_keeps_both_ends(text: str, low: float | None, high: float) -> None:
    assert years(text) == ("overall", [(low, high, False)])


@pytest.mark.parametrize(
    ("text", "low"),
    [
        ("3+ years of Java", 3),
        ("At least 2 years of hands-on experience with Kubernetes", 2),
        ("4+ years working with PostgreSQL in production", 4),
        ("You have used Terraform for at least 2 years.", 2),
        ("Python: 5+ years", 5),
        ("R (3+ years)", 3),
        ("6+ years of Node.js", 6),
        ("4+ years programming in Rust", 4),
        ("2+ years of experience with Google Analytics", 2),
        ("Tableau (2+ years)", 2),
        ("3 years of Salesforce administration", 3),
        ("2+ years managing people", 2),
        ("Minimum 3 years writing production code in Go", 3),
    ],
)
def test_a_minimum_for_one_skill_is_marked(text: str, low: float) -> None:
    assert years(text) == ("skill", [(low, None, False)])


@pytest.mark.parametrize(
    "text",
    [
        "8+ years of software engineering experience, including 3+ years with Kubernetes",
        "8+ years of experience in software development\n5+ years of Java",
        "3+ years of Python\nAt least 8 years of experience overall",
        "8+ years as a developer with 2+ years in a leadership role",
    ],
)
def test_a_skill_minimum_never_replaces_the_job_minimum(text: str) -> None:
    assert years(text) == ("overall", [(8, None, False)])


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("8+ years, or 5+ with a Master's", [(8, None, False), (5, None, True)]),
        (
            "8+ years of experience, or 5+ years with a Master's degree",
            [(8, None, False), (5, None, True)],
        ),
        (
            "6 years with a Bachelor's or 4 years with a Master's",
            [(6, None, True), (4, None, True)],
        ),
        (
            "Bachelor's degree and 7+ years of experience, or Master's degree and 5+ years",
            [(7, None, True), (5, None, True)],
        ),
        (
            "4-6 years of experience (or 2-4 years if you hold an MBA)",
            [(4, 6, False), (2, 4, True)],
        ),
        (
            "Bachelor's degree with 6+ years of experience\nor a PhD with 2+ years",
            [(6, None, True), (2, None, True)],
        ),
        ("5+ years of experience, or a PhD", [(5, None, False), (None, None, True)]),
    ],
)
def test_alternatives(text: str, expected: list[tuple[float, float | None, bool]]) -> None:
    assert years(text) == ("overall", expected)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "We are a friendly team in Pune.",
        "Founded 12 years ago, we now serve 40 cities.",
        "For over 10 years we have helped shops sell online.",
        "Stock options vest over 4 years with a 1-year cliff.",
        "We grew five times in the last 3 years.",
        "A 4-year degree in engineering is welcome.",
        "This is a 2 year contract.",
        "Our founders have 30 years of combined experience.",
        "You will learn from leads who have 15 years of experience.",
        "You must be at least 18 years of age.",
        "We have 3 years of runway.",
        "Work 5 days a week from our office.",
        "Our team brings 20+ years of experience in payments.",
        "Experience with Python is a must.",
        "Salary reviews happen every 2 years.",
        "In the next 5 years we want to reach 100 million people.",
        "Paid sabbatical after 5 years of service.",
        "2+ years with Rust is a plus.",
        # Lengths of time that nobody asks a candidate for
        "In 9 months, you will run the whole shop.",
        "In four months you'll have shipped your first lamp.",
        "Your First Task (3-Month Charter)",
        "You will share a 2-month, day and night on-call rotation.",
        "Nobody should have to fix this again seven months later.",
        "Experience winning six-figures deals",
        "A lamp that took five years to build and cannot be bought.",
        "Lampco spent six years building the brand.",
        "Three years of university study or similar, with deep knowledge of optics.",
    ],
)
def test_silence_is_not_stated(text: str) -> None:
    assert years(text) == ("not_stated", [])


@pytest.mark.parametrize(
    "text", ["5+ years of experience with a Bachelor's or Master's degree", "Bachelor's or Master's degree with 5+ years of experience"]
)  # fmt: skip
def test_one_figure_is_one_alternative(text: str) -> None:
    assert years(text) == ("overall", [(5, None, False)])


def test_a_condition_never_copies_six_words() -> None:
    text = (
        "7+ years of experience or 4+ years if you have run a very large sales team in Asia before"
    )
    read = READER.read(text)["experience_years"]
    condition = read.value["alternatives"][1]["condition"]
    assert condition and len(condition.split()) <= 5


# --------------------------------------------------------------------------------------
# Properties
# --------------------------------------------------------------------------------------

NUMBERS = st.integers(1, 20)
OPEN = st.sampled_from(
    ["{n}+ years", "at least {n} years", "minimum {n} years", "{n} or more years",
     "{n} years or more", "a minimum of {n} years", "{n}+ yrs", "no less than {n} years"]
)  # fmt: skip
WORK = st.sampled_from(
    ["of experience", "of relevant experience in risk", "of software engineering experience",
     "in enterprise sales", "as a product manager"]
)  # fmt: skip
TOOL = st.sampled_from(["Java", "Kubernetes", "PostgreSQL", "Tableau", "Python", "Salesforce"])
JOIN = st.sampled_from(["\n", ". ", "\n\n- "])


@given(NUMBERS, OPEN, WORK, st.text(max_size=80))
def test_an_open_minimum_never_gets_a_ceiling(n: int, form: str, work: str, noise: str) -> None:
    noise = "".join(c for c in noise if not c.isdigit())
    scope, alternatives = years(f"{form.format(n=n)} {work}\n{noise}")
    assert (scope, alternatives) == ("overall", [(n, None, False)])


@given(NUMBERS, OPEN, TOOL, NUMBERS, OPEN, WORK, JOIN, st.booleans())
def test_a_skill_minimum_never_sets_the_overall_one(
    n: int, form: str, tool: str, m: int, other: str, work: str, join: str, first: bool
) -> None:
    skill = f"{form.format(n=n)} of {tool}"
    job = f"{other.format(n=m)} {work}"
    assert years(skill) == ("skill", [(n, None, False)])
    parts = [skill, job] if first else [job, skill]
    assert years(join.join(parts)) == ("overall", [(m, None, False)])


def test_every_held_out_open_sentence_has_no_ceiling() -> None:
    scores = score_sentences(load_sentences(load_settings().root), READER)
    print("\n".join(sentence_lines(scores)))
    assert scores["open_ended"]["max_null"] == 40
    # The other 160 have a target, not a gate: PASS or MISSED is printed and never fails.
    assert scores["other"]["result"] in ("PASS", "MISSED")
    assert scores["other"]["hits"] == sum(scores["other"]["by_form"].values())


@pytest.mark.parametrize(
    "work",
    [
        "years in GTM strategy, consulting or banking",
        "years of experience leading marketing, including events",
        "years of experience managing supplier relationships",
        "years of experience designing large distributed systems",
        "years of experience managing the reliability of busy services",
        "years in deep learning or applied AI research",
        "years of experience managing bank partnerships",
        "years of engineering management experience",
        "years of DBA experience with a focus on MySQL",
        "years of experience in storage systems and databases",
    ],
)
def test_years_in_a_line_of_work_are_for_the_job(work: str) -> None:
    assert years(f"6+ {work}") == ("overall", [(6, None, False)])


@pytest.mark.parametrize(
    "work",
    [
        "years of experience with marketing tools like LampMailer",
        "years with modern front-end frameworks",
        "years of experience in an object-oriented language, ideally Java",
        "years of broad programming experience in a language like Java",
        "years of experience with infrastructure-as-code tools such as Terraform",
        "years of LampSuite development experience",
        "years leading sales teams",
        "years of experience in developer level Linux work",
    ],
)
def test_years_with_a_tool_or_leading_people_are_for_a_skill(work: str) -> None:
    assert years(f"6+ {work}") == ("skill", [(6, None, False)])


@pytest.mark.parametrize(
    ("text", "low"),
    [
        ("6+ years of sales experience preferred and at least 4 years in retail", 4),
        ("Minimum 4 years of design experience, but most would typically have 12+ years.", 4),
        (
            "3+ years of design experience\n"
            "Candidates with 6+ years of experience are also encouraged to apply.",
            3,
        ),
        ("4+ years of management consulting, with at least 7+ years of prior experience", 7),
    ],
)
def test_a_wish_is_no_minimum_and_a_part_is_no_larger_than_the_whole(text: str, low: float) -> None:
    assert years(text) == ("overall", [(low, None, False)])
