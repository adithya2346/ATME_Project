"""Task 9 regression tests: prevent raw exception leakage in 500s and failed async jobs."""

from __future__ import annotations

import time
import uuid

from fastapi.testclient import TestClient

from api import energy_routes
from api.main import app


def _register_headers(client: TestClient) -> dict[str, str]:
    email = f"task9_{uuid.uuid4().hex[:8]}@example.com"
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword!123",
            "full_name": "Task9 User",
            "organization_name": f"Task9Org_{uuid.uuid4().hex[:6]}",
        },
    )
    assert res.status_code in (200, 201), res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _sample_form() -> dict[str, str]:
    return {
        "full_name": "Task9 User",
        "email": "task9@example.com",
        "building_type": "Office",
        "occupants": "20",
        "area_sqft": "4000",
        "location": "Bengaluru",
        "tariff_inr_per_kwh": "8.0",
        "monthly_budget_inr": "20000",
    }


def _sample_csv() -> bytes:
    return b"timestamp,kwh,temp_c\n2025-01-01T00:00:00Z,10.5,24.0\n2025-01-01T01:00:00Z,11.0,24.2\n"


def test_sync_500_redacts_raw_exception_and_includes_request_id(monkeypatch) -> None:
    def _boom(*args, **kwargs):
        raise RuntimeError("secret_internal_dsn=postgres://user:pass@db.internal/prod")

    monkeypatch.setattr(energy_routes, "execute_sequential_energy_analysis", _boom)

    with TestClient(app) as client:
        headers = _register_headers(client)
        headers["X-Request-ID"] = "req-task9-sync"
        res = client.post(
            "/api/v1/energy/analyze",
            headers=headers,
            data=_sample_form(),
            files={"file": ("sample.csv", _sample_csv(), "text/csv")},
        )
        assert res.status_code == 500
        detail = str(res.json().get("detail", ""))
        assert "secret_internal_dsn" not in detail
        assert "postgres://" not in detail
        assert "req-task9-sync" in detail


def test_async_failed_job_redacts_raw_exception_and_includes_request_id(monkeypatch) -> None:
    def _boom(*args, **kwargs):
        raise RuntimeError("secret_internal_dsn=postgres://user:pass@db.internal/prod")

    monkeypatch.setattr(energy_routes, "execute_sequential_energy_analysis", _boom)

    with TestClient(app) as client:
        headers = _register_headers(client)
        headers["X-Request-ID"] = "req-task9-async"
        res = client.post(
            "/api/v1/energy/analyze?async_mode=true",
            headers=headers,
            data=_sample_form(),
            files={"file": ("sample.csv", _sample_csv(), "text/csv")},
        )
        assert res.status_code == 200, res.text
        job_id = res.json()["job_id"]

        job = None
        for _ in range(30):
            poll = client.get(f"/api/v1/energy/analyze/{job_id}", headers=headers)
            assert poll.status_code == 200
            job = poll.json()
            if job.get("status") in {"completed", "failed"}:
                break
            time.sleep(0.05)

        assert job is not None
        assert job["status"] == "failed"
        err = str(job.get("error", ""))
        assert "secret_internal_dsn" not in err
        assert "postgres://" not in err
        assert "req-task9-async" in err
