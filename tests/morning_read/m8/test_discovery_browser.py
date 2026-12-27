"""An unassisted visitor can test the invented search and every follow-up example."""

from typing import Any

import pytest

from tests.morning_read.r1.conftest import Site
from tests.morning_read.r1.test_browser import DESKTOP, PHONE, opened

pytestmark = pytest.mark.browser


def within_screen(page: Any) -> None:
    assert page.locator("h1").is_visible()
    assert page.title().endswith(" · morning-read")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert not page.locator('[role="alert"]').count()


@pytest.mark.parametrize("size", [PHONE, DESKTOP])
def test_one_more_half_hour_changes_both_eligible_lists(browser: Any, invented: Site, size):
    with opened(browser, size, invented.url + "/try") as page:
        page.get_by_role("link", name="Search by the task you want to keep").click()
        within_screen(page)
        verdict = page.locator("#verdict")
        titles = page.locator("#shortlist h3")
        assert "Platform Engineer" in verdict.inner_text()
        assert "2027-01-01" in verdict.inner_text()
        assert "Platform Engineer" not in titles.all_text_contents()
        page.get_by_label("Your day ends").fill("17:30")
        page.get_by_role("button", name="Check matches").click()
        assert verdict.get_attribute("data-status") == "pass"
        assert titles.first.inner_text() == "Platform Engineer"
        assert "video playback" in page.locator("#shortlist").inner_text()
        page.get_by_label("Search with").select_option("whole")
        page.get_by_role("button", name="Check matches").click()
        assert titles.nth(2).inner_text() == "Platform Engineer"
        page.get_by_text("Experience and alternatives", exact=True).click()
        page.get_by_label("Years leading", exact=True).fill("")
        page.get_by_role("button", name="Check matches").click()
        assert verdict.get_attribute("data-status") == "unknown"
        assert "Platform Engineer" not in titles.all_text_contents()
        assert "?" not in page.url
        within_screen(page)


@pytest.mark.parametrize("size", [PHONE, DESKTOP])
def test_every_case_recomputes_in_the_browser(browser: Any, invented: Site, size):
    with opened(browser, size, invented.url + "/discover") as page:
        links = page.locator("#examples a")
        assert links.count() == 7
        for i in range(7):
            links.nth(i).click()
            within_screen(page)
            outcome = page.locator("#outcome")
            before = outcome.inner_text()
            if page.url.endswith("/hinglish"):
                page.get_by_label("Work preference").fill("Hybrid possible hai")
            else:
                control = page.locator("form select").first
                chosen = control.input_value()
                value = next(
                    item.get_attribute("value")
                    for item in control.locator("option").all()
                    if item.get_attribute("value") != chosen
                )
                control.select_option(value)
            page.get_by_role("button", name="Run this case").click()
            assert outcome.inner_text() != before, page.url
            assert "?" not in page.url
            within_screen(page)
            page.get_by_role("link", name="All examples", exact=True).click()
