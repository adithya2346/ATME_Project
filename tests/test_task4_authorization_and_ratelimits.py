"""Task 4 regression tests: role/API-key-scope enforcement, realtime GET auth + org checks, and endpoint rate limits."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from api.main import app
from db.models import (
    AuditEvent,
    ApiKeyRecord,
    Building,
    Organization,
    OrganizationMember,
    TariffSetting,
    User,
)
from db.repository import hash_password
from db.session import build_engine, check_postgres_ready, db_session


def _pg_ready() -> bool:
    url = (os.getenv("ENERGIX_TEST_DATABASE_URL") or os.getenv("ENERGIX_DATABASE_URL") or "").strip()
    if not url:
        return False
    ok, _ = check_postgres_ready(build_engine(url))
    return ok


@pytest.mark.skipif(not _pg_ready(), reason="Live PostgreSQL instance not available")
def test_viewer_role_api_key_scopes_realtime_auth_and_rate_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    suffix = uuid.uuid4().hex[:8]
    url = (os.getenv("ENERGIX_TEST_DATABASE_URL") or os.getenv("ENERGIX_DATABASE_URL") or "").strip()
    factory = sessionmaker(bind=build_engine(url), autoflush=False, expire_on_commit=False)

    org_ids: list[str] = []
    user_ids: list[str] = []
    bld_ids: list[str] = []

    try:
        with TestClient(app) as client:
            # Create Org A (owner) and Org B (owner)
            reg_a = client.post(
                "/api/v1/auth/register",
                json={
                    "email": f"t4a_{suffix}@energix.test",
                    "password": "StrongPassword!123",
                    "full_name": "Org A Owner",
                    "organization_name": f"T4 Org A {suffix}",
                },
            )
            assert reg_a.status_code == 200
            org_a = reg_a.json()["user"]["org_id"]
            org_ids.append(org_a)
            user_ids.append(reg_a.json()["user"]["id"])
            hdr_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}

            reg_b = client.post(
                "/api/v1/auth/register",
                json={
                    "email": f"t4b_{suffix}@energix.test",
                    "password": "StrongPassword!123",
                    "full_name": "Org B Owner",
                    "organization_name": f"T4 Org B {suffix}",
                },
            )
            assert reg_b.status_code == 200
            org_b = reg_b.json()["user"]["org_id"]
            org_ids.append(org_b)
            user_ids.append(reg_b.json()["user"]["id"])
            hdr_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

            bld_a = f"T4_BLDA_{suffix}"
            bld_ids.append(bld_a)
            assert client.post(
                "/api/v1/buildings",
                headers=hdr_a,
                json={"building_id": bld_a, "display_name": "T4 Bld A", "building_category": "Residential", "timezone": "UTC"},
            ).status_code == 200

            # Seed a viewer user in Org A directly cleanly in DB
            viewer_id = f"usr_v_{suffix}"
            viewer_email = f"t4viewer_{suffix}@energix.test"
            user_ids.append(viewer_id)
            with db_session(factory) as s:
                s.add(User(id=viewer_id, email=viewer_email, password_hash=hash_password("ViewerPass!123"), full_name="Viewer"))
                s.flush()
                s.add(OrganizationMember(organization_id=org_a, user_id=viewer_id, role="viewer"))

            login_v = client.post("/api/v1/auth/login", json={"email": viewer_email, "password": "ViewerPass!123"})
            assert login_v.status_code == 200
            hdr_viewer = {"Authorization": f"Bearer {login_v.json()['access_token']}"}

            # 1. Viewer can read, but CANNOT ingest, train, probe, or forecast
            assert client.get("/api/v1/buildings", headers=hdr_viewer).status_code == 200
            assert client.post(
                "/api/v1/readings",
                headers=hdr_viewer,
                json={"building_id": bld_a, "readings": [{"timestamp": "2026-01-01T00:00:00Z", "value": 1.0}]},
            ).status_code == 403
            assert client.post(f"/api/v1/personalization/{bld_a}/train", headers=hdr_viewer).status_code == 403
            assert client.post(
                "/api/v1/meters/gateway-probe",
                headers=hdr_viewer,
                json={"protocol": "http_json", "endpoint": "http://127.0.0.1:80"},
            ).status_code == 403
            assert client.post(
                "/api/v1/forecast/generate",
                headers=hdr_viewer,
                json={"building_id": bld_a, "mode": "live"},
            ).status_code == 403

            # 2. Scoped API key: read-only key cannot ingest, probe, train, or forecast
            key_res = client.post(
                "/api/v1/auth/api-keys",
                headers=hdr_a,
                json={"name": "readonly-key", "scopes": ["read"]},
            )
            assert key_res.status_code == 200
            hdr_ro_key = {"X-API-Key": key_res.json()["api_key"]}
            assert client.get("/api/v1/buildings", headers=hdr_ro_key).status_code == 200
            assert client.post(
                "/api/v1/readings",
                headers=hdr_ro_key,
                json={"building_id": bld_a, "readings": [{"timestamp": "2026-01-01T00:00:00Z", "value": 1.0}]},
            ).status_code == 403
            assert client.post(
                "/api/v1/meters/gateway-probe",
                headers=hdr_ro_key,
                json={"protocol": "http_json", "endpoint": "http://127.0.0.1:80"},
            ).status_code == 403
            assert client.post(f"/api/v1/personalization/{bld_a}/train", headers=hdr_ro_key).status_code == 403

            # 3. Realtime GET routes require auth & enforce organization isolation (fresh client with no session cookies)
            with TestClient(app) as unauth_client:
                assert unauth_client.get("/status").status_code == 401
                assert unauth_client.get(f"/readings/latest?building_id={bld_a}").status_code == 401
                assert unauth_client.get(f"/forecast/latest?building_id={bld_a}").status_code == 401
                assert unauth_client.get(f"/forecast/history?building_id={bld_a}").status_code == 401
                assert unauth_client.get(f"/recommendations/latest?building_id={bld_a}").status_code == 401
                assert unauth_client.get("/metrics/rolling").status_code == 401
                assert unauth_client.get("/replay/status").status_code == 401

            # Cross-org access to Org A building on realtime GET routes rejected
            assert client.get(f"/readings/latest?building_id={bld_a}", headers=hdr_b).status_code == 403
            assert client.get(f"/forecast/history?building_id={bld_a}", headers=hdr_b).status_code == 403
            assert client.get(f"/recommendations/latest?building_id={bld_a}", headers=hdr_b).status_code == 403
            # Owner access succeeds (even empty readings/history)
            assert client.get(f"/readings/latest?building_id={bld_a}", headers=hdr_a).status_code == 200

            # 4. Rate limits enforced on train, analysis, probe, and forecast endpoints
            monkeypatch.setenv("ENERGIX_PROBE_RATE_LIMIT_PER_MIN", "2")
            for _ in range(2):
                client.post(
                    "/api/v1/meters/gateway-probe",
                    headers=hdr_a,
                    json={"protocol": "http_json", "endpoint": "http://127.0.0.1:80"},
                )
            rl_probe = client.post(
                "/api/v1/meters/gateway-probe",
                headers=hdr_a,
                json={"protocol": "http_json", "endpoint": "http://127.0.0.1:80"},
            )
            assert rl_probe.status_code == 429

            monkeypatch.setenv("ENERGIX_FORECAST_RATE_LIMIT_PER_MIN", "2")
            for _ in range(2):
                client.post("/api/v1/forecast/generate", headers=hdr_a, json={"building_id": bld_a, "mode": "live"})
            rl_fc = client.post("/api/v1/forecast/generate", headers=hdr_a, json={"building_id": bld_a, "mode": "live"})
            assert rl_fc.status_code == 429
    finally:
        with db_session(factory) as s:
            if bld_ids:
                s.query(Building).filter(Building.building_id.in_(bld_ids)).delete(synchronize_session=False)
            if org_ids:
                s.query(ApiKeyRecord).filter(ApiKeyRecord.organization_id.in_(org_ids)).delete(synchronize_session=False)
                s.query(AuditEvent).filter(AuditEvent.organization_id.in_(org_ids)).delete(synchronize_session=False)
                s.query(TariffSetting).filter(TariffSetting.organization_id.in_(org_ids)).delete(synchronize_session=False)
                s.query(OrganizationMember).filter(OrganizationMember.organization_id.in_(org_ids)).delete(synchronize_session=False)
                s.query(Organization).filter(Organization.id.in_(org_ids)).delete(synchronize_session=False)
            if user_ids:
                s.query(User).filter(User.id.in_(user_ids)).delete(synchronize_session=False)
