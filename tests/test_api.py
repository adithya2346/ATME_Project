"""API endpoint tests for ENERGIX AI."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api import main as api_main
from recommend import config as recommend_config

client = TestClient(api_main.app, raise_server_exceptions=False)


def _normal_clean_rows(building_id: str = "B1") -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for day in range(7, 12):
        for hour, kwh in [(2, 8.0), (3, 8.5), (10, 30.0), (14, 31.0), (16, 29.0)]:
            rows.append(
                {
                    "timestamp": f"2026-12-{day:02d}T{hour:02d}:00:00",
                    "building_id": building_id,
                    "kwh": kwh,
                    "temp_c": 26.0,
                }
            )
    for day in (12, 13):
        for hour, kwh in [(10, 10.0), (14, 10.5)]:
            rows.append(
                {
                    "timestamp": f"2026-12-{day:02d}T{hour:02d}:00:00",
                    "building_id": building_id,
                    "kwh": kwh,
                    "temp_c": 25.0,
                }
            )
    return rows


def test_existing_endpoints_work(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # GET /
    r_root = client.get("/")
    assert r_root.status_code == 200
    assert r_root.json() == {
        "project": "ENERGIX AI",
        "role": "API + Recommendations",
        "status": "running",
    }

    # GET /buildings (explicitly opt into sample mode when Member 1 files are absent)
    monkeypatch.setattr(api_main, "ALLOW_SAMPLE_MODE", True)
    monkeypatch.setattr(api_main, "SOURCE_JSON_PATH", tmp_path / "missing_source.json")
    monkeypatch.setattr(api_main, "FORECAST_CSV_PATH", tmp_path / "missing_forecast.csv")
    monkeypatch.setattr(recommend_config, "CLEAN_CSV_PATH", tmp_path / "missing_clean.csv")
    monkeypatch.setattr(api_main, "CLEAN_CSV_PATH", tmp_path / "missing_clean.csv")
    monkeypatch.setattr(api_main, "METRICS_JSON_PATH", tmp_path / "missing_metrics.json")
    r_bld = client.get("/buildings")
    assert r_bld.status_code == 200
    assert r_bld.json() == {"buildings": ["B1", "B2", "B3", "B4", "B5"], "data_source": "sample"}
    assert r_bld.headers["x-data-mode"] == "sample"
    assert r_bld.headers["x-metrics-verified"] == "false"

    # GET /forecast (missing CSV falls back to sample only when ALLOW_SAMPLE_MODE is enabled)
    r_fc = client.get("/forecast?building_id=B1")
    assert r_fc.status_code == 200
    assert len(r_fc.json()) > 0
    assert r_fc.headers["x-data-mode"] == "sample"
    assert r_fc.headers["x-metrics-verified"] == "false"

    # GET /metrics with temp metrics.json & source.json
    metrics_file = tmp_path / "metrics.json"
    metrics_file.write_text(json.dumps({"mape": 8.5, "baseline_mape": 15.2}), encoding="utf-8")
    source_file = tmp_path / "source.json"
    source_file.write_text(
        json.dumps({"metrics_verified": True, "mode": "real", "training_status": "completed"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(api_main, "METRICS_JSON_PATH", metrics_file)
    monkeypatch.setattr(api_main, "SOURCE_JSON_PATH", source_file)
    r_met = client.get("/metrics")
    assert r_met.status_code == 200
    assert r_met.json() == {"mape": 8.5, "baseline_mape": 15.2}


def test_buildings_real_dataset_and_sample_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clean_csv = tmp_path / "clean.csv"
    pd.DataFrame(
        _normal_clean_rows("Hog_education_Casandra") + _normal_clean_rows("Hog_education_Donnie")
    ).to_csv(clean_csv, index=False)
    forecast_csv = tmp_path / "forecast.csv"
    pd.DataFrame(
        [
            {
                "timestamp": "2018-01-01T00:00:00",
                "building_id": "Hog_education_Jewel",
                "actual_kwh": None,
                "predicted_kwh": 100.0,
            }
        ]
    ).to_csv(forecast_csv, index=False)
    source_file = tmp_path / "source.json"
    source_file.write_text(
        json.dumps({"metrics_verified": True, "mode": "real", "training_status": "completed"}),
        encoding="utf-8",
    )

    monkeypatch.setattr(recommend_config, "CLEAN_CSV_PATH", clean_csv)
    monkeypatch.setattr(api_main, "FORECAST_CSV_PATH", forecast_csv)
    monkeypatch.setattr(api_main, "SOURCE_JSON_PATH", source_file)

    r_real = client.get("/buildings")
    assert r_real.status_code == 200
    assert r_real.json() == {
        "buildings": [
            "Hog_education_Casandra",
            "Hog_education_Donnie",
            "Hog_education_Jewel",
        ],
        "data_source": "real",
    }

    # Missing source & CSVs -> explicit sample fallback only when ALLOW_SAMPLE_MODE is True
    monkeypatch.setattr(api_main, "ALLOW_SAMPLE_MODE", True)
    monkeypatch.setattr(recommend_config, "CLEAN_CSV_PATH", tmp_path / "absent_clean.csv")
    monkeypatch.setattr(api_main, "CLEAN_CSV_PATH", tmp_path / "absent_clean.csv")
    monkeypatch.setattr(api_main, "FORECAST_CSV_PATH", tmp_path / "absent_forecast.csv")
    monkeypatch.setattr(api_main, "SOURCE_JSON_PATH", tmp_path / "absent_source.json")
    r_sample = client.get("/buildings")
    assert r_sample.status_code == 200
    assert r_sample.json() == {
        "buildings": ["B1", "B2", "B3", "B4", "B5"],
        "data_source": "sample",
    }


def test_recommendations_valid_building_returns_four_key_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = _normal_clean_rows("B1")
    for row in rows:
        hour = int(str(row["timestamp"]).split("T")[1].split(":")[0])
        if hour <= 5 or hour >= 22:
            row["kwh"] = 28.0  # trigger night-time waste

    clean_csv = tmp_path / "clean.csv"
    pd.DataFrame(rows).to_csv(clean_csv, index=False)
    forecast_csv = tmp_path / "forecast.csv"
    pd.DataFrame(
        [
            {
                "timestamp": "2026-12-14T14:00:00",
                "building_id": "B1",
                "actual_kwh": None,
                "predicted_kwh": 75.0,
            }
        ]
    ).to_csv(forecast_csv, index=False)

    monkeypatch.setattr(recommend_config, "CLEAN_CSV_PATH", clean_csv)
    monkeypatch.setattr(recommend_config, "FORECAST_CSV_PATH", forecast_csv)

    resp = client.get("/recommendations?building_id=B1")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list) and len(data) >= 1
    for item in data:
        assert set(item.keys()) == {"title", "reason", "saving_kwh", "saving_inr"}
        assert isinstance(item["saving_kwh"], (int, float))
        assert isinstance(item["saving_inr"], (int, float))
        assert math.isfinite(item["saving_kwh"]) and item["saving_kwh"] >= 0.0
        assert math.isfinite(item["saving_inr"]) and item["saving_inr"] >= 0.0


def test_recommendations_unknown_building_returns_404(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clean_csv = tmp_path / "clean.csv"
    pd.DataFrame(_normal_clean_rows("B1")).to_csv(clean_csv, index=False)
    monkeypatch.setattr(recommend_config, "CLEAN_CSV_PATH", clean_csv)
    monkeypatch.setattr(recommend_config, "FORECAST_CSV_PATH", tmp_path / "missing_forecast.csv")

    resp = client.get("/recommendations?building_id=UNKNOWN")
    assert resp.status_code == 404
    assert "not found" in resp.json()["detail"].lower()


@pytest.mark.parametrize("bad_id", ["", "   ", "B1;DROP", "B1/../../etc"])
def test_recommendations_invalid_building_id_returns_400(bad_id: str) -> None:
    resp = client.get("/recommendations", params={"building_id": bad_id})
    assert resp.status_code == 400
    assert "building_id" in resp.json()["detail"].lower()


def test_recommendations_missing_forecast_and_empty_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clean_csv = tmp_path / "clean.csv"
    pd.DataFrame(_normal_clean_rows("B1")).to_csv(clean_csv, index=False)
    monkeypatch.setattr(recommend_config, "CLEAN_CSV_PATH", clean_csv)
    monkeypatch.setattr(recommend_config, "FORECAST_CSV_PATH", tmp_path / "missing_forecast.csv")

    resp = client.get("/recommendations?building_id=B1")
    assert resp.status_code == 200
    assert resp.json() == []


def test_recommendations_malformed_csv_returns_500_without_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad_csv = tmp_path / "bad_clean.csv"
    bad_csv.write_text("timestamp,building_id\n2026-12-14T10:00:00,B1\n", encoding="utf-8")
    monkeypatch.setattr(recommend_config, "CLEAN_CSV_PATH", bad_csv)
    monkeypatch.setattr(recommend_config, "FORECAST_CSV_PATH", tmp_path / "missing_forecast.csv")

    resp = client.get("/recommendations?building_id=B1")
    assert resp.status_code == 500
    detail = resp.json()["detail"]
    assert "missing required columns" in detail.lower()
    assert "Traceback" not in detail
