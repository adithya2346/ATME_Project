"""Tests for automatic day-ahead scheduler, missed-run catch-up, and duplicate protection."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from realtime.config import load_config
from realtime.scheduler import evaluate_due_forecasts
from realtime.storage import ReadingWriteItem, RealtimeStorage
from realtime.time_utils import format_utc, parse_bdg2_naive_timestamp


def test_scheduler_catchup_and_duplicate_protection(tmp_path: Path) -> None:
    store = RealtimeStorage(tmp_path / "sched.sqlite3")
    store.initialize()
    cfg = load_config({"ENERGIX_API_KEY": "k", "ENERGIX_SCHEDULER_ENABLED": "true"})

    clean = pd.read_csv("data/clean.csv")
    subset = clean[
        (clean["building_id"] == "Hog_education_Casandra")
        & (clean["timestamp"] >= "2017-12-20T00:00:00")
        & (clean["timestamp"] <= "2017-12-31T23:00:00")
    ]
    items = []
    for row in subset.itertuples(index=False):
        ts_utc = format_utc(parse_bdg2_naive_timestamp(str(row.timestamp), "US/Central"))
        items.append(
            ReadingWriteItem(
                building_id="Hog_education_Casandra",
                mode="live",
                timestamp_utc=ts_utc,
                kwh=float(row.kwh),
                temp_c=None if pd.isna(row.temp_c) else float(row.temp_c),
                received_at_utc=ts_utc,
                available_at_utc=ts_utc,
                source="bdg2_seed",
                quality_flag="ok",
            )
        )
    store.ingest_readings(items)

    # Simulate service waking up on 2018-01-01 05:10 UTC (2017-12-31 23:10 CST), catching up recent days
    wake_time = datetime(2018, 1, 1, 5, 10, 0, tzinfo=timezone.utc)
    first_run = evaluate_due_forecasts(store, cfg, mode="live", now_fn=lambda: wake_time, lookback_days=2)
    assert len(first_run) == 2
    assert all(r["status"] == "completed" for r in first_run)
    triggers = {r["trigger"] for r in first_run}
    assert triggers == {"catchup", "scheduled"}

    # Calling again at the same or slightly later time creates zero duplicates!
    second_run = evaluate_due_forecasts(
        store,
        cfg,
        mode="live",
        now_fn=lambda: wake_time + timedelta(minutes=10),
        lookback_days=2,
    )
    assert second_run == []
    assert store.count_forecast_runs(mode="live") == 2
