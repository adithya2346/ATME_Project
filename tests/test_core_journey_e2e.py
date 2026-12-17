"""Stage 0 E2E core-journey smoke test against real FastAPI, PostgreSQL, and ML pipelines."""

from __future__ import annotations

import io
import os
import uuid
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from api.main import app
from db.models import (
    AuditEvent,
    Building,
    EnergyReading,
    ForecastPoint,
    ForecastRun,
    Meter,
    Organization,
    OrganizationMember,
    TariffSetting,
    User,
)
from db.session import build_engine, check_postgres_ready, db_session


def _pg_ready() -> bool:
    url = os.getenv(
        "ENERGIX_DATABASE_URL",
        "postgresql+psycopg://energix:energix_dev_change_me@127.0.0.1:5432/energix",
    )
    ok, _ = check_postgres_ready(build_engine(url))
    return ok


@pytest.mark.skipif(not _pg_ready(), reason="Live PostgreSQL instance not available")
def test_stage0_core_journey_smoke_e2e() -> None:
    suffix = uuid.uuid4().hex[:8]
    bld_id = f"E2E_RES_{suffix}"
    org_id = ""
    user_id = ""

    try:
        with TestClient(app) as client:
            health = client.get("/api/v1/health/db")
            assert health.status_code == 200
            assert health.json()["database"] == "postgresql"

            # 1. Create organization / register & authenticate
            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "email": f"stage0_{suffix}@energix.test",
                    "password": "StrongPassword!123",
                    "full_name": "Stage0 Owner",
                    "organization_name": f"Stage0 Org {suffix}",
                },
            )
            assert reg.status_code == 200, reg.text
            reg_body = reg.json()
            user_id = reg_body["user"]["id"]
            org_id = reg_body["user"]["org_id"]
            hdr = {"Authorization": f"Bearer {reg_body['access_token']}"}

            # 2. Register building & meter
            bld = client.post(
                "/api/v1/buildings",
                headers=hdr,
                json={
                    "building_id": bld_id,
                    "display_name": "Stage0 Residential Facility",
                    "building_category": "Residential",
                    "timezone": "Asia/Kolkata",
                    "floor_area_m2": 130.0,
                },
            )
            assert bld.status_code == 200, bld.text

            mtr = client.post(
                "/api/v1/meters",
                headers=hdr,
                json={
                    "meter_id": f"MTR_{suffix}",
                    "building_id": bld_id,
                    "meter_name": "Main Whole-Home Meter",
                    "sampling_interval_seconds": 3600,
                    "unit": "kwh",
                },
            )
            assert mtr.status_code == 200, mtr.text
            meters = client.get("/api/v1/meters", headers=hdr)
            assert meters.status_code == 200
            assert any(m["meter_id"] == f"MTR_{suffix}" for m in meters.json()["meters"])

            # 3. Ingest 210h telemetry & check consumption (align to :30Z so Asia/Kolkata +05:30 hours are exact)
            anchor = datetime(2026, 2, 1, 0, 30, 0, tzinfo=timezone.utc)
            readings = [
                {
                    "timestamp": (anchor - timedelta(hours=209 - i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "value": 3.5 + (i % 24) * 0.25,
                    "unit": "kwh",
                    "interval_duration_seconds": 3600,
                }
                for i in range(210)
            ]
            ing = client.post(
                "/api/v1/readings",
                headers=hdr,
                json={
                    "building_id": bld_id,
                    "meter_id": f"MTR_{suffix}",
                    "readings": readings,
                    "source": "stage0_smoke",
                    "is_test_data": True,
                },
            )
            assert ing.status_code == 200, ing.text

            cons = client.get(f"/api/v1/consumption/{bld_id}", headers=hdr)
            assert cons.status_code == 200, cons.text
            assert cons.json()["count"] == 210

            # 4. Generate 24h forecast, inspect NILM eligibility, recommendations & reports
            fc = client.post("/api/v1/forecast/generate", headers=hdr, json={"building_id": bld_id})
            assert fc.status_code == 200, fc.text
            assert len(fc.json()["points"]) == 24

            elig = client.get(f"/api/v1/nilm/eligibility/{bld_id}", headers=hdr)
            assert elig.status_code == 200
            assert elig.json()["eligible"] is False  # hourly meter accurately marked ineligible

            recs = client.get(f"/api/v1/recommendations/{bld_id}", headers=hdr)
            assert recs.status_code == 200

            rep = client.get(f"/api/v1/reports/{bld_id}", headers=hdr)
            assert rep.status_code == 200

            # 5. Sequential AI Energy Intelligence upload pipeline (sample CSV)
            sample = client.get("/api/v1/energy/sample-csv?kind=hourly", headers=hdr)
            assert sample.status_code == 200
            df_h = pd.read_csv(io.BytesIO(sample.content)).head(48)
            csv_payload = df_h.to_csv(index=False).encode("utf-8")
            analyzed = client.post(
                "/api/v1/energy/analyze?async_mode=false",
                headers=hdr,
                data={
                    "full_name": "Stage0 Owner",
                    "email": f"stage0_{suffix}@energix.test",
                    "building_type": "House",
                    "occupants": "4",
                    "area_sqft": "1400",
                    "location": "Bengaluru, IN",
                    "tariff_inr_per_kwh": "8.0",
                    "monthly_budget_inr": "4500",
                },
                files={"file": ("stage0_hourly.csv", csv_payload, "text/csv")},
            )
            assert analyzed.status_code == 200, analyzed.text
            body = analyzed.json()
            assert body["status"] == "completed"
            assert body["steps"]["forecasting"]["status"] == "completed"
            assert body["steps"]["nilm"]["status"] == "completed"
            assert body["steps"]["recommendations"]["status"] == "completed"

            # 6. Sign out & confirm token revocation
            out = client.post("/api/v1/auth/logout", headers=hdr)
            assert out.status_code == 200
            assert client.get("/api/v1/buildings", headers=hdr).status_code == 401
    finally:
        if org_id or user_id:
            url = os.getenv(
                "ENERGIX_DATABASE_URL",
                "postgresql+psycopg://energix:energix_dev_change_me@127.0.0.1:5432/energix",
            )
            factory = sessionmaker(bind=build_engine(url), autoflush=False, expire_on_commit=False)
            with db_session(factory) as s:
                s.query(EnergyReading).filter(EnergyReading.building_id == bld_id).delete(synchronize_session=False)
                run_ids = [r.run_id for r in s.query(ForecastRun).filter(ForecastRun.building_id == bld_id).all()]
                if run_ids:
                    s.query(ForecastPoint).filter(ForecastPoint.run_id.in_(run_ids)).delete(synchronize_session=False)
                    s.query(ForecastRun).filter(ForecastRun.run_id.in_(run_ids)).delete(synchronize_session=False)
                s.query(Meter).filter(Meter.building_id == bld_id).delete(synchronize_session=False)
                s.query(Building).filter(Building.building_id == bld_id).delete(synchronize_session=False)
                if org_id:
                    s.query(AuditEvent).filter(AuditEvent.organization_id == org_id).delete(synchronize_session=False)
                    s.query(TariffSetting).filter(TariffSetting.organization_id == org_id).delete(synchronize_session=False)
                    s.query(OrganizationMember).filter(OrganizationMember.organization_id == org_id).delete(synchronize_session=False)
                    s.query(Organization).filter(Organization.id == org_id).delete(synchronize_session=False)
                if user_id:
                    s.query(User).filter(User.id == user_id).delete(synchronize_session=False)
