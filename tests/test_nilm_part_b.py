"""Phase B1-B6 Tests: High-frequency NILM unit safety, causality, conservation, and PostgreSQL/API contracts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
import uuid

from fastapi.testclient import TestClient
import numpy as np
import pandas as pd
import pytest

from api.main import app
from db.session import build_engine, check_postgres_ready, get_database_url
from nilm.datasets import NILM_REGISTRY_PATH
from nilm.estimation import DomainApplicabilityError, check_nilm_eligibility, run_nilm_disaggregation
from nilm.models import EVAL_REPORT_PATH, conserve_energy_predictions
from nilm.personalization import evaluate_circuit_calibration_gate, validate_appliance_registration
from nilm.preprocessing import (
    InsufficientResolutionError,
    build_causal_sequence_windows,
    chronological_nilm_split,
    normalize_high_freq_series,
)


def _postgres_is_up() -> bool:
    ok, _ = check_postgres_ready(build_engine(get_database_url()))
    return ok


def test_nilm_registry_honestly_reports_verified_and_blocked_sources() -> None:
    assert NILM_REGISTRY_PATH.exists()
    reg = json.loads(NILM_REGISTRY_PATH.read_text(encoding="utf-8"))
    verified_ids = {d["dataset_id"] for d in reg["verified_datasets"]}
    blocked_ids = {d["dataset_id"] for d in reg["blocked_datasets"]}
    assert "uci_household_power_nilm" in verified_ids
    assert {"uk_dale", "redd"}.issubset(blocked_ids)
    for b in reg["blocked_datasets"]:
        assert b["status"] == "BLOCKED"


def test_nilm_unit_normalization_and_hourly_rejection() -> None:
    ts = pd.date_range("2026-06-01T00:00:00Z", periods=10, freq="1min")
    df_kw = pd.DataFrame({"timestamp_utc": ts, "value": [1.5] * 10})
    norm = normalize_high_freq_series(df_kw, unit="kW", expected_interval_seconds=60)
    assert np.allclose(norm["aggregate_w"].to_numpy(), 1500.0)
    assert np.allclose(norm["energy_kwh"].to_numpy(), 1.5 / 60.0)

    with pytest.raises(InsufficientResolutionError, match="INSUFFICIENT_RESOLUTION"):
        normalize_high_freq_series(df_kw, unit="kW", expected_interval_seconds=3600)


def test_chronological_nilm_split_has_gap_and_strictly_causal_windows() -> None:
    ts = pd.date_range("2026-06-01T00:00:00Z", periods=2000, freq="1min")
    df = pd.DataFrame(
        {
            "timestamp_utc": ts,
            "aggregate_w": np.arange(2000, dtype=float) * 10.0,
            "kitchen_submeter_w": np.zeros(2000),
            "laundry_submeter_w": np.zeros(2000),
            "hvac_water_heater_w": np.zeros(2000),
            "is_valid": np.ones(2000, dtype=bool),
        }
    )
    split = chronological_nilm_split(df, window_size=60)
    assert split.train_df["timestamp_utc"].iloc[-1] < split.val_df["timestamp_utc"].iloc[0]
    assert split.val_df["timestamp_utc"].iloc[-1] < split.test_df["timestamp_utc"].iloc[0]

    gap_tv = (split.val_df["timestamp_utc"].iloc[0] - split.train_df["timestamp_utc"].iloc[-1]).total_seconds() / 60.0
    assert gap_tv >= 120.0

    # Mutate future values after index 80 and confirm causal window at t=80 is bit-identical
    x_before, _ = build_causal_sequence_windows(df, np.array([80]), 60, 1000.0, 500.0)
    df_mut = df.copy()
    df_mut.loc[81:, "aggregate_w"] = 999999.0
    x_after, _ = build_causal_sequence_windows(df_mut, np.array([80]), 60, 1000.0, 500.0)
    assert np.allclose(x_before, x_after)


def test_energy_conservation_and_residual_computation() -> None:
    raw_pred = np.array([[-50.0, 400.0, 800.0], [100.0, 200.0, 100.0]])
    agg = np.array([600.0, 1000.0])
    conserved = conserve_energy_predictions(raw_pred, agg)
    assert np.all(conserved >= 0.0)
    assert np.all(conserved.sum(axis=1) <= agg + 1e-9)
    # Row 0 scaled proportionally from [0, 400, 800] (sum=1200) -> [0, 200, 400] (sum=600)
    assert np.allclose(conserved[0], [0.0, 200.0, 400.0])


def test_nilm_evaluation_artifact_and_domain_guards() -> None:
    assert EVAL_REPORT_PATH.exists()
    rep = json.loads(EVAL_REPORT_PATH.read_text(encoding="utf-8"))
    cnn = rep["test_metrics"]["seq2point_cnn"]
    base = rep["test_metrics"]["empirical_baseline"]
    assert cnn["conservation_violations"] == 0
    assert cnn["macro_mae_w"] < base["macro_mae_w"]
    assert 0.0 <= cnn["unallocated_residual_share"] <= 1.0

    # Domain and resolution guards
    assert check_nilm_eligibility("residential", 60)["eligible"] is True
    assert check_nilm_eligibility("industrial", 60)["status_code"] == "DOMAIN_INCOMPATIBLE"
    assert check_nilm_eligibility("residential", 3600)["status_code"] == "INSUFFICIENT_RESOLUTION"

    ts = pd.date_range("2026-06-01T00:00:00Z", periods=90, freq="1min")
    sample_df = pd.DataFrame({"timestamp_utc": ts, "value": [1200.0 + 400.0 * np.sin(i / 5) for i in range(90)]})

    with pytest.raises(InsufficientResolutionError):
        run_nilm_disaggregation(sample_df, building_domain="residential", sampling_interval_seconds=3600)
    with pytest.raises(DomainApplicabilityError):
        run_nilm_disaggregation(sample_df, building_domain="industrial", sampling_interval_seconds=60)

    out = run_nilm_disaggregation(sample_df, building_domain="residential", sampling_interval_seconds=60)
    assert out["energy_conservation_verified"] is True
    assert out["is_measured"] is False
    assert out["points_analyzed"] == 31  # 90 - 60 + 1 valid causal points


def test_appliance_personalization_validation_and_calibration_gate() -> None:
    with pytest.raises(ValueError):
        validate_appliance_registration("hvac_water_heater", "industrial", rated_power_w=2000.0)
    meta = validate_appliance_registration("kitchen_submeter", "residential", rated_power_w=1800.0)
    assert meta["nilm_supported"] is True

    y_true = np.full(40, 500.0)
    base = np.full(40, 620.0)
    better = np.full(40, 520.0)
    worse = np.full(40, 700.0)
    assert evaluate_circuit_calibration_gate(base, better, y_true)["promoted"] is True
    assert evaluate_circuit_calibration_gate(base, worse, y_true)["promoted"] is False


@pytest.mark.skipif(not _postgres_is_up(), reason="Live PostgreSQL container is required for Part B API tests")
def test_nilm_postgres_api_end_to_end() -> None:
    os.environ["ENERGIX_DATABASE_URL"] = get_database_url()
    client = TestClient(app)

    tag = uuid.uuid4().hex[:8]
    reg_a = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"nilm_a_{tag}@example.com",
            "password": "StrongPassword123!",
            "full_name": "NILM Tester A",
            "organization_name": f"NILM Org A {tag}",
        },
    )
    assert reg_a.status_code == 200
    token_a = reg_a.json()["access_token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    reg_b = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"nilm_b_{tag}@example.com",
            "password": "StrongPassword123!",
            "full_name": "NILM Tester B",
            "organization_name": f"NILM Org B {tag}",
        },
    )
    assert reg_b.status_code == 200
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    # 1. Create a 1-min residential home + 60s meter & an hourly education building
    res_id = f"NILM_HOME_{tag}"
    edu_id = f"NILM_EDU_{tag}"
    assert client.post(
        "/api/v1/buildings",
        headers=headers_a,
        json={
            "building_id": res_id,
            "display_name": "1-Min Smart Home",
            "building_category": "Residential",
            "timezone": "UTC",
        },
    ).status_code == 200
    assert client.post(
        "/api/v1/meters",
        headers=headers_a,
        json={
            "meter_id": f"MTR_1M_{tag}",
            "building_id": res_id,
            "meter_name": "1-Min Smart Meter",
            "sampling_interval_seconds": 60,
            "unit": "W",
        },
    ).status_code == 200
    assert client.post(
        "/api/v1/buildings",
        headers=headers_a,
        json={
            "building_id": edu_id,
            "display_name": "Hourly Campus Hall",
            "building_category": "Education",
            "timezone": "UTC",
        },
    ).status_code == 200

    assert client.get(f"/api/v1/nilm/eligibility/{res_id}", headers=headers_a).json()["eligible"] is True

    # Hourly building eligibility must report INSUFFICIENT_RESOLUTION
    elig_edu = client.get(f"/api/v1/nilm/eligibility/{edu_id}", headers=headers_a)
    assert elig_edu.status_code == 200
    assert elig_edu.json()["eligible"] is False
    assert elig_edu.json()["status_code"] == "INSUFFICIENT_RESOLUTION"

    # Attempt inference on hourly building -> explicit 422
    t0 = datetime(2026, 6, 1, 0, 0, tzinfo=timezone.utc)
    pts = [
        {"timestamp_utc": (t0 + timedelta(minutes=i)).isoformat(), "value": 950.0 + (i % 15) * 80.0}
        for i in range(90)
    ]
    bad_inf = client.post(
        "/api/v1/nilm/inference",
        headers=headers_a,
        json={"building_id": edu_id, "unit": "W", "readings": pts},
    )
    assert bad_inf.status_code == 422
    assert "INSUFFICIENT_RESOLUTION" in bad_inf.json()["detail"]

    # Register confirmed appliance on residential building
    app_resp = client.post(
        "/api/v1/appliances",
        headers=headers_a,
        json={
            "building_id": res_id,
            "appliance_type_code": "hvac_water_heater",
            "name": "Geyser & Split AC",
            "rated_power_w": 2200.0,
        },
    )
    assert app_resp.status_code == 201
    app_id = app_resp.json()["id"]

    # Cross-org isolation on appliance detail -> 403
    assert client.get(f"/api/v1/appliances/{app_id}", headers=headers_b).status_code == 403

    # Run genuine 1-min NILM inference on residential building -> persists to PostgreSQL
    inf = client.post(
        "/api/v1/nilm/inference",
        headers=headers_a,
        json={"building_id": res_id, "unit": "W", "sampling_interval_seconds": 60, "readings": pts},
    )
    assert inf.status_code == 201
    body = inf.json()
    assert body["energy_conservation_verified"] is True
    assert body["is_measured"] is False
    assert body["prediction_count"] == 31 * 3

    latest = client.get(f"/api/v1/nilm/latest/{res_id}", headers=headers_a)
    assert latest.status_code == 200
    assert latest.json()["has_nilm_run"] is True
    assert latest.json()["is_measured"] is False
    assert len(latest.json()["summary_by_circuit"]) == 3

    cons = client.get(f"/api/v1/appliances/{app_id}/consumption", headers=headers_a)
    assert cons.status_code == 200
    assert cons.json()["is_measured"] is False
    assert len(cons.json()["series"]) == 31

    metrics_resp = client.get("/api/v1/nilm/metrics", headers=headers_a)
    assert metrics_resp.status_code == 200
    assert metrics_resp.json()["test_metrics"]["seq2point_cnn"]["conservation_violations"] == 0
