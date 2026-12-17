"""Tests for validated JSON and CSV real-time reading ingestion (Phase 5 & 6)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from realtime.config import load_config
from realtime.ingestion import IngestionError, ingest_csv_payload, ingest_readings_payload
from realtime.storage import RealtimeStorage


def test_json_ingestion_atomic_validation_and_server_availability(tmp_path: Path) -> None:
    store = RealtimeStorage(tmp_path / "energix.sqlite3")
    store.initialize()
    cfg = load_config({"ENERGIX_API_KEY": "k"})
    now_fn = lambda: datetime(2026, 12, 17, 15, 30, 0, tzinfo=timezone.utc)

    res = ingest_readings_payload(
        store,
        [
            {
                "building_id": "Hog_education_Casandra",
                "timestamp": "2026-12-17T10:00:00Z",
                "kwh": 510.2,
                "temp_c": 11.5,
                "available_at_utc": "2020-01-01T00:00:00Z",  # ignored by server
            }
        ],
        cfg,
        now_fn=now_fn,
    )
    assert res["inserted"] == 1
    row = store.get_latest_reading(building_id="Hog_education_Casandra", mode="live")
    assert row is not None
    # Server enforces received_at == available_at regardless of any client field
    assert row["available_at_utc"] == "2026-12-17T15:30:00Z"

    # Atomic rejection: valid row 0 + invalid row 1 leaves DB count unchanged
    with pytest.raises(IngestionError) as err:
        ingest_readings_payload(
            store,
            [
                {"building_id": "Hog_education_Casandra", "timestamp": "2026-12-17T11:00:00Z", "kwh": 500.0},
                {"building_id": "Hog_education_Casandra", "timestamp": "2026-12-17T12:00:00Z", "kwh": -10.0},
            ],
            cfg,
            now_fn=now_fn,
        )
    assert err.value.status_code == 400
    assert store.count_readings(building_id="Hog_education_Casandra", mode="live") == 1

    # Unknown building rejected explicitly (404)
    with pytest.raises(IngestionError) as unk:
        ingest_readings_payload(
            store,
            [{"building_id": "Unregistered_Campus_Hall", "timestamp": "2026-12-17T11:00:00Z", "kwh": 50.0}],
            cfg,
            now_fn=now_fn,
        )
    assert unk.value.status_code == 404


def test_csv_ingestion_validation(tmp_path: Path) -> None:
    store = RealtimeStorage(tmp_path / "energix.sqlite3")
    store.initialize()
    cfg = load_config({"ENERGIX_API_KEY": "k"})
    now_fn = lambda: datetime(2026, 12, 17, 15, 0, 0, tzinfo=timezone.utc)

    csv_data = (
        "building_id,timestamp,kwh,temp_c\n"
        "Hog_education_Donnie,2026-12-17T08:00:00-06:00,245.5,4.2\n"
        "Hog_education_Donnie,2026-12-17T09:00:00-06:00,255.0,\n"
    ).encode("utf-8")

    res = ingest_csv_payload(store, csv_data, cfg, now_fn=now_fn)
    assert res["received"] == 2
    assert res["inserted"] == 2

    with pytest.raises(IngestionError, match="missing required columns"):
        ingest_csv_payload(store, b"timestamp,value\n2026-12-17T08:00:00Z,10\n", cfg, now_fn=now_fn)
