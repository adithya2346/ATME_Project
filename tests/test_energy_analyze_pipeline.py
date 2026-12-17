"""Phase 9 end-to-end tests for sequential XGBoost -> NILM -> Recommendations Energy Intelligence workflow."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.main import app
from nilm.datasets import UCI_HOUSEHOLD_1MIN_CSV_GZ
from universal.energy_pipeline import execute_sequential_energy_analysis, preprocess_uploaded_csv

client = TestClient(app)


def _auth_headers(suffix: str = "") -> dict[str, str]:
    tag = f"{uuid.uuid4().hex[:8]}{suffix}"
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"ai-eng-{tag}@energix.test",
            "password": "TestPassword!123",
            "full_name": "Energy Lead",
            "organization_name": f"Energy Org {tag}",
        },
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _form_fields(building_type: str = "House", budget: float = 4000.0) -> dict[str, str]:
    return {
        "full_name": "Deekshith G",
        "email": "deekshith@energix.test",
        "building_type": building_type,
        "occupants": "4",
        "area_sqft": "1400",
        "location": "Bengaluru, IN",
        "tariff_inr_per_kwh": "8.0",
        "monthly_budget_inr": str(budget),
    }


def _hourly_csv_bytes(hours: int = 192, include_gap: bool = False) -> bytes:
    start = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    lines = ["timestamp,kwh,temp_c"]
    for h in range(hours):
        ts = (start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
        if include_gap and h == 5:
            lines.append(f"{ts},,24.0")
        else:
            # High overnight draw to trigger Recommendation Rule A cleanly too
            kwh = 2.6 if (h % 24 >= 22 or h % 24 <= 5) else 2.2 + ((h % 12) * 0.15)
            lines.append(f"{ts},{kwh:.3f},24.5")
    return ("\n".join(lines) + "\n").encode("utf-8")


def test_case_1_to_6_csv_validation_edge_cases() -> None:
    headers = _auth_headers()
    fields = _form_fields()

    # 2. Invalid non-CSV extension -> 400
    bad_ext = client.post(
        "/api/v1/energy/analyze",
        headers=headers,
        data=fields,
        files={"file": ("meter.txt", b"timestamp,kwh\n2026-01-01T00:00:00Z,1.0\n", "text/plain")},
    )
    assert bad_ext.status_code == 400

    # 3. Missing required columns -> 400
    missing_col = client.post(
        "/api/v1/energy/analyze",
        headers=headers,
        data=fields,
        files={"file": ("bad_cols.csv", b"timestamp,voltage\n2026-01-01T00:00:00Z,230\n2026-01-01T01:00:00Z,231\n", "text/csv")},
    )
    assert missing_col.status_code == 400
    assert "consumption column" in missing_col.json()["detail"].lower()

    # 4. Too many missing values (>50% NaN) -> 400
    mostly_nan = client.post(
        "/api/v1/energy/analyze",
        headers=headers,
        data=fields,
        files={
            "file": (
                "mostly_nan.csv",
                b"timestamp,kwh\n2026-01-01T00:00:00Z,\n2026-01-01T01:00:00Z,\n2026-01-01T02:00:00Z,1.5\n",
                "text/csv",
            )
        },
    )
    assert mostly_nan.status_code == 400

    # 5. Empty CSV (0 bytes and headers-only) -> 400
    empty_zero = client.post(
        "/api/v1/energy/analyze",
        headers=headers,
        data=fields,
        files={"file": ("empty.csv", b"", "text/csv")},
    )
    assert empty_zero.status_code == 400
    headers_only = client.post(
        "/api/v1/energy/analyze",
        headers=headers,
        data=fields,
        files={"file": ("headers.csv", b"timestamp,kwh\n", "text/csv")},
    )
    assert headers_only.status_code == 400

    # 6. Oversized CSV (>5 MB) -> 413
    oversized = b"timestamp,kwh\n" + (b"2026-01-01T00:00:00Z,1.500\n" * 240_000)
    assert len(oversized) > 5 * 1024 * 1024
    too_big = client.post(
        "/api/v1/energy/analyze",
        headers=headers,
        data=fields,
        files={"file": ("huge.csv", oversized, "text/csv")},
    )
    assert too_big.status_code == 413

    # Valid large CSV (5,000 hourly rows, ~130 KB) + 1 missing short gap succeeds cleanly
    prep = preprocess_uploaded_csv(
        _hourly_csv_bytes(hours=5000, include_gap=True),
        filename="large_5k.csv",
        building_type="House",
        area_sqft=1400.0,
    )
    assert prep.raw_rows == 5000
    assert prep.imputed_intervals == 1
    assert len(prep.hourly_df) == 5000


def test_case_7_8_9_sequential_order_and_failure_isolation() -> None:
    raw = _hourly_csv_bytes(hours=48)
    details = {
        "full_name": "Order Tester",
        "email": "order@energix.test",
        "building_type": "House",
        "occupants": 3,
        "area_sqft": 1200.0,
        "location": "Bengaluru",
        "tariff_inr_per_kwh": 8.0,
        "monthly_budget_inr": 3000.0,
    }

    # Verify strict execution order 1 -> 2 -> 3
    call_order: list[str] = []

    def _ok_fc(*_a: Any, **_kw: Any) -> dict[str, Any]:
        call_order.append("step1_forecast")
        return {
            "model_used": "universal_xgboost",
            "history_hours_used": 48,
            "seven_day_supported": False,
            "seven_day_note": "requires 168h",
            "next_24h_total_kwh": 50.0,
            "next_7d_total_kwh": None,
            "expected_24h_bill_inr": 400.0,
            "expected_monthly_kwh": 1500.0,
            "expected_monthly_bill_inr": 12000.0,
            "trend": "stable",
            "trend_delta_pct": 0.0,
            "peak_period": {"timestamp_utc": "2026-01-03T18:00:00Z", "predicted_kwh": 3.0},
            "hourly_forecast": [{"timestamp_utc": "2026-01-03T00:00:00Z", "predicted_kwh": 2.0, "baseline_week_kwh": None, "method": "universal_xgboost"}],
            "daily_forecast": [],
            "historical_vs_forecast": [],
        }

    def _ok_nilm(*_a: Any, **_kw: Any) -> dict[str, Any]:
        call_order.append("step2_nilm")
        return {"eligible": False, "status_code": "INSUFFICIENT_RESOLUTION", "summary_by_circuit": [], "events": [], "recommendations": [], "aggregate_energy_kwh": 0.0, "disaggregated_energy_kwh": 0.0, "unallocated_residual_kwh": 0.0}

    def _ok_rec(*_a: Any, **_kw: Any) -> dict[str, Any]:
        call_order.append("step3_recommend")
        return {
            "recommendations": [],
            "high_consumption_warnings": [],
            "potential_monthly_saving_kwh": 0.0,
            "potential_monthly_saving_inr": 0.0,
            "potential_reduction_pct": 0.0,
            "budget_status": "over_budget",
            "budget_variance_inr": 9000.0,
            "per_occupant_daily_kwh": 16.67,
            "per_sqft_monthly_kwh": 1.25,
            "highest_consuming_segment": "Peak",
            "disclaimer": "Test",
        }

    execute_sequential_energy_analysis(
        raw,
        filename="seq.csv",
        user_details=details,
        forecast_fn=_ok_fc,
        nilm_fn=_ok_nilm,
        recommend_fn=_ok_rec,
    )
    assert call_order == ["step1_forecast", "step2_nilm", "step3_recommend"]

    # Case 7: Model 1 (Forecasting) failure halts Steps 2 & 3
    events_7: dict[str, str] = {}
    downstream_called = []
    with pytest.raises(RuntimeError, match="Step 1 \\(Forecasting\\) failed"):
        execute_sequential_energy_analysis(
            raw,
            filename="f1.csv",
            user_details=details,
            on_step_update=lambda s, st, *_r: events_7.__setitem__(s, st),
            forecast_fn=lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("xgb boom")),
            nilm_fn=lambda *_a, **_kw: downstream_called.append("nilm"),
            recommend_fn=lambda *_a, **_kw: downstream_called.append("rec"),
        )
    assert events_7 == {"forecasting": "failed"}
    assert downstream_called == []

    # Case 8: Model 2 (NILM) failure halts Step 3
    events_8: dict[str, str] = {}
    downstream_8 = []
    with pytest.raises(RuntimeError, match="Step 2 \\(NILM\\) failed"):
        execute_sequential_energy_analysis(
            raw,
            filename="f2.csv",
            user_details=details,
            on_step_update=lambda s, st, *_r: events_8.__setitem__(s, st),
            forecast_fn=_ok_fc,
            nilm_fn=lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("cnn boom")),
            recommend_fn=lambda *_a, **_kw: downstream_8.append("rec"),
        )
    assert events_8 == {"forecasting": "completed", "nilm": "failed"}
    assert downstream_8 == []

    # Case 9: Model 3 (Recommendations) failure leaves Steps 1 & 2 completed
    events_9: dict[str, str] = {}
    with pytest.raises(RuntimeError, match="Step 3 \\(Recommendations\\) failed"):
        execute_sequential_energy_analysis(
            raw,
            filename="f3.csv",
            user_details=details,
            on_step_update=lambda s, st, *_r: events_9.__setitem__(s, st),
            forecast_fn=_ok_fc,
            nilm_fn=_ok_nilm,
            recommend_fn=lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("rec boom")),
        )
    assert events_9 == {"forecasting": "completed", "nilm": "completed", "recommendations": "failed"}


def test_case_1_and_10_end_to_end_real_models_hourly_and_1min_async() -> None:
    headers_a = _auth_headers("a")
    headers_b = _auth_headers("b")

    # A. Complete synchronous run with 192h real BDG2-like CSV -> XGBoost 24h + 7-day projection + Domain Recommendations
    hourly_res = client.post(
        "/api/v1/energy/analyze?async_mode=false",
        headers=headers_a,
        data=_form_fields(building_type="House", budget=3000.0),
        files={"file": ("house_192h.csv", _hourly_csv_bytes(hours=192), "text/csv")},
    )
    assert hourly_res.status_code == 200, hourly_res.text
    h_json = hourly_res.json()
    assert h_json["status"] == "completed"
    assert h_json["forecast_result"]["model_used"] == "universal_xgboost"
    assert h_json["forecast_result"]["seven_day_supported"] is True
    assert h_json["forecast_result"]["next_7d_total_kwh"] > 0.0
    assert len(h_json["forecast_result"]["daily_forecast"]) == 7
    assert h_json["nilm_result"]["eligible"] is False
    assert h_json["recommendation_result"]["recommendations"]
    assert h_json["summary"]["estimated_monthly_bill_inr"] > 0.0

    # B. Complete async progressive run with REAL 1-minute Residential UCI data -> XGBoost + CausalSeq2PointCNN + Recs
    if UCI_HOUSEHOLD_1MIN_CSV_GZ.exists():
        sample_1m = client.get("/api/v1/energy/sample-csv?kind=residential_1min", headers=headers_a)
        assert sample_1m.status_code == 200
        async_init = client.post(
            "/api/v1/energy/analyze?async_mode=true",
            headers=headers_a,
            data=_form_fields(building_type="Apartment", budget=2500.0),
            files={"file": ("uci_1min.csv", sample_1m.content, "text/csv")},
        )
        assert async_init.status_code == 200, async_init.text
        job_id = async_init.json()["job_id"]

        # Tenant B must receive 404 (no job existence disclosure) when polling Tenant A's job
        assert client.get(f"/api/v1/energy/analyze/{job_id}", headers=headers_b).status_code == 404

        final_job: dict[str, Any] = {}
        for _ in range(80):
            polled = client.get(f"/api/v1/energy/analyze/{job_id}", headers=headers_a)
            assert polled.status_code == 200
            final_job = polled.json()
            if final_job["status"] in ("completed", "failed"):
                break
            time.sleep(0.1)

        assert final_job["status"] == "completed", final_job
        assert final_job["steps"]["forecasting"]["status"] == "completed"
        assert final_job["steps"]["nilm"]["status"] == "completed"
        assert final_job["steps"]["recommendations"]["status"] == "completed"
        assert final_job["forecast_result"]["next_24h_total_kwh"] > 0.0
        assert final_job["nilm_result"]["eligible"] is True
        assert final_job["nilm_result"]["is_measured"] is False
        assert final_job["nilm_result"]["energy_conservation_verified"] is True
        codes = {c["appliance_type_code"] for c in final_job["nilm_result"]["summary_by_circuit"]}
        assert {"kitchen_submeter", "laundry_submeter", "hvac_water_heater", "unallocated_residual"} == codes
        assert final_job["summary"]["potential_monthly_saving_inr"] >= 0.0
