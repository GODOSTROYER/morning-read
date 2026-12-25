"""Secondary changes, the API of results, the limits page, and every number in between."""

from __future__ import annotations

import json
import re

import httpx

from morning_read.web import limits, words
from morning_read.web.demo import NEW, OLD, SECONDARY, Demo
from morning_read.web.names import metric_title
from tests.morning_read.r1 import _world as first
from tests.morning_read.r1._page import look_up, read, says, strings
from tests.morning_read.r1.conftest import Site, serve

from . import _world

SECONDARY_ROWS = (
    "harm_p", "within_p", "d_bad", "d_good", "d_empty3", "bad_morning_new", "bad_morning_old",
    "d_bad.without_one_company", "d_bad.without_one_morning", "d_good.without_one_company",
    "d_good.without_one_morning", "recalibrated.d_bad", "recalibrated.d_good", "label_coverage",
    "bad_morning_rate", "bad_share_sent", "coverage", "empty_mornings", "rule_breaks",
    "violations_sent", "false_silence",
)  # fmt: skip
"""The ids that `evals/secondary.py` and `evals/effects.py` write for such a change."""
PAGES = (
    "/", "/morning/p0001", "/changes", *(f"/changes/{policy}" for policy in SECONDARY),
    *(f"/changes/mornings?rule={policy}" for policy in (OLD, NEW, *SECONDARY)),
    "/changes/explore", "/try", "/limits", "/limits/figures",
)  # fmt: skip


def test_every_number_is_the_reports_number(site: Site) -> None:
    for path in PAGES:
        answer = site.get(path)
        assert answer.status_code == 200, path
        page = read(answer.text)
        for (pointer, text), file in zip(page.numbers, page.files, strict=True):
            document = site.report if file == "report.json" else site.evidence.get(file)
            assert document is not None, f"{path} shows {text} and there is no {file}"
            assert says(text, look_up(document, pointer)), f"{path}: {pointer} {text}"


def test_no_number_stands_without_its_source(site: Site) -> None:
    known = " ".join(strings(site.report))
    for path in PAGES:
        if path.startswith("/changes/mornings"):
            continue
        # The people of the invented world have a number for a name.
        html = re.sub(r"Invented Person \d+", "Someone", site.get(path).text)
        for text in read(html).loose:
            for sentence in re.split(r"(?<=[.])\s", text):
                assert not re.search(r"\d", sentence) or sentence in known, f"{path}: {text!r}"


def test_secondary_changes_use_only_their_three_texts(invented: Site) -> None:
    listed = invented.get("/changes").text
    section = listed[listed.index('id="secondary"') :].split("</section>")[0]
    for n, policy in enumerate(SECONDARY):
        assert _world.RESULTS[n] in section and f'href="/changes/{policy}"' in section
        html = invented.get(f"/changes/{policy}").text
        page = read(html)
        assert f'<span class="verdict">{_world.RESULTS[n]}</span>' in html
        for word in ("SHIP", "BLOCK", "NOT ENOUGH EVIDENCE", "NO CHANGE"):
            assert word not in page.words, f"{policy}: {word}"
            assert word not in read(f"<p>{section}</p>").words if n == 0 else True
        assert words.RULE_MEANS[policy][1:] in page.words
        assert policy not in page.words, "a file name is not a name"


def test_a_secondary_change_shows_its_two_corrected_p_values(invented: Site) -> None:
    for policy in SECONDARY:
        page = read(invented.get(f"/changes/{policy}").text)
        assert "P-value for harm" in page.words
        assert "P-value for harm within the margins" in page.words
        assert "0.031" in [text for _, text in page.numbers], policy
        assert "holm" not in page.words.lower()
    assert "holm" not in read(invented.get("/limits/figures").text).words.lower()


def test_every_row_about_a_secondary_change_has_a_plain_name(invented: Site) -> None:
    assert invented.report is not None
    ids = [row["id"] for row in invented.report["metrics"]]
    ids += [f"{name}:{policy}" for policy in SECONDARY for name in SECONDARY_ROWS]
    for metric in ids:
        title = metric_title(metric)
        assert "_" not in title and not any(policy in title for policy in SECONDARY), title
        for part in ("harm p", "within p", "without one", "d bad", "d good"):
            assert part not in title, title


def test_a_secondary_change_before_its_result(committed: Site) -> None:
    for policy in SECONDARY:
        page = read(committed.get(f"/changes/{policy}").text)
        if not (committed.report or {}).get("comparisons"):
            assert "No result yet" in page.words and not page.numbers


def test_the_rows_of_a_secondary_change_lead_to_its_own_trace(
    invented: Site, invented_demo: Demo
) -> None:
    for policy in SECONDARY:
        html = invented.get(f"/changes/{policy}").text
        links = re.findall(r'href="(/\?person=[^"]+)"', html)
        people = _world.changed_people(invented_demo, policy)
        assert bool(links) == bool(people), policy
        if links:
            assert f"rule={policy}" in links[0]
            trace = read(invented.get(links[0].replace("&amp;", "&")).text).words
            own = words.RULES[policy]
            # One name begins with the other, so it is taken out before looking for the other.
            assert own in trace and words.RULES[NEW] not in trace.replace(own, "")


def test_the_scorings_of_the_people_tested_before_any() -> None:
    """No row, a row with no run in it, and never "scored 7 times": one run adds several."""
    world = _world.demo()
    made = _world.report(world)
    rows = [row for row in made["metrics"] if row["id"] != "evaluation_runs"]
    empty = first.not_run("evaluation_runs", "no scored run is recorded yet", "none")
    for metrics, said in ((rows, "Not in the report yet"), ([*rows, empty], "Not yet run")):
        world.report = type(world.report).model_validate(made | {"metrics": metrics})  # type: ignore[union-attr]
        card = next(c for c in limits.cards(world) if c.title.startswith("Scorings"))
        assert card.state == said and card.done is None
    assert "times" not in metric_title("evaluation_runs")


def test_a_word_in_brackets_is_explained_once_beside_its_quote(committed: Site) -> None:
    """And only where a quote has one."""
    with_one = without = 0
    for number in range(1, 21):
        html = committed.get(f"/morning/p{number:04}").text
        quoted = bool(re.search(r'class="said">[^<]*\[(pronoun|name|college)\]', html))
        assert html.count(words.BRACKETS) == quoted, number
        with_one, without = with_one + quoted, without + (not quoted)
    assert with_one and without
    for part in ("pronoun", "name", "college"):
        assert part in words.BRACKETS


def test_the_results_api(invented: Site) -> None:
    assert invented.report is not None
    by_policy = {row["new"]: row for row in invented.report["comparisons"]}
    for policy, row in by_policy.items():
        answer = invented.get(f"/api/changes/{policy}")
        assert answer.status_code == 200
        (found,) = answer.json()["comparisons"]
        assert found == json.loads(json.dumps(row)), policy
    assert invented.get("/api/changes/other").status_code == 404
    with serve(_world.demo(with_report=False)) as url:
        answer = httpx.get(f"{url}/api/changes/{NEW}", trust_env=False).json()
        assert answer == {"policy": NEW, "comparisons": [], "status": "not yet run"}


def test_the_risk_statement_stands_with_its_coverage(invented: Site) -> None:
    html = invented.get("/changes").text
    order = [html.index(f'id="{name}"') for name in ("result", "effects", "stated-risk", "gains", "others", "planted-changes")]  # fmt: skip
    assert order == sorted(order)
    risk = read("<section>" + html[html.index('id="stated-risk"') - 4 :].split("</section>")[0].partition(">")[2] + "</section>").words  # fmt: skip
    for part in (words.STATED_RISK, "Places filled", "Bad jobs among those sent", words.SCOPE):
        assert part in risk


def test_the_strip_says_who_judged(invented_demo: Demo) -> None:
    world = _world.demo()
    made = _world.report(world)
    made["comparisons"].append(made["comparisons"][0] | {"label_source": "full"})
    world.report = type(world.report).model_validate(made)
    with serve(world) as url:
        page = read(httpx.get(url + "/changes", trust_env=False).text).words
    assert "Judged by a model; human labels" in page and "Fit scored by code; human" not in page


def test_limits_say_everything_the_demo_owes(invented: Site, committed: Site) -> None:
    html = invented.get("/limits").text
    text = read(html).words
    assert html.index('id="missed"') < html.index('id="status"')
    for part in (
        "human", "Captured days", "Real hiring outcomes", "Fields checked by a person",
        "matter of procedure", "Margins do not add up safely", "18.7%", "days and employers",
        "7 recorded scorings", _world.SPLIT[1:],
        "No result on real data is reported here", "firmly",
    ):  # fmt: skip
        assert part in text, part
    real = read(committed.get("/limits").text)
    assert "fields.json" in real.files and "prefs.json" in real.files
    assert "Two readings of the same posting that agree" in real.words
