"""The four pages over HTTP, with and without a report and a model."""

from __future__ import annotations

import os
import re
import socket
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import pytest
import yaml

from morning_read.mornings import KNOWN_BIAS
from morning_read.web import evidence, words
from morning_read.web.demo import NEW, OLD, Demo
from morning_read.web.names import metric_title
from morning_read.web.report import BY_CODE, load_report, show

from . import _world
from ._page import assert_ranked, look_up, read, says, strings
from .conftest import ROOT, Site, serve

PAGES = ("/", "/morning/p0001", "/changes", "/changes/mornings", "/limits", "/limits/figures")
ALWAYS = "Synthetic people."
BY_MODEL = "Judged by a model, not by a person"


def primary_comparisons(site: Site) -> dict[str, int]:
    return {
        row["label_source"]: i
        for i, row in enumerate((site.report or {}).get("comparisons", []))
        if (row["new"], row["old"]) == (NEW, OLD)
    }


def test_all_pages_answer_and_always_say_what_they_are(result_site: Site) -> None:
    site = result_site
    scorer = "Judged by a model" if "full" in primary_comparisons(site) else "Fit scored by code"
    for path in PAGES:
        answer = site.get(path)
        assert answer.status_code == 200, path
        assert_ranked(path, answer.text)
        page = read(answer.text)
        assert ALWAYS in page.words and "human labels 0 of 240 planned" in page.words
        assert f"{scorer}; human labels 0 of 240 planned" in page.words
        assert "MRCANARY" not in answer.text
    assert site.get("/healthz").json()["status"] == "ok"


def test_nothing_is_loaded_from_elsewhere(site: Site) -> None:
    for path in PAGES:
        answer = site.get(path)
        page = read(answer.text)
        assert all(url.startswith("/static/") or url == "data:," for url in page.loads), page.loads
        assert "<script" not in answer.text and "style=" not in answer.text
        assert "default-src 'none'" in answer.headers["content-security-policy"]
    css = site.get("/static/style.css").text
    assert "url(" not in css and "@import" not in css


def test_outbound_network_is_blocked() -> None:
    """`make r1` runs in a network namespace that has nothing but loopback. In CI that is the
    container's own, started with `--network none`."""
    if "1" not in (os.environ.get("MR_OFFLINE"), os.environ.get("MR_OFFLINE_CHECK")):
        pytest.skip("not started through `make r1`, or this system allows no network namespace")
    names = {name for _, name in socket.if_nameindex()}
    assert "lo" in names and not Path("/proc/net/route").read_text().splitlines()[1:]


def test_every_number_is_the_reports_number(result_site: Site) -> None:
    site = result_site
    seen = 0
    for path in PAGES:
        page = read(site.get(path).text)
        for (pointer, text), file in zip(page.numbers, page.files, strict=True):
            document = site.report if file == "report.json" else site.evidence.get(file)
            assert document is not None, f"{path} shows {text} and there is no {file}"
            value = look_up(document, pointer)
            assert says(text, value), f"{path}: {pointer} is {value}, the page says {text}"
        seen += page.files.count("report.json")
    assert (seen > 0) == (site.report is not None)


@pytest.mark.parametrize("path", ["/", "/changes", "/limits", "/limits/figures"])
def test_no_number_stands_without_its_source(site: Site, path: str) -> None:
    """A digit is a published number, a plain fact marked as one, or words of the report."""
    known = " ".join(strings(site.report))
    for text in read(site.get(path).text).loose:
        for sentence in re.split(r"(?<=[.])\s", text):
            assert not re.search(r"\d", sentence) or sentence in known, f"{path}: {text!r}"


def test_the_number_checker_can_fail() -> None:
    assert says("4.1%", 0.0412) and says("+0.08", 0.0833) and says("\u22120.04", -0.0417)
    assert says("31%", 0.31) and says("0", 0.0) and says("1,000", 1000)
    assert not says("4.2%", 0.0412) and not says("0.08", -0.0833) and not says("31%", 0.314)
    assert not says("", 0.0)


def test_shown_numbers() -> None:
    share = "share of mornings"
    assert [show(v, share) for v in (0.1, 0.0412, 0.0, 1.0)] == ["10%", "4.1%", "0%", "100%"]
    assert show(-0.0417, "bad jobs", signed=True) == "\u22120.04"
    assert show(0.5, "bad jobs", signed=True) == "+0.50"
    assert show(-0.001, "bad jobs", signed=True) == "0"
    assert show(12000, "jobs") == "12,000"


def assert_comparison(html: str, index: int, row: dict[str, Any]) -> None:
    source = BY_MODEL if row["label_source"] == "full" else BY_CODE
    label = f'<p class="source">{source}</p>'
    result = html[html.index('class="outcome"') : html.index('id="effects"')]
    assert f'<span class="verdict">{row["result"]}</span>' in result
    assert label in result
    effects = html.split('<div class="effect">')[1:]
    assert len(effects) == 2
    for block, name in zip(effects, ("d_bad", "d_good"), strict=True):
        effect = block.split("</div>")[0]
        assert label in effect
        assert f'data-figure="/comparisons/{index}/fixed/{name}/value"' in effect
    people = html.split('<li class="person">')[1:]
    assert len(people) == len(row["people"])
    for person in people:
        assert label in person.split("</ul>")[1].split("</li>")[0]
    rows = html[html.index('id="others"') :].split("</table>")[0].split("<tr>")[2:]
    assert rows and all(f'<td data-label="How it was scored">{source}</td>' in r for r in rows)


def test_results_say_who_scored_them_and_two_numbers_are_not_run(result_site: Site) -> None:
    """Numbers three and four wait in R1. Once judged, each follows its own publication rule."""
    site = result_site
    comparisons = primary_comparisons(site)
    selected = "full" if "full" in comparisons else "code"
    metrics = {
        row["id"]: (i, row)
        for i, row in enumerate((site.report or {}).get("metrics", []))
        if row["label_source"] == "full"
    }
    first, changes = site.get("/").text, site.get("/changes").text
    for text in (first, changes):
        for number, name in ((3, "bad_morning_rate"), (4, f"d_bad:{NEW}")):
            item = text[text.index(f'id="number-{number}"') :].split("</li>")[0]
            page = read(f"<li {item}</li>")
            i, metric = metrics.get(name, (-1, {}))
            withheld = metric.get("status") == "withheld"
            if withheld or (
                number == 3 and metric.get("value") is not None and metric.get("reason")
            ):
                assert " ".join(metric["reason"].split()) in page.words
            if number == 3 and metric.get("value") is not None:
                assert BY_MODEL in page.words and ">not yet run<" not in item
                assert f'data-figure="/metrics/{i}/value"' in item
            elif number == 4 and ("full" in comparisons or withheld):
                assert (BY_MODEL if selected == "full" else BY_CODE) in page.words
                assert ">not yet run<" not in item
                for effect in ("d_bad", "d_good"):
                    at = f"/comparisons/{comparisons[selected]}/fixed/{effect}/value"
                    assert f'data-figure="{at}"' in item
            else:
                if withheld:
                    assert ">withheld<" in item and BY_MODEL in page.words
                else:
                    assert ">not yet run<" in item
                assert "report.json" not in page.files
        for number in (1, 2):
            item = text[text.index(f'id="number-{number}"') :].split("\n    </li>")[0]
            assert BY_CODE.lower() in item.lower()
    if site.report is None or not site.report["comparisons"]:  # nothing scored yet
        assert "No result yet" in changes and "never filled in by hand" in changes
        return
    index = comparisons[selected]
    assert_comparison(changes, index, site.report["comparisons"][index])
    if "full" in comparisons and "code" in comparisons:
        index = comparisons["code"]
        assert_comparison(
            site.get("/changes?source=code").text, index, site.report["comparisons"][index]
        )


def test_the_promise_is_the_specs_and_how_often_one_draw_breaks_it_stands_beside(
    site: Site, tmp_path: Path
) -> None:
    spec = (ROOT / "docs" / "SPEC.md").read_text("utf-8")
    assert f'"{words.PROMISE}"' in spec
    found = evidence.measurements(site.evidence)
    beside = found["promise"].value
    for path in ("/", "/changes", "/limits"):
        text = read(site.get(path).text).words
        assert words.PROMISE in text and words.ONE_DRAW in text
        after = text[text.index(words.ONE_DRAW) :][:400]
        assert (beside.text if beside else evidence.NOT_MEASURED) in after
    missing = evidence.measurements(evidence.load(tmp_path))
    assert all(item.value is None and item.of is None for item in missing.values())


def test_limits_name_what_no_rate_controls(invented: Site) -> None:
    text = read(invented.get("/limits").text).words
    for part in (
        "but not between employers", "does not show that it supports",
        "one to three employers", "only names a person can hold", "three empty mornings",
        "plain estimate with no allowance for chance", "45.6%", "5,000", "12.3%", "78.9%",
        "missing at random",
    ):  # fmt: skip
        assert part in text, part


def test_a_coverage_that_nobody_measured_is_not_mentioned(committed: Site) -> None:
    measured = evidence.measurements(committed.evidence)["employers_vary"].value
    assert ('id="employers_vary"' in committed.get("/limits").text) == (measured is not None)


def test_every_row_of_the_report_has_a_plain_name(site: Site) -> None:
    for metric in (site.report or {}).get("metrics", []):
        title = metric_title(metric["id"])
        assert "_" not in title and "stretch-1y" not in title, title


def test_the_result_is_the_reports_word(invented: Site) -> None:
    page = invented.get("/changes").text
    assert '<span class="verdict">NOT ENOUGH EVIDENCE</span>' in page
    assert "Invented reason for a test." in page
    assert "SHIP" not in read(page).words


def test_the_verdict_words_and_margins_are_those_of_the_rule() -> None:
    rule = yaml.safe_load((ROOT / "evals" / "verdict_rule.yaml").read_text("utf-8"))
    assert set(words.VERDICT) == {step["result"] for step in rule["steps"]}
    assert set(words.FIRED) == set(rule["block"])
    assert rule["ship"]["d_bad"]["at_most"] == words.MARGIN_BAD
    assert rule["ship"]["d_good"]["at_least"] == words.MARGIN_GOOD
    assert words.VERDICT["SHIP"] == "Harm, if any, is within the allowed margin."


def test_the_first_page_opens_on_a_job_the_looser_rule_sends(
    invented: Site, invented_demo: Demo
) -> None:
    example = invented_demo.opening_example
    assert example is not None and example.decision_changed
    html = invented.get("/").text
    page = read(html)
    years = _world.years_of(invented_demo, example.person_id)
    assert f"has {years:g} year" in page.words
    assert "Today's rule stops it. A looser rule sends it. Which rule is right?" in page.words
    assert html.count('<span class="result fail">') == 1
    assert html.count("<li>\n    <h2>") == 4
    assert "<mark>" in html and "seen open on 25 December 2026" in page.words
    assert "Set aside: it goes against what you told me about experience." in page.words
    assert "Fits what you told me about" in page.words
    job = invented_demo.corpus.openings[invented_demo.corpus.index_of[example.opening_id]]
    assert job.url in page.links


def test_a_missing_quote_is_said(invented: Site, invented_demo: Demo) -> None:
    job = invented_demo.corpus.openings[0]
    missing = [
        o
        for o, fields in enumerate(invented_demo.corpus.fields)
        if fields["work_mode"].state == "not_stated"
    ]
    assert missing
    for o in missing[:5]:
        job = invented_demo.corpus.openings[o]
        page = read(invented.get(f"/?person=p0001&opening={quote(job.opening_id)}").text)
        assert "The posting does not state the way of working." in page.words


def test_a_trace_and_the_morning_agree(invented: Site, invented_demo: Demo) -> None:
    """The card on the morning page and the last step of the trace carry the same words."""
    checked = 0
    for person_id in list(invented_demo.people)[:8]:
        for rule in (OLD, NEW):
            run = invented_demo.ruled[rule].run
            assert run is not None
            p = invented_demo.scene.panel.index_of[person_id]
            html = invented.get(f"/morning/{person_id}?day=1&rule={rule}").text
            sent = html[html.index('id="sent"') : html.index('id="aside"')]
            links = re.findall(r'<h3><a href="(/\?person=[^"]+)"', sent)
            expected = int(run.sent[p, 0].sum())
            assert expected <= 3
            if expected:
                assert len(links) == expected
                reason = re.findall(r"<p>(Fits[^<]+|Nothing[^<]+)</p>", sent)[0]
                assert reason in invented.get(links[0].replace("&amp;", "&")).text
                checked += 1
            else:
                assert "Nothing today" in sent and "The closest miss" in sent
    assert checked


def test_what_is_known_has_a_source_for_every_fact(site: Site) -> None:
    html = site.get("/morning/p0001").text
    known = html[html.index('id="known"') :]
    facts = known.split("<dt>")[1:]
    assert len(facts) >= 5 and all('class="said"' in fact for fact in facts)
    page = read(html)
    assert all(line in page.words for line in KNOWN_BIAS)


def test_set_aside_names_the_rule(site: Site) -> None:
    html = site.get("/morning/p0001?day=5").text
    aside = html[html.index('id="aside"') : html.index('id="known"')]
    assert re.search(
        r"<summary>(Years of experience|City|Way of working|Kind of role): \d+ job", aside
    )
    assert "it goes against what you told me about" in aside


def test_gains_and_losses_are_the_reports_people(invented: Site) -> None:
    assert invented.report is not None
    html = invented.get("/changes?sort=name").text
    people = invented.report["comparisons"][0]["people"]
    assert len(people) >= 4, "the invented world must have people who gain and people who lose"
    assert html.count('<li class="person">') == len(people)
    worse, better = html.index('id="worse"'), html.index('id="better"')
    assert worse < better
    for person in people:
        for opening_id in person["changed"]:
            assert f"person={person['person_id']}&amp;opening={quote(opening_id)}" in html
    assert "Now sent" in html


def test_the_rows_behind_the_counts_are_the_runs_rows(invented: Site, invented_demo: Demo) -> None:
    for rule in (OLD, NEW):
        html = invented.get(f"/changes/mornings?rule={rule}").text
        counts = [int(n) for n in re.findall(r'rule=[^"]+">(\d)</a>', html)]
        run = invented_demo.ruled[rule].run
        tested = sorted(p.person_id for p in invented_demo.people.values() if p.split == "evaluate")
        assert run is not None and len(counts) == 5 * len(tested)
        rows = invented_demo.scene.panel.indices(tested)
        assert counts == run.sent[rows].sum(axis=2).ravel().tolist()


def test_no_score_of_the_people_tested_is_shown_before_the_report_has_it(
    invented: Site, invented_demo: Demo
) -> None:
    assert "label bad" in invented.get("/changes/mornings").text
    with serve(_world.demo(with_report=False)) as url:
        assert invented_demo.labels
        for path in PAGES:
            text = httpx.get(url + path, trust_env=False).text
            assert "label bad" not in text and "label good" not in text


def test_limits_lead_with_what_was_missed(invented: Site, committed: Site) -> None:
    html = invented.get("/limits").text
    assert html.index("Years of experience read correctly") < html.index("Still to come")
    assert "Invented: the target is 152." in html
    text = read(committed.get("/limits").text).words
    for part in ("0 of 240 planned", "0 of 50 planned", "Margins do not add up safely",
                 "New postings, new employers or new days are not covered", "matter of procedure"):  # fmt: skip
        assert part in text


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("/nothing", 404), ("/morning/p9999", 404), ("/morning/<b>x", 404),
        ("/morning/p0001?day=6", 404), ("/morning/p0001?day=", 404),
        ("/morning/p0001?rule=other", 404), ("/?person=p0001", 404),
        ("/?person=p0001&opening=%00", 404), ("/changes?sort=%F0%9F%99%82", 200),
        ("/changes/mornings?rule=x", 404), ("/docs", 404), ("/openapi.json", 404),
    ],
)  # fmt: skip
def test_a_wrong_address_gets_a_plain_page(invented: Site, path: str, status: int) -> None:
    answer = invented.get(path)
    assert answer.status_code == status
    assert "<h1" in answer.text and "<b>x" not in answer.text and "Traceback" not in answer.text


def test_the_person_picker_works_without_a_script(invented: Site) -> None:
    answer = invented.get("/morning?person=p0004")
    assert (answer.status_code, answer.headers["location"]) == (303, "/morning/p0004")


def test_without_a_model_or_a_report_the_pages_say_so() -> None:
    with serve(_world.demo(with_model=False, with_report=False)) as url:
        for path in PAGES:
            answer = httpx.get(url + path, trust_env=False)
            assert answer.status_code == 200, path
            assert not read(answer.text).numbers
        assert "not in this copy yet" in httpx.get(url + "/", trust_env=False).text
        assert "not in this copy yet" in httpx.get(url + "/morning/p0002", trust_env=False).text
        first = httpx.get(url + "/", trust_env=False).text
        assert "The decision did not change" not in first


def test_a_missing_report_is_none_and_a_wrong_one_is_an_error(tmp_path: Path) -> None:
    assert load_report(tmp_path / "report.json") is None
    (tmp_path / "report.json").write_text('{"metrics": [{"id": "coverage"}]}', "utf-8")
    with pytest.raises(ValueError, match="validation error"):
        load_report(tmp_path / "report.json")


def test_the_same_inputs_give_the_same_build(invented_demo: Demo) -> None:
    assert _world.demo().build_hash == invented_demo.build_hash
    assert _world.demo(with_report=False).build_hash != invented_demo.build_hash
