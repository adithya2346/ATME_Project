"""Tasks 7 & 8 + Amendment E regression tests: cold-start crash fix, coarse data rejection, minute resampling, and limited-history regimes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import uuid

import pytest
from fastapi.testclient import TestClient

from api.main import app
from universal.energy_pipeline import execute_sequential_energy_analysis, preprocess_uploaded_csv


def _user_meta() -> dict[str, object]:
    return {
        "full_name": "Task 8 Tester",
        "email": "task8@energix.test",
        "building_type": "House",
        "occupants": 3,
        "area_sqft": 1200.0,
        "location": "Bengaluru, IN",
        "tariff_inr_per_kwh": 8.0,
        "monthly_budget_inr": 4000.0,
    }


def test_coarse_daily_csv_rejected_with_400() -> None:
    start = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    lines = ["timestamp,kwh"]
    for d in range(10):
        lines.append(f"{(start + timedelta(days=d)).strftime('%Y-%m-%dT%H:%M:%SZ')},25.0")
    raw = ("\n".join(lines) + "\n").encode("utf-8")

    with pytest.raises(ValueError, match="(?i)hourly or finer"):
        preprocess_uploaded_csv(raw, filename="daily.csv", building_type="House", area_sqft=1200.0)


def test_limited_history_8h_uses_domain_median_low_confidence_without_crash() -> None:
    start = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    lines = ["timestamp,kwh"]
    for h in range(8):
        lines.append(f"{(start + timedelta(hours=h)).strftime('%Y-%m-%dT%H:%M:%SZ')},{10.0 + h:.2f}")
    raw = ("\n".join(lines) + "\n").encode("utf-8")

    res = execute_sequential_energy_analysis(raw, filename="8h.csv", user_details=_user_meta())
    fc = res["forecast_result"]
    assert fc["confidence_level"] == "low"
    assert fc["data_regime"] == "limited_history"
    assert fc["method_used"] == "domain_median_baseline"
    assert fc["model_used"] == "domain_median_baseline"
    assert len(fc["hourly_forecast"]) == 24
    assert all(pt["method"] == "domain_median_baseline" for pt in fc["hourly_forecast"])


def test_minute_resampling_excludes_partial_hours_below_half_samples() -> None:
    start = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    lines = ["timestamp_utc,energy_kwh"]
    # Hour 0: 60 samples (valid), Hour 1: 10 samples (< 30, excluded!), Hour 2: 60 samples (valid), Hour 3: 45 samples (valid)
    for m in range(60):
        lines.append(f"{(start + timedelta(minutes=m)).strftime('%Y-%m-%dT%H:%M:%SZ')},0.05")
    for m in range(10):
        lines.append(f"{(start + timedelta(hours=1, minutes=m)).strftime('%Y-%m-%dT%H:%M:%SZ')},0.05")
    for m in range(60):
        lines.append(f"{(start + timedelta(hours=2, minutes=m)).strftime('%Y-%m-%dT%H:%M:%SZ')},0.05")
    for m in range(45):
        lines.append(f"{(start + timedelta(hours=3, minutes=m)).strftime('%Y-%m-%dT%H:%M:%SZ')},0.05")
    raw = ("\n".join(lines) + "\n").encode("utf-8")

    prep = preprocess_uploaded_csv(raw, filename="partial.csv", building_type="House", area_sqft=1200.0)
    # Hour 1 (< 30 samples) excluded -> 3 valid hours (0, 2, 3); contiguous tail after gap = 2h (hours 2..3)
    assert len(prep.hourly_df) == 3
    res = execute_sequential_energy_analysis(raw, filename="partial.csv", user_details=_user_meta())
    assert res["forecast_result"]["history_hours_used"] == 2
    assert res["forecast_result"]["confidence_level"] == "low"

    # If only 1 contiguous hour remains after excluding partial hour, reject cleanly
    raw_short = ("\n".join(lines[: 1 + 60 + 10 + 45]) + "\n").encode("utf-8")
    # Build explicit 2-valid-separated case (Hour 0: 60, Hour 1: 10, Hour 2: 45)
    lines_1h = ["timestamp_utc,energy_kwh"]
    for m in range(60):
        lines_1h.append(f"{(start + timedelta(minutes=m)).strftime('%Y-%m-%dT%H:%M:%SZ')},0.05")
    for m in range(10):
        lines_1h.append(f"{(start + timedelta(hours=1, minutes=m)).strftime('%Y-%m-%dT%H:%M:%SZ')},0.05")
    for m in range(45):
        lines_1h.append(f"{(start + timedelta(hours=2, minutes=m)).strftime('%Y-%m-%dT%H:%M:%SZ')},0.05")
    with pytest.raises(ValueError, match="2 contiguous"):
        preprocess_uploaded_csv(("\n".join(lines_1h) + "\n").encode("utf-8"), filename="1h.csv", building_type="House", area_sqft=1200.0)


def test_30h_degraded_regime_reports_method_and_regime() -> None:
    start = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    lines = ["timestamp,kwh"]
    for h in range(30):
        lines.append(f"{(start + timedelta(hours=h)).strftime('%Y-%m-%dT%H:%M:%SZ')},{12.0 + (h % 6):.2f}")
    raw = ("\n".join(lines) + "\n").encode("utf-8")

    res = execute_sequential_energy_analysis(raw, filename="30h.csv", user_details=_user_meta())
    fc = res["forecast_result"]
    assert fc["data_regime"] == "degraded"
    assert fc["confidence_level"] == "degraded"
    assert fc["method_used"] in {"prev_day_fallback", "universal_xgboost", "universal_lightgbm"}
