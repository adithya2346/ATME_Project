"""Task 18 & Amendment D regression tests: unmapped universal live fallback, regime labels, DB-down & SQLite policy."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from api import realtime_routes
from api.main import app
from db.models import EnergyReading
from db.session import build_engine, get_database_url


def _sync_available_at(bid: str) -> None:
    eng = build_engine(get_database_url())
    with Session(eng) as s:
        for r in s.scalars(select(EnergyReading).where(EnergyReading.building_id == bid)).all():
            r.available_at_utc = r.timestamp_utc
        s.commit()


def _register_and_create_unmapped_building(client: TestClient, tag: str) -> tuple[dict[str, str], str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"t18_{tag}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Task18 User",
            "organization_name": f"Task18Org_{tag}",
        },
    )
    assert reg.status_code == 200, reg.text
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    bid = f"UNMAPPED_{tag}"
    res = client.post(
        "/api/v1/buildings",
        headers=headers,
        json={"building_id": bid, "display_name": "New Unmapped Facility", "building_category": "Commercial", "timezone": "UTC"},
    )
    assert res.status_code == 200, res.text
    return headers, bid


def test_unmapped_building_live_routes_through_universal_regimes(monkeypatch) -> None:
    monkeypatch.setenv("ENERGIX_SCHEDULER_ENABLED", "false")
    tag = uuid.uuid4().hex[:8]
    anchor = datetime(2026, 4, 10, 23, 0, tzinfo=timezone.utc)

    with TestClient(app) as client:
        headers, bid = _register_and_create_unmapped_building(client, tag)

        # 0 hours -> clear 422 message (not enough history)
        r0 = client.post("/forecast/run", headers=headers, json={"building_id": bid, "mode": "live"})
        assert r0.status_code in (409, 422), r0.text
        assert "history" in r0.json()["detail"].lower()

        # Ingest 8 contiguous hours (< 24h) ending at 23:00Z -> low confidence domain_median_baseline
        pts_8 = [
            {"timestamp": (anchor - timedelta(hours=199 - i)).isoformat(), "value": 12.0 + i * 0.5, "unit": "kwh", "interval_duration_seconds": 3600}
            for i in range(8)
        ]
        assert client.post("/api/v1/readings", headers=headers, json={"building_id": bid, "readings": pts_8}).status_code == 200
        _sync_available_at(bid)
        origin_8 = (anchor - timedelta(hours=192)).isoformat()  # 2026-04-02T23:00Z
        r8 = client.post("/forecast/run", headers=headers, json={"building_id": bid, "mode": "live", "origin": origin_8})
        assert r8.status_code == 200, r8.text
        run8 = r8.json()["runs"][0]["run"]
        assert run8["degraded"] is True
        assert run8["model_artifact"] == "domain_median_baseline"
        assert "universal model, not building-specific" in (run8.get("notes") or "").lower()
        assert run8.get("model_scope_label") == "universal model, not building-specific"

        # Ingest up to 56 contiguous hours (24..191h) ending at 23:00Z -> universal LightGBM, degraded=True
        pts_56 = [
            {"timestamp": (anchor - timedelta(hours=199 - i)).isoformat(), "value": 14.0 + (i % 6), "unit": "kwh", "interval_duration_seconds": 3600}
            for i in range(8, 56)
        ]
        assert client.post("/api/v1/readings", headers=headers, json={"building_id": bid, "readings": pts_56}).status_code == 200
        _sync_available_at(bid)
        origin_56 = (anchor - timedelta(hours=144)).isoformat()  # 2026-04-04T23:00Z
        r56 = client.post("/forecast/run", headers=headers, json={"building_id": bid, "mode": "live", "origin": origin_56})
        assert r56.status_code == 200, r56.text
        run56 = r56.json()["runs"][0]["run"]
        assert run56["degraded"] is True
        assert "universal" in run56["model_artifact"]
        assert "universal model, not building-specific" in (run56.get("notes") or "").lower()

        # Ingest up to 200 contiguous hours (>= 192h) ending at 23:00Z -> universal LightGBM, normal (degraded=False)
        pts_200 = [
            {"timestamp": (anchor - timedelta(hours=199 - i)).isoformat(), "value": 16.0 + (i % 12), "unit": "kwh", "interval_duration_seconds": 3600}
            for i in range(56, 200)
        ]
        assert client.post("/api/v1/readings", headers=headers, json={"building_id": bid, "readings": pts_200}).status_code == 200
        _sync_available_at(bid)
        r200 = client.post("/forecast/run", headers=headers, json={"building_id": bid, "mode": "live", "origin": anchor.isoformat()})
        assert r200.status_code == 200, r200.text
        run200 = r200.json()["runs"][0]["run"]
        assert run200["degraded"] is False
        assert run200["status"] == "completed"
        assert "universal" in run200["model_artifact"]
        assert run200.get("model_scope_label") == "universal model, not building-specific"


def test_sqlite_rejected_in_staging_and_production(monkeypatch) -> None:
    monkeypatch.setenv("ENERGIX_DB_PATH", "runtime/test.sqlite3")
    monkeypatch.delenv("ENERGIX_REALTIME_BACKEND", raising=False)
    for env_name in ("staging", "production"):
        monkeypatch.setenv("ENERGIX_ENV", env_name)
        with pytest.raises(RuntimeError, match="SQLite"):
            realtime_routes.get_runtime_services()


def test_startup_pg_down_degrades_in_dev_and_fails_in_prod(monkeypatch) -> None:
    def _fail_pg():
        raise RuntimeError("mock pg down")

    monkeypatch.setattr("api.main.get_runtime_services", _fail_pg)
    monkeypatch.setattr("api.v1_routes.check_postgres_ready", lambda _eng: (False, "PostgreSQL unavailable: mock"))

    # Dev continues without scheduler & reports degraded health with 503 fail-closed status
    monkeypatch.setenv("ENERGIX_ENV", "development")
    with TestClient(app) as client:
        h = client.get("/api/v1/health/db")
        assert h.status_code == 503
        body = h.json()
        assert body.get("scheduler_running") is False
        assert body.get("degraded") is True
        assert body.get("database") == "unavailable"

    # Production/staging must fail startup when DB is unreachable
    for env_name in ("staging", "production"):
        monkeypatch.setenv("ENERGIX_ENV", env_name)
        with pytest.raises(RuntimeError, match="mock pg down"):
            with TestClient(app):
                pass
