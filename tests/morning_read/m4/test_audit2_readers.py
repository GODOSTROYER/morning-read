"""Sentences from the second owner audit (findings 111, 112, 133, 134, 135), and more like them.

All are invented. They were written before the readers were corrected.
"""

# Dashes and curly marks are what some of these texts are about.

import json
from typing import Any

import pytest

from morning_read.config import load_settings
from morning_read.fields.rules import RulesReader

READER = RulesReader.load(load_settings().data)


def read(name: Any, text: str) -> Any:
    found = READER.read(text)[name]
    return found.value if found.state == "stated" else found.state


def years(text: str) -> Any:
    value = read("experience_years", text)
    if isinstance(value, str):
        return value
    return value["scope"], value["alternatives"][0]["min"]


# --- 111: a wish is no minimum --------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("4+ years of experience\nPreferred qualifications\n10+ years of experience", 4),
        ("4+ years of experience in sales\nNice to have\n10+ years of experience in sales", 4),
        ("4+ years of experience\nGood to have:\nA law degree\n9+ years of experience in audit", 4),
        ("4+ years of experience\nPreferred Skills & Experience:\n8 years in banking", 4),
        ("4+ years of experience\nBonus points\n10+ years of experience in risk", 4),
        ("4+ years of experience. Preferred: 10+ years.", 4),
        ("4+ years of experience.\nIdeally 8+ years of experience.", 4),
        ("4+ years of experience, ideally 8+ years.", 4),
        ("4+ years of experience, preferably 8+ years in fintech", 4),
        ("Preferably 8+ years of experience; at least 4 years of experience are a must", 4),
        ("Ideally, you bring 8+ years of experience, but 4+ years of experience is the minimum", 4),
        ("Nice to have: 10+ years of experience in retail\n4+ years of experience in sales", 4),
        ("Preferred qualifications\n10+ years of experience\nRequirements\n4+ years of experience", 4),
        ("Preferred qualifications\n10+ years of experience\nMinimum qualifications:\n4+ years of experience", 4),
    ],
)  # fmt: skip
def test_a_wish_never_sets_the_minimum(text: str, expected: float) -> None:
    assert years(text) == ("overall", expected)


@pytest.mark.parametrize(
    "text",
    [
        "Preferred: 10+ years of experience",
        "Ideally 8+ years of experience",
        "Ideally 8+ years of experience, with 5+ years of experience in sales",
        "Preferred qualifications\n10+ years of experience in sales",
        "Nice to have\nA driving licence\n3+ years of experience in retail",
    ],
)
def test_a_wish_alone_states_no_minimum(text: str) -> None:
    assert years(text) == "not_stated"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Master's degree preferred, and 5+ years of experience in audit", 5),
        ("Experience in software, ideally for hospitals, and 5+ years in sales", 5),
        ("Minimum and preferred qualifications\n5+ years of experience in audit", 5),
        ("Preferred candidate profile\n5+ years of experience in audit", 5),
        ("The ideal candidate has 5+ years of experience in audit.", 5),
        ("Preferred location: Pune\n5+ years of experience in audit", 5),
        ("Preferred qualifications\nA law degree\nWhat you need\n5+ years of experience", 5),
    ],
)  # fmt: skip
def test_a_wish_about_something_else_leaves_the_minimum(text: str, expected: float) -> None:
    assert years(text) == ("overall", expected)


# --- 112: a minimum for one tool is never the job's -----------------------------------

UNLISTED = [
    "COBOL", "AutoCAD", "Premiere Pro", "Zig", "SolidWorks", "Blender", "Delphi", "Fortran",
    "QuickBooks", "Revit", "Cinema 4D", "Avid", "MATLAB Simulink", "Tally Prime", "VHDL",
]  # fmt: skip


@pytest.mark.parametrize("tool", UNLISTED)
@pytest.mark.parametrize(
    "form",
    [
        "8+ years of {}",
        "At least 8 years of experience in {}",
        "8+ years of hands-on experience using {}",
        "You bring 8+ years of {}, and patience.",
        "8+ years of {} in the banking industry",
        "8+ years in {} and a good eye",
        "You have used {} for 8+ years.",
    ],
)
def test_years_with_a_tool_nobody_listed_are_for_a_skill(form: str, tool: str) -> None:
    text = form.format(tool)
    found = years(text)
    assert found == ("skill", 8)
    job = "4+ years of experience in sales"
    assert years(f"{job}\n{text}") == ("overall", 4)


@pytest.mark.parametrize(
    "text",
    [
        "3+ years of experience writing Go",
        "3+ years of experience in cobol",
        "3+ years of cobol",
        "3+ years writing Haskell for a living",
        "COBOL: 3+ years",
        "AutoCAD experience of 3 years or more is essential for this drafting role.",
        "Comfortable in Blender, with no less than 3 years of using it for film work.",
    ],
)
def test_other_ways_to_ask_for_one_tool(text: str) -> None:
    assert years(text) == ("skill", 3)


SKILL_SENTENCES = [
    row
    for row in map(
        json.loads,
        (load_settings().root / "evals" / "sentences.jsonl").read_text("utf-8").splitlines(),
    )
    if row["form"] == "skill_level"
]


@pytest.mark.parametrize("row", SKILL_SENTENCES, ids=lambda row: row["sentence_id"])
def test_no_skill_sentence_of_the_project_sets_the_jobs_minimum(row: dict[str, Any]) -> None:
    assert row["expected"]["value"]["scope"] == "skill"
    assert years(row["text"])[0] != "overall"
    assert years(f"{row['text']}\n1+ years of experience in sales") == ("overall", 1)


@pytest.mark.parametrize(
    "work",
    [
        "of FMCG sales experience", "in BFSI", "in B2B SaaS", "in the NBFC sector", "in Pharma",
        "of teaching", "in retail", "in logistics", "of UX design experience", "in India",
        "in Investment Banking", "of nursing", "in journalism", "in a Big 4 firm", "in telecom",
        "of experience", "of R&D experience", "in HR", "and a degree", "is required",
        "in e-commerce or retail", "in M&A", "of experience is needed for this role",
    ],
)  # fmt: skip
def test_years_in_a_trade_stay_the_jobs_minimum(work: str) -> None:
    assert years(f"You have 6+ years {work}") == ("overall", 6)


@pytest.mark.parametrize(
    "text",
    [
        "6+ Years Of Experience In Business Analysis",
        "MUST HAVE 6+ YEARS OF EXPERIENCE IN LOGISTICS",
        "6+ years of experience in Customer Onboarding",
        "6+ years of experience in Clinical Trials",
        "6+ years in EdTech",
        "6+ years of Ophthalmology practice",
        "6+ years in Mumbai",
        "6 years of experience at Google or Amazon",
        "6+ years in IT security",
        "6+ years of experience in growth, brand marketing or partnerships",
        "6+ years in Growth, Brand Marketing or Partnerships",
        "6+ years of related work in data or software engineering",
        "6+ years of in-depth and hands-on experience in software engineering",
        "6+ years of quota-carrying, field-based sales",
        "6+ years of relevant experience in a Collections role",
        "6+ years of relevant experience in Collections role",
        "6+ years in ML systems",
    ],
)
def test_capitals_alone_make_no_tool_of_a_trade_or_a_place(text: str) -> None:
    assert years(text) == ("overall", 6)


@pytest.mark.parametrize(
    "text", ["6+ YEARS OF COBOL", "6+ Years Of Experience In AutoCAD", "6+ years of Mainframe work"]
)
def test_a_tool_is_seen_in_a_line_of_capitals_too(text: str) -> None:
    assert years(text) == ("skill", 6)


# --- 133 and 134: pay -----------------------------------------------------------------


def pay(low: float, high: float | None, period: str = "year") -> dict[str, Any]:
    return {"min": low, "max": high, "currency": "INR", "period": period}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("INR 25-30 LPA + ESOPs", pay(2_500_000, 3_000_000)),
        ("CTC: 25-30 LPA + 10% variable", pay(2_500_000, 3_000_000)),
        ("CTC: 25-30 LPA+ESOPs", pay(2_500_000, 3_000_000)),
        ("Salary: ₹20 lakhs per year + performance bonus", pay(2_000_000, 2_000_000)),
        ("CTC: 25 LPA + equity", pay(2_500_000, 2_500_000)),
        ("CTC: 25 LPA+", pay(2_500_000, None)),
        ("CTC: 25 LPA +, by experience", pay(2_500_000, None)),
        ("Salary: ₹30L+ per year", pay(3_000_000, None)),
        ("Salary: ₹30L+ for strong candidates", pay(3_000_000, None)),
    ],
)
def test_a_plus_before_an_extra_is_no_open_end(text: str, expected: Any) -> None:
    assert read("pay", text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Annual sales target of ₹50 lakhs per year",
        "You will carry a target of ₹2 crore per year.",
        "Average ACV: ₹40 lakhs per year",
        "Bring in ₹90 lakhs in sales per year.",
        "Our shops use ₹3 lakhs of paper per month.",
        "Close ₹50 lakhs per quarter and ₹2 crore per year.",
    ],
)
def test_money_the_job_brings_in_is_no_pay(text: str) -> None:
    assert read("pay", text) == "not_stated"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Pay: ₹12 lakhs per year", pay(1_200_000, 1_200_000)),
        ("Salary\n₹12 lakhs per year", pay(1_200_000, 1_200_000)),
        ("₹12 lakhs per year", pay(1_200_000, 1_200_000)),
        ("Pune | Full-time | ₹12 lakhs per year", pay(1_200_000, 1_200_000)),
        ("On-target earnings of ₹12 lakhs per year", pay(1_200_000, 1_200_000)),
        ("Hit your target and earn a salary of ₹12 lakhs per year", pay(1_200_000, 1_200_000)),
        ("12-15 LPA", pay(1_200_000, 1_500_000)),
    ],
)
def test_pay_that_is_said_to_be_pay_is_still_read(text: str, expected: Any) -> None:
    assert read("pay", text) == expected


# --- 135: denied and occasional arrangements ------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Not a hybrid role", "not_stated"),
        ("This is not a hybrid role.", "not_stated"),
        ("There is no hybrid option: this is an on-site role.", "onsite"),
        ("Please note this is not a fully remote role.", "not_stated"),
        ("This is not a work from home job.", "not_stated"),
        ("This isn't a remote position.", "not_stated"),
        ("You may work from anywhere for 30 days a year.", "not_stated"),
        ("Enjoy 4 weeks a year of working from anywhere.", "not_stated"),
        ("Occasional work from home is fine. This is an on-site role.", "onsite"),
        ("Work from anywhere for up to 4 weeks each year. This is a hybrid role.", "hybrid"),
        ("Not a hybrid role. This is a fully remote position.", "remote"),
        ("Not an office-based role: work from anywhere.", "remote"),
        ("You can work from anywhere.", "remote"),
        ("No agencies please. This is a remote role.", "remote"),
        ("We work remotely and meet for 5 days a year.", "remote"),
    ],
)
def test_a_denied_or_occasional_arrangement_is_not_the_jobs(text: str, expected: str) -> None:
    assert read("work_mode", text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Our team is based in London. Location: Pune",
        "Join us in Berlin, where our founders are.\nJob location: Pune",
        "Location: Pune\nOur team is based in London.",
    ],
)
def test_a_labelled_location_comes_before_prose(text: str) -> None:
    assert read("location", text) == [{"country": "India", "city": "Pune"}]
