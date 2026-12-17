"""Tests for dashboard real-time & replay data access helpers and Streamlit 3-mode rendering."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest

DASHBOARD_DIR = Path(__file__).resolve().parents[1]
if str(DASHBOARD_DIR) not in sys.path:
    sys.path.insert(0, str(DASHBOARD_DIR))

import data_access as da  # noqa: E402


def test_realtime_dashboard_helpers_do_not_silently_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(da, "_api_get", lambda *_a, **_kw: (None, {}, "Backend offline"))
    payload, err = da.get_system_status("live")
    assert payload is None
    assert "Backend offline" in (err or "")

    r_payload, r_err = da.get_replay_status_api()
    assert r_payload is None
    assert "Backend offline" in (r_err or "")


def test_streamlit_apptest_historical_and_replay_modes() -> None:
    at = AppTest.from_file(str(DASHBOARD_DIR / "app.py"), default_timeout=20)
    at.run()
    assert not at.exception
    # Default mode is HISTORICAL
    markdown_text = "\n".join(m.value for m in at.markdown)
    assert "HISTORICAL DATA" in markdown_text

    # Switch to SIMULATION REPLAY with mocked backend responses
    mock_status = {
        "mode": "replay",
        "system_time_utc": "2026-12-17T12:00:00Z",
        "simulated_time_utc": "2017-12-02T23:00:00Z",
        "scheduler_enabled": False,
        "model_loaded": True,
        "evaluation_model_loaded": True,
        "database_ok": True,
        "overall_health": "READY",
        "buildings": [
            {
                "building_id": "Hog_education_Casandra",
                "display_name": "Hog Education — Casandra",
                "timezone": "US/Central",
                "model_building_code": "Hog_education_Casandra",
                "model_applicable": True,
                "health_state": "READY",
                "latest_reading_utc": "2017-12-03T05:00:00Z",
                "latest_reading_local": "2017-12-02T23:00:00-06:00",
                "freshness_minutes": 0.0,
                "history_hours": 552,
                "latest_forecast_origin_local": "2017-12-02T23:00:00-06:00",
                "latest_target_date_local": "2017-12-03",
                "data_source": "bdg2_replay",
                "degraded_reason": None,
            }
        ],
    }
    mock_replay = {
        "session_id": "default",
        "playback_state": "paused",
        "start_date": "2017-12-01",
        "end_date": "2017-12-31",
        "simulated_time": "2017-12-03T05:00:00Z",
        "speed": 24.0,
        "warmup_loaded": True,
        "hours_replayed": 48,
        "total_hours": 744,
        "progress_pct": 6.45,
        "forecast_runs_generated": 6,
        "last_error": None,
    }
    mock_readings = {
        "readings": [
            {"timestamp_local": "2017-12-02T22:00:00-06:00", "kwh": 710.0},
            {"timestamp_local": "2017-12-02T23:00:00-06:00", "kwh": 695.0},
        ]
    }
    mock_forecast = {
        "run": {
            "version": 1,
            "trigger": "replay",
            "target_date_local": "2017-12-03",
            "forecast_origin_local": "2017-12-02T23:00:00-06:00",
            "status": "completed",
            "history_hours": 192,
            "model_artifact": "model/artifacts/evaluation_model.txt",
            "generated_at_utc": "2017-12-03T05:00:00Z",
        },
        "points": [
            {"timestamp_local": "2017-12-03T00:00:00-06:00", "predicted_kwh": 700.0, "actual_kwh": None},
            {"timestamp_local": "2017-12-03T01:00:00-06:00", "predicted_kwh": 720.0, "actual_kwh": None},
        ],
    }
    mock_metrics = {
        "evaluated_points": 24,
        "mape": 3.1,
        "baseline_mape": 4.5,
        "relative_mape_reduction_pct": 31.1,
        "mae": 21.0,
        "rmse": 28.0,
        "model_artifact": "model/artifacts/evaluation_model.txt",
        "note": "Strictly out-of-sample evaluation.",
    }
    mock_recs = {
        "assumptions_note": "Illustrative estimates — not measured savings.",
        "recommendations": [],
    }

    with (
        patch.object(da, "get_system_status", return_value=(mock_status, None)),
        patch.object(da, "get_replay_status_api", return_value=(mock_replay, None)),
        patch.object(da, "get_latest_readings_api", return_value=(mock_readings, None)),
        patch.object(da, "get_latest_forecast_api", return_value=(mock_forecast, None)),
        patch.object(da, "get_forecast_history_api", return_value=({"runs": [mock_forecast["run"]]}, None)),
        patch.object(da, "get_rolling_metrics_api", return_value=(mock_metrics, None)),
        patch.object(da, "get_dynamic_recommendations_api", return_value=(mock_recs, None)),
    ):
        at.sidebar.radio[0].set_value("SIMULATION REPLAY").run()
        assert not at.exception
        replay_md = "\n".join(m.value for m in at.markdown)
        assert "SIMULATION REPLAY" in replay_md
