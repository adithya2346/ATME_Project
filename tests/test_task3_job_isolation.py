"""Task 3 + Amendment B regression tests: job organization_id isolation, SQL filter-before-limit, and model promote tenant check."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from api.main import app
from db.models import (
    AuditEvent,
    BackgroundJob,
    Building,
    ModelRegistryEntry,
    Organization,
    OrganizationMember,
    TariffSetting,
    User,
)
from db.session import build_engine, check_postgres_ready, db_session


def _pg_ready() -> bool:
    url = (os.getenv("ENERGIX_TEST_DATABASE_URL") or os.getenv("ENERGIX_DATABASE_URL") or "").strip()
    if not url:
        return False
    ok, _ = check_postgres_ready(build_engine(url))
    return ok


@pytest.mark.skipif(not _pg_ready(), reason="Live PostgreSQL instance not available")
def test_jobs_tenant_isolation_filter_before_limit_and_model_promote() -> None:
    suffix = uuid.uuid4().hex[:8]
    url = (os.getenv("ENERGIX_TEST_DATABASE_URL") or os.getenv("ENERGIX_DATABASE_URL") or "").strip()
    factory = sessionmaker(bind=build_engine(url), autoflush=False, expire_on_commit=False)

    org_ids: list[str] = []
    user_ids: list[str] = []
    bld_ids: list[str] = []
    job_ids: list[str] = []
    model_ids: list[str] = []

    try:
        with TestClient(app) as client:
            reg_a = client.post(
                "/api/v1/auth/register",
                json={
                    "email": f"t3a_{suffix}@energix.test",
                    "password": "StrongPassword!123",
                    "full_name": "Org A Owner",
                    "organization_name": f"T3 Org A {suffix}",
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
                    "email": f"t3b_{suffix}@energix.test",
                    "password": "StrongPassword!123",
                    "full_name": "Org B Owner",
                    "organization_name": f"T3 Org B {suffix}",
                },
            )
            assert reg_b.status_code == 200
            org_b = reg_b.json()["user"]["org_id"]
            org_ids.append(org_b)
            user_ids.append(reg_b.json()["user"]["id"])
            hdr_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

            bld_a = f"T3_BLDA_{suffix}"
            bld_b = f"T3_BLDB_{suffix}"
            bld_ids.extend([bld_a, bld_b])
            assert client.post(
                "/api/v1/buildings",
                headers=hdr_a,
                json={"building_id": bld_a, "display_name": "Bld A", "building_category": "Commercial", "timezone": "UTC"},
            ).status_code == 200
            assert client.post(
                "/api/v1/buildings",
                headers=hdr_b,
                json={"building_id": bld_b, "display_name": "Bld B", "building_category": "Commercial", "timezone": "UTC"},
            ).status_code == 200

            assert hasattr(BackgroundJob, "organization_id"), "BackgroundJob.organization_id column missing"

            now = datetime.now(timezone.utc)
            job_a = f"t3_joba_{suffix}"
            job_unowned = f"t3_job_unowned_{suffix}"
            job_b_list = [f"t3_jobb_{i}_{suffix}" for i in range(6)]
            job_ids.extend([job_a, job_unowned, *job_b_list])

            mdl_a = f"t3_mdl_{suffix}"
            model_ids.append(mdl_a)

            with db_session(factory) as s:
                s.add(
                    BackgroundJob(
                        job_id=job_a,
                        organization_id=org_a,
                        job_type="personalized_training",
                        target_id=bld_a,
                        status="completed",
                        progress_pct=100.0,
                        started_at_utc=now,
                    )
                )
                s.add(
                    BackgroundJob(
                        job_id=job_unowned,
                        organization_id=None,
                        job_type="orphan_job",
                        target_id=f"missing_{suffix}",
                        status="completed",
                        progress_pct=100.0,
                        started_at_utc=now + timedelta(seconds=1),
                    )
                )
                for idx, jbid in enumerate(job_b_list):
                    s.add(
                        BackgroundJob(
                            job_id=jbid,
                            organization_id=org_b,
                            job_type="personalized_training",
                            target_id=bld_b,
                            status="completed",
                            progress_pct=100.0,
                            started_at_utc=now + timedelta(seconds=10 + idx),
                        )
                    )
                s.add(
                    ModelRegistryEntry(
                        model_id=mdl_a,
                        model_type="personalized",
                        version="1",
                        building_id=bld_a,
                        domain_scope="building_specific",
                        artifact_path="universal/artifacts/personalized/nonexistent.joblib",
                        artifact_sha256="0" * 64,
                        lifecycle_status="VALIDATED",
                        metrics_json={"wape": 10.0},
                    )
                )

            # 1. Cross-org job lookup returns 404 (not 200)
            assert client.get(f"/api/v1/jobs/{job_a}", headers=hdr_b).status_code == 404
            assert client.get(f"/api/v1/jobs/{job_a}", headers=hdr_a).status_code == 200

            # 2. Unowned job (organization_id=None) is hidden from all orgs
            assert client.get(f"/api/v1/jobs/{job_unowned}", headers=hdr_a).status_code == 404
            assert client.get(f"/api/v1/jobs/{job_unowned}", headers=hdr_b).status_code == 404

            # 3. Filter before limit: Org A must still see job_a with limit=2 despite 6 newer Org B jobs
            listed_a = client.get("/api/v1/jobs?limit=2", headers=hdr_a)
            assert listed_a.status_code == 200
            returned_ids_a = [j["job_id"] for j in listed_a.json()["jobs"]]
            assert job_a in returned_ids_a
            assert job_unowned not in returned_ids_a

            # 4. Cross-org building-scoped model promote must be denied
            promo_cross = client.post(f"/api/v1/models/{mdl_a}/promote", headers=hdr_b)
            assert promo_cross.status_code in (403, 404)
    finally:
        with db_session(factory) as s:
            if job_ids:
                s.query(BackgroundJob).filter(BackgroundJob.job_id.in_(job_ids)).delete(synchronize_session=False)
            if model_ids:
                s.query(ModelRegistryEntry).filter(ModelRegistryEntry.model_id.in_(model_ids)).delete(
                    synchronize_session=False
                )
            if bld_ids:
                s.query(Building).filter(Building.building_id.in_(bld_ids)).delete(synchronize_session=False)
            if org_ids:
                s.query(AuditEvent).filter(AuditEvent.organization_id.in_(org_ids)).delete(synchronize_session=False)
                s.query(TariffSetting).filter(TariffSetting.organization_id.in_(org_ids)).delete(synchronize_session=False)
                s.query(OrganizationMember).filter(OrganizationMember.organization_id.in_(org_ids)).delete(
                    synchronize_session=False
                )
                s.query(Organization).filter(Organization.id.in_(org_ids)).delete(synchronize_session=False)
            if user_ids:
                s.query(User).filter(User.id.in_(user_ids)).delete(synchronize_session=False)
