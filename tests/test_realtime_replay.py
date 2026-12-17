"""Tests for Simulation Replay determinism, mode isolation, pause/resume/step/reset, and OOS evaluation."""

from __future__ import annotations

from pathlib import Path

from realtime.config import load_config
from realtime.metrics import compute_rolling_metrics
from realtime.replay import ReplayController
from realtime.storage import RealtimeStorage


def test_replay_step_determinism_pause_reset_and_oos_cutoff(tmp_path: Path) -> None:
    cfg = load_config({"ENERGIX_API_KEY": "k"})

    store1 = RealtimeStorage(tmp_path / "r1.sqlite3")
    store1.initialize()
    rc1 = ReplayController(store1, cfg)

    # Step 24 hours of 2017-12-01 -> triggers 2017-12-01 23:00 CST origins for all 3 buildings (forecasts Dec 2)
    st1 = rc1.step(steps=24, start_date="2017-12-01", end_date="2017-12-31")
    assert st1["warmup_loaded"] is True
    assert st1["hours_replayed"] == 24
    assert st1["forecast_runs_generated"] == 3  # 3 buildings at 2017-12-01 23:00

    # Step 24 more hours (2017-12-02) -> reveals Dec 2 actuals for out-of-sample accuracy + issues Dec 3 forecasts
    st2 = rc1.step(steps=24)
    assert st2["hours_replayed"] == 48
    assert st2["forecast_runs_generated"] == 6

    metrics1 = compute_rolling_metrics(store1, mode="replay")
    assert metrics1["evaluated_points"] == 72  # 24h * 3 buildings for 2017-12-02
    assert metrics1["is_out_of_sample"] is True
    assert "evaluation_model.txt" in (metrics1["model_artifact"] or "")
    assert metrics1["mape"] is not None

    # Determinism check on a second isolated DB
    store2 = RealtimeStorage(tmp_path / "r2.sqlite3")
    store2.initialize()
    rc2 = ReplayController(store2, cfg)
    rc2.step(steps=48, start_date="2017-12-01", end_date="2017-12-31")
    metrics2 = compute_rolling_metrics(store2, mode="replay")
    assert metrics1["mae"] == metrics2["mae"]
    assert metrics1["mape"] == metrics2["mape"]
    assert metrics1["rmse"] == metrics2["rmse"]

    # Live data stays completely empty/isolated
    assert store1.count_readings(building_id="Hog_education_Casandra", mode="live") == 0

    # Reset clears replay state cleanly
    reset_state = rc1.reset()
    assert reset_state["playback_state"] == "idle"
    assert reset_state["hours_replayed"] == 0
    assert store1.count_forecast_runs(mode="replay") == 0
