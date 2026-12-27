"""The first three rows of DEMO section 4, and the keyboard, in a real browser."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest

from .conftest import Site

pytestmark = pytest.mark.browser

PAGES = {
    "trace": "/",
    "morning": "/morning/p0001?day=1",
    "changes": "/changes",
    "mornings": "/changes/mornings",
    "limits": "/limits",
    "figures": "/limits/figures",
}
PHONE = {"width": 390, "height": 844}
DESKTOP = {"width": 1280, "height": 800}


@contextmanager
def opened(browser: Any, size: dict[str, int], url: str = "") -> Iterator[Any]:
    """A fresh visitor. Any request that leaves the site fails the test."""
    context = browser.new_context(viewport=size)
    context.set_default_timeout(10_000)
    page = context.new_page()
    outside: list[str] = []
    problems: list[str] = []

    def seen(request: Any) -> None:
        parts = urlsplit(request.url)
        if parts.scheme != "data" and parts.hostname != "127.0.0.1":
            outside.append(request.url)

    page.on("request", seen)
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    if url:
        page.goto(url)
    try:
        yield page
        assert not outside, outside
        assert not problems, problems
    finally:
        context.close()


def open_folds(page: Any) -> None:
    """As a visitor would, by clicking. The list does not shrink as they open."""
    for fold in page.locator("details > summary").all():
        fold.click()
    assert page.locator("details:not([open])").count() == 0


def needs_report(site: Site) -> None:
    if not (site.report or {}).get("comparisons"):
        pytest.skip("waits for reports/report.json with the stretch-1y comparison")


def keep(page: Any, site: Site, name: str, size: str) -> None:
    folder = os.environ.get("MR_SCREENSHOTS")
    if folder:
        Path(folder).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=f"{folder}/{site.name}-{name}-{size}.png", full_page=True)


@pytest.mark.parametrize("name", list(PAGES))
@pytest.mark.parametrize("size", ["phone", "desktop"])
def test_every_page_can_be_read(browser: Any, site: Site, name: str, size: str) -> None:
    """Row 1: nothing runs off the side, nothing is cut, and links are big enough to touch."""
    with opened(browser, PHONE if size == "phone" else DESKTOP, site.url + PAGES[name]) as page:
        keep(page, site, name, size)
        open_folds(page)
        width = page.evaluate("document.documentElement.scrollWidth")
        assert width <= page.viewport_size["width"], f"{width} px wide"
        wide = page.evaluate(
            """() => [...document.querySelectorAll('main *')].filter(e => {
                const box = e.getBoundingClientRect();
                return box.width && !e.closest('.scroll') && !e.closest('svg')
                    && (box.right > innerWidth + 1 || box.left < -1)
                    && getComputedStyle(e.closest('thead') || e).position !== 'absolute';
            }).map(e => e.tagName + '.' + e.className)"""
        )
        assert not wide, wide
        assert page.locator("nav[aria-label='Pages'] a").count() == 4
        assert page.locator("a[aria-current='page']").count() == 1
        for link in page.locator("nav[aria-label='Pages'] a, main .button, main button").all():
            assert link.bounding_box()["height"] >= 32
        size_of_text = page.evaluate("parseFloat(getComputedStyle(document.body).fontSize)")
        assert size_of_text >= 16


def test_a_phone_visitor_can_use_every_page(browser: Any, site: Site) -> None:
    """Row 1, by touch: from the first page to each of the others and through a morning."""
    with opened(browser, PHONE, site.url) as page:
        page.get_by_role("link", name="See their morning").click()
        page.get_by_role("navigation", name="Mornings").get_by_role("link").nth(2).click()
        assert "day=3" in page.url
        page.locator("#person").select_option("p0004")
        page.get_by_role("button", name="Show", exact=True).click()
        assert urlsplit(page.url).path == "/morning/p0004"
        page.locator("#aside ~ details summary").first.click()
        page.locator("#aside ~ details[open] a").first.click()
        assert page.locator(".steps > li").count() == 4
        page.get_by_role("link", name="Rule change").click()
        assert page.locator("h1").is_visible()
        page.get_by_role("link", name="Limits", exact=True).click()
        assert page.locator("h1").inner_text().startswith("What is unproven")


def test_the_losses_are_not_below_the_gains(browser: Any, site: Site) -> None:
    """Row 2: on a desktop, a person who loses is beside the gains, not after them."""
    needs_report(site)
    with opened(browser, DESKTOP, site.url + "/changes") as page:
        losses, gains = page.locator("#worse"), page.locator("#better")
        page.locator("#gains-and-losses").evaluate("e => e.scrollIntoView()")
        assert losses.locator("h3").bounding_box()["y"] <= gains.locator("h3").bounding_box()["y"]
        assert losses.locator("h3").bounding_box()["y"] < DESKTOP["height"]
        if losses.locator(".person").count():
            first = losses.locator(".person").first.bounding_box()
            assert first["y"] + 40 < DESKTOP["height"]
            losses.locator(".person .changed a").first.click()
            assert page.locator(".steps > li").count() == 4


@pytest.mark.parametrize("path", ["/", "/changes", "/limits"])
def test_any_number_leads_to_its_rows(browser: Any, result_site: Site, path: str) -> None:
    """Row 3: each published number is a link, and rows are on screen where it leads."""
    site = result_site
    needs_report(site)
    with opened(browser, DESKTOP, site.url + path) as page:
        numbers = page.locator("[data-figure]")
        assert numbers.count() > 0
        assert numbers.count() == page.locator("a[data-figure][href]").count()
        targets = {}
        for index, href in enumerate(
            numbers.evaluate_all("all => all.map(a => a.getAttribute('href'))")
        ):
            targets.setdefault(href, index)
        for href, index in targets.items():
            page.goto(site.url + path)
            open_folds(page)
            page.locator("[data-figure]").nth(index).click()
            page.wait_for_load_state()
            anchor = urlsplit(page.url).fragment
            place = page.locator(f"#{anchor}") if anchor else page.locator("main")
            rows = "e => e.matches('tr') || !!e.querySelector('tbody tr, li.person, li.job')"
            assert place.evaluate(rows), f"{href} has no rows"
            assert page.evaluate(
                "e => { const b = e.getBoundingClientRect(); return b.top < innerHeight && b.bottom > 0 }",
                place.element_handle(),
            ), href


def test_the_keyboard_is_enough(browser: Any, site: Site) -> None:
    """Skip link, visible focus, a fold opened, a person chosen and a page changed."""
    with opened(browser, DESKTOP, site.url + "/morning/p0001") as page:
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.className") == "skip"
        page.keyboard.press("Enter")
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.id") == "person"
        assert page.evaluate("getComputedStyle(document.activeElement).outlineStyle") != "none"
        page.locator("#person").press("ArrowDown")
        chosen = page.locator("#person").input_value()
        page.keyboard.press("Tab")
        page.keyboard.press("Enter")
        page.wait_for_url(f"**/morning/{chosen}")
        reached = set()
        for _ in range(60):
            page.keyboard.press("Tab")
            reached.add(page.evaluate("document.activeElement.tagName"))
            if "SUMMARY" in reached:
                break
        assert {"A", "SUMMARY"} <= reached
        page.keyboard.press("Enter")
        assert page.locator("details[open]").count() == 1
        page.get_by_role("link", name="Rule change").focus()
        page.keyboard.press("Enter")
        page.wait_for_url("**/changes")


def test_the_text_has_enough_contrast(browser: Any, invented: Site) -> None:
    """At least 4.5 to 1 for every piece of text on the page's own backgrounds."""
    script = """() => {
        const rgb = c => c.match(/[\\d.]+/g).map(Number);
        const light = c => { const [r, g, b] = c.map(v => { v /= 255;
            return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; });
            return .2126 * r + .7152 * g + .0722 * b; };
        const behind = e => { for (; e; e = e.parentElement) {
            const c = rgb(getComputedStyle(e).backgroundColor);
            if (c.length < 4 || c[3] > 0) return c.slice(0, 3); } return [255, 255, 255]; };
        const poor = new Set();
        for (const e of document.querySelectorAll('body *')) {
            if (![...e.childNodes].some(n => n.nodeType === 3 && n.data.trim())) continue;
            const a = light(rgb(getComputedStyle(e).color).slice(0, 3)), b = light(behind(e));
            const ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
            if (ratio < 4.5) poor.add(`${e.tagName}.${e.className} ${ratio.toFixed(2)}`);
        }
        return [...poor];
    }"""
    for path in PAGES.values():
        with opened(browser, DESKTOP, invented.url + path) as page:
            assert page.evaluate(script) == [], path
