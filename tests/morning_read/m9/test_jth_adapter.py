"""`mr jth` behaves as docs/EVAL_PLAN.md section 7 states, on invented rows only.

Days count from 2020-01-01. Expected values were worked out by hand from the 40-row fixture.
"""

from __future__ import annotations

import csv
import datetime as dt
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from morning_read import cli
from morning_read.adapters.jth import features as ft
from morning_read.adapters.jth import report, rows
from morning_read.adapters.jth.columns import COLUMNS
from tests.morning_read.m1.test_boundaries import SRC, import_graph

FIXTURE = Path(__file__).parent / "fixtures" / "jth_invented_40.csv"
DAY0 = dt.date(2020, 1, 1).toordinal()
INPUTS = {column for feature in ft.FEATURES for column in feature.columns}


def fixture_rows() -> rows.Loaded:
    return rows.load(FIXTURE, INPUTS)


def days(processes: Sequence[rows.Process]) -> list[int]:
    return [p.sent - DAY0 for p in processes]


def process(day: int, job: str = "j", candidate: str = "c", hit: bool = False) -> rows.Process:
    return rows.Process(candidate, job, DAY0 + day, hit, dict.fromkeys(INPUTS, "a"))


def out_folder(tmp_path: Path) -> Path:
    return tmp_path / "reports" / "private"


def write(path: Path, table: list[dict[str, str]]) -> Path:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, list(table[0]))
        writer.writeheader()
        writer.writerows(table)
    return path


def invented(path: Path, skill_decides: bool, flip_from: int | None = None) -> Path:
    """600 invented rows where either the skill overlap or the job decides the outcome.

    Outcomes of rows sent on or after ``flip_from`` are reversed.
    """
    rng = np.random.default_rng(7)
    table = []
    for i in range(600):
        job, match = int(rng.integers(20)), bool(rng.integers(2))
        chance = (0.9 if match else 0.05) if skill_decides else (0.9 if job < 6 else 0.05)
        hit = bool(rng.random() < chance)
        if flip_from is not None and i >= flip_from:
            hit = not hit
        sent = dt.date.fromordinal(DAY0 + i)
        row = {
            "candidate": f"invented-c{i}",
            "job": f"invented-j{job}",
            "sent": sent.isoformat(),
            "interview": (sent + dt.timedelta(9)).isoformat() if hit else "",
            "candidate_skills": "a;b" if match else "z",
            "job_skills": "a;b",
            "last_stage": "",
            "process_end": "",
        }
        table.append({COLUMNS[name]: value for name, value in row.items()})
    return write(path, table)


# --- Command -------------------------------------------------------------------------------


def command(
    monkeypatch: pytest.MonkeyPatch, root: Path, flag: str | None, *args: str
) -> tuple[int, str]:
    monkeypatch.setenv("MR_ROOT", str(root))
    if flag is None:
        monkeypatch.delenv("MR_ACCEPT_JTH_NC", raising=False)
    else:
        monkeypatch.setenv("MR_ACCEPT_JTH_NC", flag)
    result = CliRunner().invoke(cli.app, ["jth", *args])
    return result.exit_code, result.output


@pytest.mark.parametrize("flag", [None, "", "0", "yes"])
def test_without_the_flag_it_prints_the_notice_and_exits_3(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flag: str | None
) -> None:
    code, output = command(monkeypatch, tmp_path, flag, "--data", str(FIXTURE))
    assert code == 3
    assert output.startswith(report.NOTICE)
    assert list(tmp_path.iterdir()) == []


def test_with_the_flag_it_prints_the_notice_first_and_writes_only_private_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, output = command(monkeypatch, tmp_path, "1", "--data", str(FIXTURE))
    assert code == 0, output
    assert output.startswith(report.NOTICE)
    assert "not a company's no" in output and "never a guarantee" in output
    written = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file())
    assert written == ["reports/private/jth.json", "reports/private/jth.txt"]


def test_the_notice_states_every_term() -> None:
    notice = " ".join(report.NOTICE.split())
    for part in (
        "CC BY-NC 4.0",
        "non-commercial research and teaching only",
        "no attempt to re-identify people or companies",
        "It is not permission",
        "without the authors' written agreement",
        "separate research repo",
    ):
        assert part in notice


def test_missing_columns_are_listed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write(tmp_path / "x.csv", [{COLUMNS["job"]: "a", COLUMNS["sent"]: "2020-01-01"}])
    code, output = command(monkeypatch, tmp_path, "1", "--data", str(path))
    assert code == 2
    for name in COLUMNS.values():
        assert (name in output) == (name not in (COLUMNS["job"], COLUMNS["sent"]))


def test_results_are_refused_anywhere_else(tmp_path: Path) -> None:
    for out in (tmp_path, tmp_path / "reports", out_folder(tmp_path) / ".." / "public"):
        with pytest.raises(ValueError, match="only to reports/private"):
            report.run(FIXTURE, out, 1, lambda text: None)
    assert list(tmp_path.iterdir()) == []


# --- Rows, label and split -----------------------------------------------------------------


def test_eligible_rows_and_labels() -> None:
    loaded = fixture_rows()
    assert (loaded.rows, loaded.as_of - DAY0) == (40, 400)
    assert loaded.dropped == {
        "no candidate or job id": 0,
        "no sent date": 1,
        "under 60 days of follow-up": 3,  # sent on days 341, 360 and 390
        "interview dated before the résumé was sent": 1,
    }
    assert len(loaded.processes) == 35
    label = {p.sent - DAY0: p.interviewed for p in loaded.processes}
    assert label[340]  # 60 days of follow-up exactly, interview on day 60
    assert label[11] and not label[24]  # interviews 60 and 61 days after


def test_an_earlier_end_drops_more_rows() -> None:
    loaded = rows.load(FIXTURE, INPUTS, dt.date.fromordinal(DAY0 + 399))
    assert max(days(loaded.processes)) == 329


def test_the_split_and_each_exclusion() -> None:
    blocks = rows.split(fixture_rows().processes)
    # 35 rows: 21, 7 and 7. Calibrate starts on day 147 and test on day 294.
    assert days(blocks.train) == [0, 5, 11, 18, 24, 31, 38, 45, 52, 60, 70, 80, 87]
    # Day 168 repeats a training pair. Days 235 and 273 end after day 294; day 234 ends on it.
    assert days(blocks.calibrate) == [147, 189, 210, 234]
    # Day 301 repeats a calibration pair and day 315 a training pair.
    assert days(blocks.test) == [294, 308, 322, 329, 340]
    assert blocks.dropped == {
        "train: 60 days end after the next block starts": 8,
        "calibrate: pair seen in an earlier block": 1,
        "calibrate: 60 days end after the next block starts": 2,
        "test: pair seen in an earlier block": 2,
    }


def test_a_pair_of_a_dropped_earlier_row_still_counts_as_seen() -> None:
    made = [process(100 * i, candidate=f"c{i}") for i in range(10)]
    made[5] = process(550, candidate="again")  # its window ends after day 600
    made[7] = process(700, candidate="again")
    blocks = rows.split(made)
    assert 550 not in days(blocks.train) and 700 not in days(blocks.calibrate)


def test_rows_of_one_day_are_never_in_two_blocks() -> None:
    made = [process(d, candidate=f"c{i}") for i, d in enumerate([0, 1, 2, 3, 4, 200, 200, 200])]
    made += [process(400, candidate="x"), process(400, candidate="y")]
    blocks = rows.split(made)  # the 60% mark falls on the second row of day 200
    assert days(blocks.train) == [0, 1, 2, 3, 4]
    assert days(blocks.calibrate) == [200, 200, 200]
    assert days(blocks.test) == [400, 400]


# --- Past rate -----------------------------------------------------------------------------


def test_the_past_rate_uses_only_processes_sent_more_than_60_days_before() -> None:
    history = ft.History(fixture_rows().processes)
    j1, j3 = "invented-j1", "invented-j3"
    assert history.settled(j3, DAY0 + 147) == (2, 2)  # day 87 is exactly 60 days before
    assert history.settled(j3, DAY0 + 148) == (3, 2)  # and now 61; it has no interview
    assert history.settled(j1, DAY0 + 147) == (5, 2)
    # Rows the split leaves out are still part of a job's past: days 110, 126 and 168.
    assert history.settled(j1, DAY0 + 294) == (9, 4)
    assert history.settled("unknown", DAY0 + 294) == (0, 0)


def test_the_past_rate_is_smoothed_towards_all_jobs() -> None:
    history = ft.History(fixture_rows().processes)
    # Before day 87 all jobs have 12 processes and 6 interviews: (6 + 1) / (12 + 2) = 0.5.
    assert history.settled(None, DAY0 + 147) == (12, 6)
    assert history.past_rate("invented-j3", DAY0 + 147) == pytest.approx((2 + 5 * 0.5) / (2 + 5))
    assert history.past_rate("unknown", DAY0 + 147) == pytest.approx(0.5)


def test_skill_overlap() -> None:
    def overlap(candidate: str, job: str) -> float:
        cells = {COLUMNS["candidate_skills"]: candidate, COLUMNS["job_skills"]: job}
        return ft.skill_overlap(ft.Known("j", DAY0, cells), ft.History([]))

    assert overlap("Python; SQL", "python;go") == 0.5
    assert overlap("", "python") == overlap("python", "") == 0.0


# --- Leak check ----------------------------------------------------------------------------


def with_cells(column: str, later: int) -> list[rows.Process]:
    """The fixture, each row with a date that many days after it was sent."""
    return [
        replace(p, cells={**p.cells, column: dt.date.fromordinal(p.sent + later).isoformat()})
        for p in fixture_rows().processes
    ]


def test_the_real_inputs_pass_the_leak_check() -> None:
    made = fixture_rows().processes
    assert ft.feature_table(ft.FEATURES, made, made).shape == (35, 3)


@pytest.mark.parametrize(
    "column",
    [
        "last_stage_reached",
        "end_of_process_date",
        "End_Of_Process_Date",
        COLUMNS["interview"],
        "inferred_sex",
        "inferredNationality",
        "candidate_age",
    ],
)
def test_a_planted_forbidden_column_is_caught(column: str) -> None:
    made = with_cells(column, -1)  # forbidden even when its date is in the past
    planted = ft.Feature("planted", (column,), lambda known, past: float(len(known.cells[column])))
    with pytest.raises(ft.LeakError, match=f"forbidden column {column}"):
        ft.feature_table([*ft.FEATURES, planted], made, made)


def test_a_planted_column_dated_after_the_sent_date_is_caught() -> None:
    planted = ft.Feature("planted", ("offer_date",), lambda known, past: 1.0)
    made = with_cells("offer_date", 1)
    with pytest.raises(ft.LeakError, match="offer_date is dated after the sent date"):
        ft.feature_table([planted], made, made)
    same_day = with_cells("offer_date", 0)
    ft.feature_table([planted], same_day, same_day)


@pytest.mark.parametrize("ahead", [1, 30, 200])
def test_a_planted_past_rate_that_looks_too_far_is_caught(ahead: int) -> None:
    made = fixture_rows().processes
    planted = ft.Feature(
        "planted", (), lambda known, past: past.settled(None, known.sent + ahead)[1]
    )
    with pytest.raises(ft.LeakError, match="planted changes with what happened later"):
        ft.feature_table([planted], made, made)


def test_an_input_cannot_read_a_column_it_did_not_declare() -> None:
    made = with_cells("offer_date", 1)
    planted = ft.Feature("planted", (), lambda known, past: float(len(known.cells["offer_date"])))
    with pytest.raises(KeyError):
        ft.feature_table([planted], made, made)


def test_a_leaking_input_stops_the_whole_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    column = COLUMNS["process_end"]
    planted = ft.Feature("planted", (column,), lambda known, past: float(bool(known.cells[column])))
    monkeypatch.setattr(report, "FEATURES", (*ft.FEATURES, planted))
    code, output = command(monkeypatch, tmp_path, "1", "--data", str(FIXTURE))
    assert code == 2 and "forbidden column" in output
    assert list(tmp_path.iterdir()) == []


# --- Policies and numbers ------------------------------------------------------------------


def test_ties_share_the_places_that_are_left() -> None:
    order = np.array([3.0, 1.0, 1.0, 1.0, 0.0])
    assert report.places(order, 50).tolist() == pytest.approx([1, 2 / 3, 2 / 3, 2 / 3, 0])
    assert report.places(order, 10).tolist() == [1, 0, 0, 0, 0]
    assert report.places(np.zeros(4), 30).tolist() == [0.5] * 4
    assert report.places(order, 100).tolist() == [1] * 5


def test_logistic_regression_is_at_the_minimum_of_its_penalised_cost() -> None:
    rng = np.random.default_rng(3)
    x = rng.normal(size=(400, 2)) * [1.0, 50.0]
    y = (rng.random(400) < 1 / (1 + np.exp(-(0.5 + 2 * x[:, 0])))).astype(float)
    model = ft.Logistic.fit(x, y)
    left = model.predict(x) - y
    assert left.sum() == pytest.approx(0, abs=1e-6)
    slopes = ((x - model.mean) / model.scale).T @ left + ft.RIDGE * model.weights[1:]
    assert slopes == pytest.approx([0, 0], abs=1e-6)
    assert 1.6 < model.weights[1] < 2.4
    # Perfectly separated rows must not blow up.
    assert np.isfinite(
        ft.Logistic.fit(np.arange(6.0)[:, None], np.array([0, 0, 0, 1, 1, 1.0])).weights
    ).all()


def test_the_limit_counts_rows_sent_without_an_interview_per_job() -> None:
    chance, y = np.array([0.9, 0.5, 0.5]), np.array([0.0, 1.0, 0.0])
    losses = report.limit_losses(chance, y, np.array([0, 0, 1]))
    at = {round(float(g), 3): losses[:, i].tolist() for i, g in enumerate(report.GRID)}
    assert at[0.05] == [0, 0]
    assert at[0.1] == [0.5, 0]
    assert at[0.5] == [0.5, 1]


def test_the_detectable_difference_grows_when_rows_of_a_job_are_alike() -> None:
    test = [process(900, job=f"j{i % 10}") for i in range(100)]
    alike = [process(i, job=f"j{i % 10}", hit=i % 10 < 5) for i in range(100)]
    mixed = [process(i, job=f"j{i % 10}", hit=i // 10 < 5) for i in range(100)]
    assert report.same_job_correlation(alike) == pytest.approx(1)
    assert report.same_job_correlation(mixed) == 0
    # Rate 0.5, 30 sent: 2.8016 * sqrt(2 * 0.25 / 30) = 0.3617; ten alike per job reaches the cap.
    assert report.detectable_difference(mixed, test) == pytest.approx(0.3617, abs=1e-4)
    assert report.detectable_difference(alike, test) == 1.0


def test_numbers_on_a_block_worked_by_hand() -> None:
    made = [process(i, job=f"j{i // 2}", hit=i in (0, 2)) for i in range(10)]
    order = np.arange(10.0)[::-1]
    found = report.measure(made, {"p": ft.Scored(order, np.full(10, 0.5))}, 200, 1)["p"]
    rates = {share: value["estimate"] for share, value in found["interview_rate"].items()}
    assert rates == pytest.approx({"10": 1.0, "30": 2 / 3, "50": 2 / 5, "100": 2 / 10})
    assert found["brier"]["estimate"] == pytest.approx(0.25)


# --- Order of the run ----------------------------------------------------------------------


def test_the_stop_rule_stops_before_the_test_block(tmp_path: Path) -> None:
    said: list[str] = []
    out = out_folder(tmp_path)
    data = invented(tmp_path / "a.csv", skill_decides=False)
    end = dt.date.fromordinal(DAY0 + 700)
    result = report.run(data, out, 1, said.append, end, draws=200)
    assert result["stopped"] and "test" not in result and "limit" not in result
    assert "The test block was not scored" in said[-1]
    before = (out / "jth.json").read_bytes()
    # The test block starts at row 480. Reversing its outcomes changes nothing at all.
    data = invented(tmp_path / "b.csv", skill_decides=False, flip_from=480)
    report.run(data, out, 1, lambda text: None, end, draws=200)
    assert (out / "jth.json").read_bytes() == before


def test_counts_and_detectable_difference_come_before_any_test_result(tmp_path: Path) -> None:
    runs = []
    for name, flip in (("a.csv", None), ("b.csv", 480)):
        said: list[str] = []
        data = invented(tmp_path / name, skill_decides=True, flip_from=flip)
        end = dt.date.fromordinal(DAY0 + 700)
        result = report.run(data, out_folder(tmp_path), 1, said.append, end, draws=200)
        assert not result["stopped"]
        assert set(result["test"]) == set(result["limit"]) == set(ft.POLICIES)
        at = next(i for i, text in enumerate(said) if text.startswith("Test block"))
        runs.append((said[:at], said[at:]))
    (early, late), (early_flipped, late_flipped) = runs
    assert early == early_flipped and late != late_flipped
    text = "\n".join(early)
    assert "\ntest: 120\n" in text and "smallest detectable difference" in text


def test_a_run_repeats_exactly(tmp_path: Path) -> None:
    out = out_folder(tmp_path)
    report.run(FIXTURE, out, 5, lambda text: None)
    before = (out / "jth.json").read_bytes()
    report.run(FIXTURE, out, 5, lambda text: None)
    assert (out / "jth.json").read_bytes() == before


# --- Boundary ------------------------------------------------------------------------------


def test_the_adapter_imports_only_stats_numpy_and_the_standard_library() -> None:
    graph = import_graph(SRC)
    modules = [name for name in graph if name.startswith("morning_read.adapters")]
    assert "morning_read.adapters.jth.report" in modules
    for module in modules:
        for name in graph[module]:
            allowed = (
                name in ("morning_read", "morning_read.stats")
                or name.startswith("morning_read.adapters")
                or name.split(".")[0] in {"numpy", *sys.stdlib_module_names}
            )
            assert allowed, f"{module} imports {name}"
            assert name.split(".")[0] not in ("urllib", "http", "socket"), f"{module}: {name}"
