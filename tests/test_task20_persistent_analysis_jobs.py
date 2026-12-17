"""Task 20 regression tests: persist analysis jobs in BackgroundJob with org ownership and fail interrupted jobs on restart."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from api.main import app
from api.v1_routes import get_pg_session
from db.models import BackgroundJob


def _register_headers(client: TestClient, suffix: str) -> tuple[dict[str, str], str]:
    email = f"task20_{suffix}_{uuid.uuid4().hex[:6]}@example.com"
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword!123",
            "full_name": f"Task20 {suffix}",
            "organization_name": f"Task20Org_{suffix}_{uuid.uuid4().hex[:6]}",
        },
    )
    assert res.status_code in (200, 201), res.text
    data = res.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["user"]["org_id"]


def _sample_form() -> dict[str, str]:
    return {
        "full_name": "Task20 User",
        "email": "task20@example.com",
        "building_type": "House",
        "occupants": "4",
        "area_sqft": "1400",
        "location": "Bengaluru",
        "tariff_inr_per_kwh": "8.0",
        "monthly_budget_inr": "5000",
    }


def _sample_csv() -> bytes:
    lines = ["timestamp,kwh,temp_c"]
    for h in range(48):
        ts = f"2026-01-{(h // 24) + 1:02d}T{h % 24:02d}:00:00Z"
        lines.append(f"{ts},{12.5 + (h % 6):.2f},24.0")
    return "\n".join(lines).encode("utf-8")


def test_analysis_job_persisted_in_background_jobs_with_org_isolation() -> None:
    with TestClient(app) as client:
        headers_a, org_a = _register_headers(client, "a")
        headers_b, _org_b = _register_headers(client, "b")

        init = client.post(
            "/api/v1/energy/analyze?async_mode=true",
            headers=headers_a,
            data=_sample_form(),
            files={"file": ("house_48h.csv", _sample_csv(), "text/csv")},
        )
        assert init.status_code == 200, init.text
        job_id = init.json()["job_id"]

        # Tenant B must receive 404 on both energy analyze poll and generic /jobs/{job_id}
        assert client.get(f"/api/v1/energy/analyze/{job_id}", headers=headers_b).status_code == 404
        assert client.get(f"/api/v1/jobs/{job_id}", headers=headers_b).status_code == 404
        b_jobs = client.get("/api/v1/jobs", headers=headers_b).json()["jobs"]
        assert all(j["job_id"] != job_id for j in b_jobs)

        # Wait until background execution finishes and persists into PostgreSQL
        final_snap = None
        for _ in range(80):
            res = client.get(f"/api/v1/energy/analyze/{job_id}", headers=headers_a)
            assert res.status_code == 200, res.text
            final_snap = res.json()
            if final_snap["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)

        assert final_snap is not None
        assert final_snap["status"] == "completed", final_snap

        # Verify BackgroundJob row exists in PostgreSQL with organization ownership
        gen = get_pg_session()
        s = next(gen)
        try:
            row = s.get(BackgroundJob, job_id)
            assert row is not None, "Analysis job was not persisted in BackgroundJob table"
            assert row.organization_id == org_a
            assert row.job_type == "energy_analysis"
            assert row.status == "completed"
            assert row.progress_pct == 100.0
            assert isinstance(row.result_json, dict)
            assert row.result_json.get("status") == "completed"
        finally:
            gen.close()

        # Also inspectable via Tenant A's /api/v1/jobs/{job_id}
        job_api = client.get(f"/api/v1/jobs/{job_id}", headers=headers_a)
        assert job_api.status_code == 200
        assert job_api.json()["job_type"] == "energy_analysis"
        assert job_api.json()["status"] == "completed"


def test_interrupted_analysis_job_marked_failed_on_restart() -> None:
    job_id = f"energy_{uuid.uuid4().hex[:12]}"
    with TestClient(app) as client:
        headers_a, org_a = _register_headers(client, "restart")

    gen = get_pg_session()
    s = next(gen)
    try:
        s.add(
            BackgroundJob(
                job_id=job_id,
                organization_id=org_a,
                job_type="energy_analysis",
                target_id="house_48h.csv",
                status="running",
                progress_pct=33.3,
                started_at_utc=datetime.now(timezone.utc),
                result_json={
                    "job_id": job_id,
                    "status": "processing",
                    "error": None,
                    "steps": {
                        "forecasting": {"status": "completed", "error": None},
                        "nilm": {"status": "processing", "error": None},
                        "recommendations": {"status": "waiting", "error": None},
                    },
                },
            )
        )
        s.commit()
    finally:
        gen.close()

    # Simulate backend process restart running lifespan startup
    with TestClient(app) as client:
        poll = client.get(f"/api/v1/energy/analyze/{job_id}", headers=headers_a)
        assert poll.status_code == 200, poll.text
        data = poll.json()
        assert data["status"] == "failed"
        assert "restart" in (data.get("error") or "").lower()
        assert data["steps"]["nilm"]["status"] == "failed"

    gen = get_pg_session()
    s = next(gen)
    try:
        row = s.get(BackgroundJob, job_id)
        assert row is not None
        assert row.status == "failed"
        assert row.completed_at_utc is not None
        assert "restart" in (row.failure_reason or "").lower()
    finally:
        gen.close()


def test_single_worker_rate_limit_documented() -> None:
    entrypoint = Path("scripts/staging_entrypoint.sh").read_text(encoding="utf-8").lower()
    v1_code = Path("api/v1_routes.py").read_text(encoding="utf-8").lower()
    assert "--workers 1" in entrypoint
    assert "single-worker" in entrypoint or "single worker" in entrypoint
    assert "rate" in entrypoint
    assert "single-worker" in v1_code or "single worker" in v1_code
