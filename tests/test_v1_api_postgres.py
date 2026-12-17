"""Live PostgreSQL-backed /api/v1 FastAPI integration & security tests (Phases A10–A11)."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from api.main import app
from api.v1_routes import _PG_BOOTSTRAPPED, _PG_ENGINES, _PG_FACTORIES
from db.models import Building, EnergyReading, ForecastPoint, ForecastRun, Organization, OrganizationMember, TariffSetting, User
from db.session import build_engine, check_postgres_ready, db_session


def _pg_available() -> bool:
    url = os.getenv("ENERGIX_DATABASE_URL", "postgresql+psycopg://energix:energix_dev_change_me@127.0.0.1:5432/energix")
    ok, _ = check_postgres_ready(build_engine(url))
    return ok


def test_v1_fail_closed_when_postgres_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENERGIX_DATABASE_URL", "postgresql+psycopg://energix:bad@127.0.0.1:59999/nonexistent")
    with TestClient(app) as client:
        r = client.get("/api/v1/health/db")
        assert r.status_code == 503
        assert "PostgreSQL unavailable" in r.json()["detail"]
        # Legacy historical route remains backward-compatible
        assert client.get("/buildings").status_code == 200


@pytest.mark.skipif(not _pg_available(), reason="Live PostgreSQL instance not available on port 5432")
def test_v1_multi_org_auth_isolation_onboarding_forecasting_and_optimization() -> None:
    suffix = uuid.uuid4().hex[:8]
    with TestClient(app) as client:
        assert client.get("/api/v1/health/db").status_code == 200
        assert client.get("/api/v1/buildings").status_code == 401

        # Org A registration & login
        reg_a = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"org_a_{suffix}@example.com",
                "password": "StrongPassword!123",
                "full_name": "Alice Admin",
                "organization_name": f"Org Alpha {suffix}",
            },
        )
        assert reg_a.status_code == 200
        tok_a = reg_a.json()["access_token"]
        hdr_a = {"Authorization": f"Bearer {tok_a}"}

        # Org B registration
        reg_b = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"org_b_{suffix}@example.com",
                "password": "StrongPassword!123",
                "full_name": "Bob Owner",
                "organization_name": f"Org Beta {suffix}",
            },
        )
        assert reg_b.status_code == 200
        hdr_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

        # Org A creates scoped API key
        key_res = client.post("/api/v1/auth/api-keys", json={"name": "meter_gw"}, headers=hdr_a)
        assert key_res.status_code == 200
        api_key_a = key_res.json()["api_key"]
        key_hdr_a = {"X-API-Key": api_key_a}

        # Register new Residential building under Org A
        bld_id = f"RES_PG_{suffix}"
        r_b = client.post(
            "/api/v1/buildings",
            json={
                "building_id": bld_id,
                "display_name": "Alpha Test House",
                "building_category": "Residential",
                "timezone": "UTC",
                "floor_area_m2": 140.0,
            },
            headers=hdr_a,
        )
        assert r_b.status_code == 200

        # Cross-org isolation: Org B MUST receive 403 Forbidden for Org A's building!
        assert client.get(f"/api/v1/buildings/{bld_id}", headers=hdr_b).status_code == 403
        assert client.get(f"/api/v1/readings/{bld_id}", headers=hdr_b).status_code == 403
        assert bld_id not in [b["building_id"] for b in client.get("/api/v1/buildings", headers=hdr_b).json()["buildings"]]

        # Register meter & verify Level 0 AWAITING DATA fails forecast generation explicitly (409)
        m_res = client.post(
            "/api/v1/meters",
            json={"meter_id": f"M_{suffix}", "building_id": bld_id, "meter_name": "Main Meter", "sampling_interval_seconds": 3600, "unit": "kw"},
            headers=hdr_a,
        )
        assert m_res.status_code == 200
        assert client.post("/api/v1/forecast/generate", json={"building_id": bld_id}, headers=hdr_a).status_code == 409

        # Ingest 210h of kW readings via Org A's X-API-Key (converting 10.0 kW * 1h = 10.0 kWh)
        anchor = datetime(2025, 2, 10, 23, 0, 0, tzinfo=timezone.utc)
        rows = [
            {
                "timestamp": (anchor - timedelta(hours=209 - i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "value": 8.0 + (i % 24) * 0.4,
                "unit": "kw",
                "interval_duration_seconds": 3600,
            }
            for i in range(210)
        ]
        ing = client.post(
            "/api/v1/readings",
            json={"building_id": bld_id, "meter_id": f"M_{suffix}", "readings": rows, "source": "pytest_gateway", "is_test_data": True},
            headers=key_hdr_a,
        )
        assert ing.status_code == 200
        assert ing.json()["provenance_class"] == "test_data"
        assert ing.json()["inserted"] == 210

        # Generate Level 2 Universal LightGBM 24h forecast & verify persistence + optimization + anomalies + classification
        fc = client.post("/api/v1/forecast/generate", json={"building_id": bld_id}, headers=hdr_a)
        assert fc.status_code == 200
        assert len(fc.json()["points"]) == 24
        assert fc.json()["eligibility"]["level"] == 2

        assert client.get(f"/api/v1/forecast/{bld_id}/latest", headers=hdr_a).status_code == 200
        assert client.post(f"/api/v1/buildings/{bld_id}/classify", headers=hdr_a).status_code == 200
        assert client.get(f"/api/v1/anomalies/{bld_id}", headers=hdr_a).status_code == 200
        assert client.get(f"/api/v1/recommendations/{bld_id}", headers=hdr_a).status_code == 200
        assert client.get(f"/api/v1/industrial/{bld_id}/analytics", headers=hdr_a).status_code == 200
        assert len(client.get("/api/v1/datasets", headers=hdr_a).json()["datasets"]) >= 3
        assert len(client.get("/api/v1/models", headers=hdr_a).json()["models"]) >= 3

        # Cleanup created test orgs & data cleanly
        url = os.getenv("ENERGIX_DATABASE_URL", "postgresql+psycopg://energix:energix_dev_change_me@127.0.0.1:5432/energix")
        factory = sessionmaker(bind=build_engine(url), autoflush=False, expire_on_commit=False)
        with db_session(factory) as s:
            s.query(EnergyReading).filter(EnergyReading.building_id == bld_id).delete(synchronize_session=False)
            run_ids = [r.run_id for r in s.query(ForecastRun).filter(ForecastRun.building_id == bld_id).all()]
            if run_ids:
                s.query(ForecastPoint).filter(ForecastPoint.run_id.in_(run_ids)).delete(synchronize_session=False)
                s.query(ForecastRun).filter(ForecastRun.run_id.in_(run_ids)).delete(synchronize_session=False)
            s.query(Building).filter(Building.building_id == bld_id).delete(synchronize_session=False)
            org_ids = [reg_a.json()["user"]["org_id"], reg_b.json()["user"]["org_id"]]
            user_ids = [reg_a.json()["user"]["id"], reg_b.json()["user"]["id"]]
            s.query(TariffSetting).filter(TariffSetting.organization_id.in_(org_ids)).delete(synchronize_session=False)
            s.query(OrganizationMember).filter(OrganizationMember.organization_id.in_(org_ids)).delete(synchronize_session=False)
            s.query(Organization).filter(Organization.id.in_(org_ids)).delete(synchronize_session=False)
            s.query(User).filter(User.id.in_(user_ids)).delete(synchronize_session=False)
