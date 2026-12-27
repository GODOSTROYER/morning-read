"""Visitors can distinguish a mechanical dataset result from the release evaluation."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from morning_read.config import Settings
from morning_read.web.app import create_app
from tests.morning_read.m8 import _world


def test_no_external_inputs_required_for_the_evidence_route(tmp_path, monkeypatch):
    monkeypatch.setenv("MR_ROOT", str(tmp_path))
    with TestClient(create_app(_world.demo())) as client:
        assert 'href="/discover/evidence"' in client.get("/discover").text
        answer = client.get("/discover/evidence")
        assert answer.status_code == 200
        assert "No discovery report" in answer.text
        assert "<table" not in answer.text
        assert not list(tmp_path.iterdir())


def test_published_evidence_is_generated_and_lives_apart_from_the_release(monkeypatch):
    root = Path(__file__).resolve().parents[3]
    monkeypatch.setenv("MR_ROOT", str(root))
    base = Settings(root).root / "experiments" / "discovery"
    report = json.loads((base / "reports" / "report.json").read_text("utf8"))
    from morning_read.discovery.benchmark import check

    check(base)
    with TestClient(create_app(_world.demo())) as client:
        response = client.get("/discover/evidence")
    assert response.status_code == 200
    html = response.text
    assert "Kaggle" in html and "O*NET" in html and "synthetic" in html.lower()
    assert "human" in html.lower() and "useful" in html.lower()
    assert "Postings captured on" not in html
    assert "No discovery report" not in html
    assert "<script" not in html
    for key, record in report["retrieval"].items():
        assert f'id="study-{key}"' in html
        if record["metrics"] is not None:
            for method in ("bm25", "semantic", "hybrid", "fixed"):
                rate = record["metrics"]["methods"][method]["hit_at_5"]
                assert f'data-rate="{key}-{method}">{rate:.1%}</td>' in html
    for key in ("after_slots", "before_slots", "before_violations", "recovered"):
        assert f'data-remote="{key}">{report["remote"][key]:,}</' in html
    for key in ("minimum_mismatches", "at_mismatches", "below_mismatches"):
        assert f'data-years="{key}">{report["experience"][key]:,}</' in html
    assert "data/licensed" not in html


def test_container_exposes_only_the_aggregate_from_experiments():
    root = Path(__file__).resolve().parents[3]
    allowed = (root / ".dockerignore").read_text("utf8").splitlines()
    relative = "experiments/discovery/reports/report.json"
    assert [s for s in allowed if s.startswith("!experiments")] == ["!" + relative]
    final = (root / "Dockerfile").read_text("utf8").split("\nFROM ")[-1]
    copies = [s for s in final.splitlines() if "experiments" in s]
    assert copies == [f"COPY --from=build /app/{relative} ./{relative}"]
