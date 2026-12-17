"""Tests for v4 XGBoost global comparison, cold-start lag-free inference, Ridge personalization, and classifier."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from api.main import app
from universal.forecasting import (
    COLDSTART_MODEL_PATH,
    UNIVERSAL_XGB_PATH,
    V4_COMPARISON_PATH,
    UniversalForecaster,
)
from universal.personalization import personalize_and_evaluate_building, rollback_personalized_model

client = TestClient(app)


def _make_hourly_series(hours: int, *, start: datetime = datetime(2026, 1, 1, tzinfo=timezone.utc), seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    ts = [start + timedelta(hours=i) for i in range(hours)]
    # Clear strong daily harmonic pattern + slight weekday lift so Ridge / LightGBM candidates can fit cleanly
    hours_arr = np.array([t.hour for t in ts], dtype=float)
    base = 42.0 + 18.0 * np.sin(2.0 * np.pi * (hours_arr - 8.0) / 24.0) + rng.normal(0.0, 0.8, size=hours)
    return pd.DataFrame(
        {
            "building_id": "test_bld",
            "timestamp_utc": [t.strftime("%Y-%m-%dT%H:%M:%SZ") for t in ts],
            "timezone": "UTC",
            "energy_kwh": np.maximum(5.0, np.round(base, 3)),
        }
    )


def test_v4_benchmark_and_xgboost_coldstart_artifacts_valid() -> None:
    assert UNIVERSAL_XGB_PATH.exists()
    assert COLDSTART_MODEL_PATH.exists()
    assert V4_COMPARISON_PATH.exists()

    cmp_data = json.loads(V4_COMPARISON_PATH.read_text(encoding="utf-8"))
    assert cmp_data["seen_buildings_holdout"]["universal_xgboost"]["wape"] < 15.0
    assert cmp_data["unseen_buildings_holdout"]["universal_xgboost"]["wape"] < 15.0
    assert cmp_data["single_building_vs_global"]["buildings_compared"] >= 10
    assert cmp_data["cold_start_unseen_evaluation"]["unseen_with_area_and_calendar"]["rows"] > 0

    fc = UniversalForecaster()
    hist = _make_hourly_series(240)
    targets = [(datetime(2026, 1, 11, tzinfo=timezone.utc) + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in range(24)]

    xgb_pred = fc.predict_next_24h(hist, target_timestamps_utc=targets, building_category="Commercial", model_family="xgboost")
    assert len(xgb_pred) == 24
    assert (xgb_pred["method"] == "universal_xgboost").all()
    assert np.isfinite(xgb_pred["predicted_kwh"]).all() and (xgb_pred["predicted_kwh"] >= 0).all()

    cs_pred = fc.predict_cold_start_24h(target_timestamps_utc=targets, building_category="Commercial", floor_area_m2=2500.0)
    assert len(cs_pred) == 24
    # Task 8: cold-start serving switched from lag-free ML prior (WAPE 87.55/95.92) to domain median baseline (WAPE 80.37)
    assert (cs_pred["method"] == "domain_median_baseline").all()
    assert np.isfinite(cs_pred["predicted_kwh"]).all() and (cs_pred["predicted_kwh"] > 0).all()


def test_personalization_compares_ridge_calibration_and_rolls_back(tmp_path: Path) -> None:
    hist = _make_hourly_series(800)
    res = personalize_and_evaluate_building(
        building_id="ridge_test_bld",
        history_df=hist,
        building_category="Commercial",
        artifacts_dir=tmp_path,
    )
    assert "candidate_metrics" in res
    assert set(res["candidate_metrics"]) == {"local_lgbm", "blend_with_global", "ridge_calibration"}
    assert res["global_metrics"]["mae"] is not None
    assert res["personalized_metrics"]["mae"] is not None
    if res["promoted"]:
        rb = rollback_personalized_model("ridge_test_bld", artifacts_dir=tmp_path)
        assert rb["rolled_back"] is True


def test_api_v1_xgboost_routing_and_models_comparison() -> None:
    tag = uuid.uuid4().hex[:8]
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"xgb-{tag}@energix.test",
            "password": "TestPassword!123",
            "full_name": "Model Verifier",
            "organization_name": f"XGB Org {tag}",
        },
    )
    assert reg.status_code == 200
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    bid = f"XGB_Bld_{tag}"
    b_res = client.post(
        "/api/v1/buildings",
        headers=headers,
        json={"building_id": bid, "display_name": "XGB Test Building", "building_category": "Commercial", "timezone": "UTC"},
    )
    assert b_res.status_code == 200

    # Ingest 220 hours so building is GLOBAL_ELIGIBLE (Level 2)
    series = _make_hourly_series(220)
    readings = [
        {"timestamp": r["timestamp_utc"], "value": float(r["energy_kwh"]), "unit": "kwh", "interval_duration_seconds": 3600}
        for r in series.to_dict(orient="records")
    ]
    ing = client.post("/api/v1/readings", headers=headers, json={"building_id": bid, "readings": readings})
    assert ing.status_code == 200, ing.text

    fc = client.post(
        "/api/v1/forecast/generate",
        headers=headers,
        json={"building_id": bid, "mode": "live", "model_family": "xgboost"},
    )
    assert fc.status_code == 200, fc.text
    fc_data = fc.json()
    assert fc_data["model_id"] == "universal_xgboost_v4"
    assert len(fc_data["points"]) == 24
    assert all(p["method"] == "universal_xgboost" for p in fc_data["points"])

    cmp_resp = client.get("/api/v1/models/comparison", headers=headers)
    assert cmp_resp.status_code == 200
    cmp_body = cmp_resp.json()
    assert cmp_body["v4_comparison"]["seen_buildings_holdout"]["universal_xgboost"]["wape"] < 15.0
    assert "xgboost" in cmp_body["classification_report"]["models"]
