"""Task 13 regression tests: available_at filtering, real input fingerprint, replay training cutoff & ingestion."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.main import app
from db.models import EnergyReading, ForecastRun
from db.session import build_engine
from realtime.config import load_config
from realtime.replay import ReplayController, ReplayError
from realtime.storage import RealtimeStorage
from sqlalchemy import select
from sqlalchemy.orm import Session


def _register_and_create_building(client: TestClient, tag: str) -> tuple[dict[str, str], str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"t13_{tag}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Task13 User",
            "organization_name": f"Task13Org_{tag}",
        },
    )
    assert reg.status_code == 200, reg.text
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    bid = f"T13_{tag}"
    b = client.post(
        "/api/v1/buildings",
        headers=headers,
        json={"building_id": bid, "display_name": "Task13 Building", "building_category": "Commercial", "timezone": "UTC"},
    )
    assert b.status_code == 200, b.text
    return headers, bid


def test_v1_forecast_enforces_available_at_and_hashes_real_inputs() -> None:
    tag = uuid.uuid4().hex[:8]
    start = datetime(2026, 3, 1, 0, 0, tzinfo=timezone.utc)
    origin = start + timedelta(hours=35)
    # 48h ingested so last 12h (indices 36..47) are after origin, AND index 35 has future available_at_utc!
    with TestClient(app) as client:
        headers, bid = _register_and_create_building(client, tag)
        readings = [
            {"timestamp": (start + timedelta(hours=i)).isoformat(), "value": 10.0 + (i % 5), "unit": "kwh", "interval_duration_seconds": 3600}
            for i in range(36)
        ]
        res = client.post("/api/v1/readings", headers=headers, json={"building_id": bid, "readings": readings})
        assert res.status_code == 200, res.text

        # Mark readings 0..34 as available at their timestamp_utc and reading #35 as arriving 2h AFTER origin
        from db.session import get_database_url
        eng = build_engine(get_database_url())
        with Session(eng) as s:
            all_rows = s.scalars(
                select(EnergyReading).where(EnergyReading.building_id == bid)
            ).all()
            for r in all_rows:
                ts_u = r.timestamp_utc.replace(tzinfo=timezone.utc) if r.timestamp_utc.tzinfo is None else r.timestamp_utc
                if ts_u == origin:
                    r.available_at_utc = origin + timedelta(hours=2)
                else:
                    r.available_at_utc = ts_u
            s.commit()

        fc1 = client.post(
            "/api/v1/forecast/generate",
            headers=headers,
            json={"building_id": bid, "origin_utc": origin.isoformat()},
        )
        assert fc1.status_code == 200, fc1.text
        run1_id = fc1.json()["run_id"]

        with Session(eng) as s:
            run1 = s.get(ForecastRun, run1_id)
            assert run1 is not None
            assert run1.history_hours == 35  # reading #35 excluded because available_at_utc > origin!
            fp1 = run1.input_fingerprint
            assert len(fp1) == 64 and all(c in "0123456789abcdef" for c in fp1)

            # Mutate one past reading's energy_kwh while keeping row count & origin identical
            r0 = s.scalar(
                select(EnergyReading).where(
                    EnergyReading.building_id == bid,
                    EnergyReading.timestamp_utc == start,
                )
            )
            assert r0 is not None
            r0.energy_kwh = 999.0
            s.commit()

        fc2 = client.post(
            "/api/v1/forecast/generate",
            headers=headers,
            json={"building_id": bid, "origin_utc": origin.isoformat()},
        )
        assert fc2.status_code == 200, fc2.text
        with Session(eng) as s:
            run2 = s.get(ForecastRun, fc2.json()["run_id"])
            assert run2 is not None
            assert run2.input_fingerprint != fp1


def test_replay_blocks_training_dates_and_uses_normal_ingestion(monkeypatch, tmp_path: Path) -> None:
    cfg = load_config({"ENERGIX_API_KEY": "k"})
    store = RealtimeStorage(tmp_path / "r13.sqlite3")
    store.initialize()
    rc = ReplayController(store, cfg)

    with pytest.raises(ReplayError) as exc_info:
        rc.step(steps=1, start_date="2017-10-15", end_date="2017-10-20")
    assert exc_info.value.status_code == 400

    from realtime import replay as replay_mod
    calls: list[str] = []
    orig = replay_mod.ingest_readings_payload

    def _spy(*args, **kwargs):
        calls.append(str(kwargs.get("mode", "live")))
        return orig(*args, **kwargs)

    monkeypatch.setattr(replay_mod, "ingest_readings_payload", _spy)
    rc.step(steps=2, start_date="2017-12-01", end_date="2017-12-31")
    assert any(c == "replay" for c in calls)
