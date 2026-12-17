"""Tests for SQLite persistence, revisions, mode isolation, concurrency, and restart recovery."""

from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from realtime.storage import ReadingWriteItem, RealtimeStorage


def _reading(
    *,
    building_id: str = "Hog_education_Casandra",
    mode: str = "live",
    timestamp_utc: str = "2026-12-17T08:00:00Z",
    kwh: float = 120.5,
    temp_c: float | None = 18.0,
    received_at_utc: str = "2026-12-17T08:05:00Z",
    available_at_utc: str | None = None,
) -> ReadingWriteItem:
    avail = available_at_utc or received_at_utc
    return ReadingWriteItem(
        building_id=building_id,
        mode=mode,
        timestamp_utc=timestamp_utc,
        kwh=kwh,
        temp_c=temp_c,
        received_at_utc=received_at_utc,
        available_at_utc=avail,
        source="test_meter",
        quality_flag="ok",
    )


def test_storage_init_idempotency_revisions_and_persistence(tmp_path: Path) -> None:
    db = tmp_path / "energix.sqlite3"
    store = RealtimeStorage(db)
    store.initialize()

    assert store.schema_version() == 1
    assert store.health_check() is True
    assert len(store.list_buildings()) == 3

    first = store.ingest_readings([_reading(kwh=100.0, received_at_utc="2026-12-17T08:05:00Z")])
    assert first == {"inserted": 1, "updated": 0, "duplicates": 0}

    # Identical retry is idempotent.
    dup = store.ingest_readings([_reading(kwh=100.0, received_at_utc="2026-12-17T08:10:00Z")])
    assert dup == {"inserted": 0, "updated": 0, "duplicates": 1}

    # Correction received later creates revision 2 while preserving revision 1 as-of history.
    upd = store.ingest_readings([_reading(kwh=115.0, received_at_utc="2026-12-17T10:05:00Z")])
    assert upd == {"inserted": 0, "updated": 1, "duplicates": 0}

    as_of_early = store.get_readings_as_of(
        building_id="Hog_education_Casandra",
        mode="live",
        as_of_utc="2026-12-17T09:00:00Z",
    )
    assert len(as_of_early) == 1
    assert as_of_early[0]["kwh"] == 100.0
    assert as_of_early[0]["revision"] == 1

    # Re-open fresh instance (restart recovery) and confirm latest revision persisted.
    reopened = RealtimeStorage(db)
    latest = reopened.get_latest_reading(building_id="Hog_education_Casandra", mode="live")
    assert latest is not None
    assert latest["kwh"] == 115.0
    assert latest["revision"] == 2


def test_mode_isolation_and_constraints(tmp_path: Path) -> None:
    store = RealtimeStorage(tmp_path / "energix.sqlite3")
    store.initialize()

    store.ingest_readings([_reading(mode="live", kwh=200.0)])
    store.ingest_readings([_reading(mode="replay", kwh=300.0)])

    assert store.count_readings(building_id="Hog_education_Casandra", mode="live") == 1
    assert store.count_readings(building_id="Hog_education_Casandra", mode="replay") == 1

    store.delete_mode_data("replay")
    assert store.count_readings(building_id="Hog_education_Casandra", mode="replay") == 0
    assert store.count_readings(building_id="Hog_education_Casandra", mode="live") == 1

    # Foreign key / negative kwh constraint check
    with pytest.raises(sqlite3.IntegrityError):
        store.ingest_readings([_reading(building_id="Unknown_Building")])
    with pytest.raises(sqlite3.IntegrityError):
        store.ingest_readings([_reading(kwh=-5.0)])


def test_concurrent_writes_with_wal(tmp_path: Path) -> None:
    db = tmp_path / "concurrent.sqlite3"
    store = RealtimeStorage(db)
    store.initialize()

    def write_hour(h: int) -> dict[str, int]:
        ts = f"2026-12-17T{h:02d}:00:00Z"
        return RealtimeStorage(db).ingest_readings([_reading(timestamp_utc=ts, kwh=100.0 + h)])

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(write_hour, range(24)))

    assert sum(r["inserted"] for r in results) == 24
    assert store.count_readings(building_id="Hog_education_Casandra", mode="live") == 24
