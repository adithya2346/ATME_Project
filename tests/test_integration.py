"""End-to-end integration tests between Member 1 outputs and Member 2 API/recommendations."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api import main as api_main
from recommend import config as recommend_config
from recommend.engine import generate_recommendations

client = TestClient(api_main.app, raise_server_exceptions=False)

EXPECTED_BUILDINGS = [
    "Hog_education_Casandra",
    "Hog_education_Donnie",
    "Hog_education_Jewel",
]


def test_real_buildings_metrics_forecast_and_recommendations_e2e() -> None:
    r_bld = client.get("/buildings")
    assert r_bld.status_code == 200
    assert r_bld.json() == {"buildings": EXPECTED_BUILDINGS, "data_source": "real"}

    r_met = client.get("/metrics")
    assert r_met.status_code == 200
    assert r_met.json() == {
        "mape": pytest.approx(9.67279481420204),
        "baseline_mape": pytest.approx(11.88684802549154),
    }
    assert r_met.headers["x-metrics-verified"] == "true"
    assert r_met.headers["x-data-mode"] == "real"
    assert r_met.headers["x-training-status"] == "completed"

    for building_id in EXPECTED_BUILDINGS:
        r_fc = client.get("/forecast", params={"building_id": building_id})
        assert r_fc.status_code == 200
        rows = r_fc.json()
        assert len(rows) == 744
        future = [row for row in rows if row["timestamp"] > "2017-12-31T23:00:00"]
        historical = [row for row in rows if row["timestamp"] <= "2017-12-31T23:00:00"]
        assert len(historical) == 720
        assert len(future) == 24
        assert all(row["actual_kwh"] is not None for row in historical)
        assert all(row["actual_kwh"] is None for row in future)
        assert future[0]["timestamp"] == "2018-01-01T00:00:00"
        assert future[-1]["timestamp"] == "2018-01-01T23:00:00"

        r_rec = client.get("/recommendations", params={"building_id": building_id})
        assert r_rec.status_code == 200
        recs = r_rec.json()
        assert isinstance(recs, list)
        for rec in recs:
            assert set(rec.keys()) == {"title", "reason", "saving_kwh", "saving_inr"}
            assert rec["saving_kwh"] >= 0.0
            assert rec["saving_inr"] >= 0.0
            # Regression guard: historical Dec 2017 test peaks must never trigger future peak rule
            assert "2017-12-" not in rec["reason"]
            assert "18.63%" not in rec["reason"]


def test_docs_openapi_and_cors_headers() -> None:
    assert client.get("/docs").status_code == 200
    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    assert {"/", "/buildings", "/forecast", "/metrics", "/recommendations"}.issubset(paths)

    cors_resp = client.get("/buildings", headers={"Origin": "http://localhost:8501"})
    assert cors_resp.status_code == 200
    assert cors_resp.headers.get("access-control-allow-origin") in {"http://localhost:8501", "*"}


def test_rejects_unverified_corrupted_missing_or_inconsistent_outputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clean_path = tmp_path / "clean.csv"
    forecast_path = tmp_path / "forecast.csv"
    metrics_path = tmp_path / "metrics.json"
    source_path = tmp_path / "source.json"

    clean_path.write_text(
        "timestamp,building_id,kwh,temp_c\n2017-12-31T23:00:00,B1,100.0,15.0\n",
        encoding="utf-8",
    )
    forecast_path.write_text(
        "timestamp,building_id,actual_kwh,predicted_kwh\n2018-01-01T00:00:00,B1,,105.0\n",
        encoding="utf-8",
    )
    metrics_path.write_text(json.dumps({"mape": 9.0, "baseline_mape": 12.0}), encoding="utf-8")

    def _write_source(**overrides: object) -> None:
        payload = {
            "mode": "real",
            "training_status": "completed",
            "metrics_verified": True,
            "building_ids": ["B1"],
            "forecast_origin": "2017-12-31T23:00:00",
            "run_id": "run-1",
            "output_sha256": {
                "clean.csv": hashlib.sha256(clean_path.read_bytes()).hexdigest(),
                "forecast.csv": hashlib.sha256(forecast_path.read_bytes()).hexdigest(),
                "metrics.json": hashlib.sha256(metrics_path.read_bytes()).hexdigest(),
            },
        }
        payload.update(overrides)
        source_path.write_text(json.dumps(payload), encoding="utf-8")

    monkeypatch.setattr(api_main, "CLEAN_CSV_PATH", clean_path)
    monkeypatch.setattr(api_main, "FORECAST_CSV_PATH", forecast_path)
    monkeypatch.setattr(api_main, "METRICS_JSON_PATH", metrics_path)
    monkeypatch.setattr(api_main, "SOURCE_JSON_PATH", source_path)
    monkeypatch.setattr(recommend_config, "CLEAN_CSV_PATH", clean_path)
    monkeypatch.setattr(recommend_config, "FORECAST_CSV_PATH", forecast_path)

    # 1. Unverified source -> 503 across all data endpoints
    _write_source(metrics_verified=False, training_status="failed")
    for path, params in [
        ("/buildings", None),
        ("/metrics", None),
        ("/forecast", {"building_id": "B1"}),
        ("/recommendations", {"building_id": "B1"}),
    ]:
        resp = client.get(path, params=params)
        assert resp.status_code == 503, (path, resp.text)

    # 2. Checksum mismatch -> 500
    _write_source()
    forecast_path.write_text(
        "timestamp,building_id,actual_kwh,predicted_kwh\n2018-01-01T00:00:00,B1,,999.0\n",
        encoding="utf-8",
    )
    assert client.get("/forecast", params={"building_id": "B1"}).status_code == 500

    # 3. Missing forecast.csv while source.json exists -> 500 (never silently sample)
    forecast_path.unlink()
    assert client.get("/forecast", params={"building_id": "B1"}).status_code == 500

    # 4. Non-finite predicted_kwh -> 500
    forecast_path.write_text(
        "timestamp,building_id,actual_kwh,predicted_kwh\n2018-01-01T00:00:00,B1,,inf\n",
        encoding="utf-8",
    )
    _write_source()
    assert client.get("/forecast", params={"building_id": "B1"}).status_code == 500


def test_recommendation_peak_rule_filters_to_future_horizon_and_handles_clean_gaps(
    tmp_path: Path,
) -> None:
    clean_csv = tmp_path / "clean.csv"
    forecast_csv = tmp_path / "forecast.csv"
    source_json = tmp_path / "source.json"

    pd.DataFrame(
        [
            {"timestamp": "2017-12-30T10:00:00", "building_id": "B1", "kwh": 20.0, "temp_c": 10.0},
            {"timestamp": "2017-12-30T11:00:00", "building_id": "B1", "kwh": None, "temp_c": None},
            {"timestamp": "2017-12-31T10:00:00", "building_id": "B1", "kwh": 20.0, "temp_c": 11.0},
        ]
    ).to_csv(clean_csv, index=False)

    # Past test row has extreme prediction (90.0), future row is normal (22.0) -> must NOT fire peak rule
    pd.DataFrame(
        [
            {"timestamp": "2017-12-31T14:00:00", "building_id": "B1", "actual_kwh": 20.0, "predicted_kwh": 90.0},
            {"timestamp": "2018-01-01T14:00:00", "building_id": "B1", "actual_kwh": None, "predicted_kwh": 22.0},
        ]
    ).to_csv(forecast_csv, index=False)
    source_json.write_text(json.dumps({"forecast_origin": "2017-12-31T23:00:00"}), encoding="utf-8")

    recs = generate_recommendations("B1", clean_csv, forecast_csv)
    assert all("Peak" not in r["title"] for r in recs)
