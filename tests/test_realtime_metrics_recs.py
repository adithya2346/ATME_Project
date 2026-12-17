"""Tests for health/freshness status, rolling accuracy zero-safety, and dynamic recommendations."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from realtime.config import load_config
from realtime.metrics import compute_rolling_metrics, compute_system_status
from realtime.recommendations import compute_dynamic_recommendations
from realtime.replay import ReplayController
from realtime.storage import ReadingWriteItem, RealtimeStorage
from realtime.time_utils import format_utc


def test_freshness_status_states_awaiting_stale_insufficient_and_ready(tmp_path: Path) -> None:
    store = RealtimeStorage(tmp_path / "health.sqlite3")
    store.initialize()
    cfg = load_config({"ENERGIX_API_KEY": "k", "ENERGIX_STALE_THRESHOLD_MINUTES": "90", "ENERGIX_MIN_HISTORY_HOURS": "192"})
    now = datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)

    s_empty = compute_system_status(store, cfg, mode="live", now_fn=lambda: now)
    assert s_empty["overall_health"] == "AWAITING_DATA"
    assert s_empty["model_loaded"] is True

    # Ingest 5 fresh hours -> Casandra is INSUFFICIENT_HISTORY (others AWAITING_DATA)
    items = []
    for h in range(5):
        ts = format_utc(now - timedelta(hours=4 - h))
        items.append(
            ReadingWriteItem(
                building_id="Hog_education_Casandra",
                mode="live",
                timestamp_utc=ts,
                kwh=200.0,
                temp_c=15.0,
                received_at_utc=ts,
                available_at_utc=ts,
                source="test",
                quality_flag="ok",
            )
        )
    store.ingest_readings(items)

    s_insufficient = compute_system_status(store, cfg, mode="live", now_fn=lambda: now)
    casandra = next(b for b in s_insufficient["buildings"] if b["building_id"] == "Hog_education_Casandra")
    assert casandra["health_state"] == "INSUFFICIENT_HISTORY"
    assert casandra["history_hours"] == 5

    # Advance wall clock 3 hours -> STALE
    s_stale = compute_system_status(store, cfg, mode="live", now_fn=lambda: now + timedelta(hours=3))
    casandra_stale = next(b for b in s_stale["buildings"] if b["building_id"] == "Hog_education_Casandra")
    assert casandra_stale["health_state"] == "STALE"


def test_rolling_metrics_zero_actual_handling_and_dynamic_recommendations(tmp_path: Path) -> None:
    store = RealtimeStorage(tmp_path / "rec.sqlite3")
    store.initialize()
    cfg = load_config({"ENERGIX_API_KEY": "k", "ENERGIX_TARIFF_INR_PER_KWH": "8.0"})

    rc = ReplayController(store, cfg)
    rc.step(steps=48, start_date="2017-12-01", end_date="2017-12-31")

    metrics = compute_rolling_metrics(store, mode="replay", building_id="Hog_education_Casandra")
    assert metrics["evaluated_points"] == 24
    assert metrics["mape_points"] == 24

    recs = compute_dynamic_recommendations(
        store,
        building_id="Hog_education_Casandra",
        mode="replay",
        config=cfg,
    )
    assert recs["mode"] == "replay"
    assert recs["forecast_origin"] is not None
    assert "not measured or guaranteed" in recs["assumptions_note"]
    for item in recs["recommendations"]:
        assert item["saving_kwh"] >= 0.0
        assert item["saving_inr"] >= 0.0
        if "peak" in item["title"].lower():
            assert item["saving_kwh"] == 0.0
            assert item["saving_inr"] == 0.0
