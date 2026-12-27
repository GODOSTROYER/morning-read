"""Titles map to the four role families by the committed rules."""

from pathlib import Path

import pytest

from morning_read.text import TitleFamilies

ROOT = Path(__file__).resolve().parents[3]
FAMILIES = TitleFamilies.load(ROOT / "data" / "title_families.yaml")


@pytest.mark.parametrize(
    ("title", "family"),
    [
        ("Senior Backend Engineer", "software"),
        ("SDE-III", "software"),
        ("Member of Technical Staff, Kernel", "software"),
        ("Engineering Manager, Accounting Products", "software"),
        ("Staff Full-Stack Engineer", "software"),
        ("Java Architect", "software"),
        ("Data Scientist III", "data_ml"),
        ("SDE III - Data Engineering", "data_ml"),
        ("Machine Learning Engineer (L3)", "data_ml"),
        ("Sr. Product Analyst", "data_ml"),
        ("Product Manager \u2013 Ads Data Platform", "product"),
        ("Sr. Product Manager, Account Management", "product"),
        ("Sr.Product Manager \u2013 Marketing OS, LeadGen", "product"),
        ("Product Management - Lending Product", "product"),
        ("Product Marketing Manager", "gtm"),
        ("Head of Product Marketing", "gtm"),
        ("Senior Sales Engineer", "gtm"),
        ("Solutions Architect (India)", "gtm"),
        ("KAM -Manager - Paytm Ads", "gtm"),
        ("Go-to-Market Strategist", "gtm"),
        ("Growth Management - UPI", "gtm"),
        ("Product Designer", "other"),
        ("Tech Recruiter", "other"),
        ("Talent Acquisition- Business & Sales Hiring", "other"),
        ("Technical Support Engineer II", "other"),
        ("Senior Technical Program Manager - IT GTM", "other"),
        ("Legal Contracts", "other"),
        ("Salesforce Technical Lead", "other"),  # "sales" is only part of a word
        ("Chair", "other"),
        ("", "other"),
    ],
)
def test_title_family(title: str, family: str) -> None:
    assert FAMILIES.family(title) == family
    assert FAMILIES.family(title.upper()) == family
