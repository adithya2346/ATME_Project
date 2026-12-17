"""Tests for dynamic ML inference parity, versioning, non-applicability, and leakage prevention."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from realtime.config import load_config
from realtime.inference import InferenceError, generate_forecast_for_building
from realtime.storage import ReadingWriteItem, RealtimeStorage
from realtime.time_utils import format_utc, parse_bdg2_naive_timestamp


def _seed_bdg2_history(store: RealtimeStorage, building_id: str, start_local: str, end_local: str, mode: str) -> None:
    clean = pd.read_csv("data/clean.csv")
    subset = clean[(clean["building_id"] == building_id) & (clean["timestamp"] >= start_local) & (clean["timestamp"] <= end_local)]
    items = []
    for row in subset.itertuples(index=False):
        ts_utc = format_utc(parse_bdg2_naive_timestamp(str(row.timestamp), "US/Central"))
        items.append(
            ReadingWriteItem(
                building_id=building_id,
                mode=mode,
                timestamp_utc=ts_utc,
                kwh=float(row.kwh),
                temp_c=None if pd.isna(row.temp_c) else float(row.temp_c),
                received_at_utc=ts_utc,
                available_at_utc=ts_utc,
                source="bdg2_test",
                quality_flag="ok",
            )
        )
    store.ingest_readings(items)


def test_dynamic_inference_matches_verified_jan1_2018_forecast_and_prevents_leakage(tmp_path: Path) -> None:
    store = RealtimeStorage(tmp_path / "energix.sqlite3")
    store.initialize()
    cfg = load_config({"ENERGIX_API_KEY": "k"})

    # Load Nov 20 - Dec 31 2017 real BDG2 data, PLUS insert fake Jan 1 2018 readings that arrive AFTER origin
    _seed_bdg2_history(store, "Hog_education_Casandra", "2017-12-20T00:00:00", "2017-12-31T23:00:00", "live")
    origin_utc = parse_bdg2_naive_timestamp("2017-12-31T23:00:00", "US/Central")

    # Inject a corrupted late-arriving spike ON 2017-12-31T22:00 available AFTER origin (must be ignored for origin_utc!)
    late_ts = format_utc(origin_utc - timedelta(hours=1))
    after_origin = format_utc(origin_utc + timedelta(minutes=15))
    store.ingest_readings(
        [
            ReadingWriteItem(
                building_id="Hog_education_Casandra",
                mode="live",
                timestamp_utc=late_ts,
                kwh=999999.0,
                temp_c=99.0,
                received_at_utc=after_origin,
                available_at_utc=after_origin,
                source="late_correction",
                quality_flag="corrected",
            )
        ]
    )

    result = generate_forecast_for_building(
        store,
        building_id="Hog_education_Casandra",
        mode="live",
        config=cfg,
        origin_utc=origin_utc,
        now_fn=lambda: origin_utc + timedelta(minutes=20),
    )
    run = result["run"]
    points = result["points"]
    assert run["version"] == 1
    assert run["target_date_local"] == "2018-01-01"
    assert len(points) == 24
    assert all(p["predicted_kwh"] >= 0.0 for p in points)

    # Compare directly against verified static Jan 1, 2018 output in data/forecast.csv!
    static_fc = pd.read_csv("data/forecast.csv")
    jan1_casandra = static_fc[
        (static_fc["building_id"] == "Hog_education_Casandra") & (static_fc["timestamp"] >= "2018-01-01")
    ].sort_values("timestamp")
    assert len(jan1_casandra) == 24

    for got, expected in zip(points, jan1_casandra["predicted_kwh"].tolist()):
        assert got["predicted_kwh"] == pytest.approx(expected, rel=1e-6, abs=1e-4)

    # Re-running same origin with unchanged inputs returns cached run without duplicate version
    cached = generate_forecast_for_building(
        store,
        building_id="Hog_education_Casandra",
        mode="live",
        config=cfg,
        origin_utc=origin_utc,
    )
    assert cached["cached"] is True
    assert cached["run"]["version"] == 1

    # Forced regeneration creates version 2 without deleting version 1
    v2 = generate_forecast_for_building(
        store,
        building_id="Hog_education_Casandra",
        mode="live",
        config=cfg,
        origin_utc=origin_utc,
        force_new_version=True,
    )
    assert v2["run"]["version"] == 2
    assert len(store.list_forecast_history(building_id="Hog_education_Casandra", mode="live")) == 2


def test_unmapped_building_rejected_explicitly(tmp_path: Path) -> None:
    store = RealtimeStorage(tmp_path / "energix.sqlite3")
    store.initialize()
    cfg = load_config({"ENERGIX_API_KEY": "k"})
    store.upsert_building(
        building_id="ATME_Admin_Block",
        display_name="ATME Campus Admin",
        timezone="Asia/Kolkata",
        model_building_code=None,
        model_applicable=False,
        enabled=True,
    )
    with pytest.raises(InferenceError) as exc:
        generate_forecast_for_building(store, building_id="ATME_Admin_Block", mode="live", config=cfg)
    assert exc.value.status_code == 422
