"""Tests for v4 backend hardening: anomaly workflows, recommendation status, reports, connectors, jobs & JWT revocation."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from api.main import app
from api.v1_routes import _AUTH_BUCKETS, get_pg_session
from db.models import BackgroundJob
from db.repository import recover_stale_background_jobs

client = TestClient(app)


def _auth(tag: str) -> tuple[dict[str, str], str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"harden-{tag}@energix.test",
            "password": "TestPassword!123",
            "full_name": "Hardening Lead",
            "organization_name": f"Harden Org {tag}",
        },
    )
    assert reg.status_code == 200, reg.text
    token = reg.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, token


def test_anomaly_acknowledge_recommendation_status_and_reports() -> None:
    tag = uuid.uuid4().hex[:8]
    headers, _ = _auth(tag)
    bid = f"Rep_Bld_{tag}"
    assert (
        client.post(
            "/api/v1/buildings",
            headers=headers,
            json={"building_id": bid, "display_name": "Report Test Building", "building_category": "Commercial", "timezone": "UTC"},
        ).status_code
        == 200
    )

    # Seed 240h normal baseline + 1 sharp spike at end so anomaly & recommendation triggers fire cleanly
    start = datetime(2026, 2, 1, tzinfo=timezone.utc)
    readings = []
    for h in range(240):
        ts = start + timedelta(hours=h)
        val = 480.0 if h == 238 else (120.0 if 9 <= ts.hour <= 17 else 55.0)
        readings.append({"timestamp": ts.strftime("%Y-%m-%dT%H:%M:%SZ"), "value": val, "unit": "kwh", "interval_duration_seconds": 3600})
    assert client.post("/api/v1/readings", headers=headers, json={"building_id": bid, "readings": readings}).status_code == 200

    assert client.post("/api/v1/forecast/generate", headers=headers, json={"building_id": bid, "mode": "live"}).status_code == 200

    anom_resp = client.get(f"/api/v1/anomalies/{bid}?mode=live", headers=headers)
    assert anom_resp.status_code == 200, anom_resp.text
    alerts = anom_resp.json()["anomalies"]
    assert len(alerts) >= 1 and "id" in alerts[0]

    aid = alerts[0]["id"]
    ack = client.patch(
        f"/api/v1/anomalies/{bid}/{aid}",
        headers=headers,
        json={"investigation_status": "acknowledged", "resolution_notes": "Confirmed planned chiller maintenance."},
    )
    assert ack.status_code == 200, ack.text
    assert ack.json()["investigation_status"] == "acknowledged"

    # Re-fetch confirms persisted acknowledgment across calls
    anom_resp2 = client.get(f"/api/v1/anomalies/{bid}?mode=live", headers=headers)
    assert any(a["id"] == aid and a["investigation_status"] == "acknowledged" for a in anom_resp2.json()["anomalies"])

    recs = client.get(f"/api/v1/recommendations/{bid}?mode=live", headers=headers)
    assert recs.status_code == 200, recs.text
    items = recs.json()["recommendations"]
    if items:
        rk = items[0]["rule_key"]
        upd_rec = client.patch(
            f"/api/v1/recommendations/{bid}/status",
            headers=headers,
            json={"rule_key": rk, "status": "in_progress", "notes": "Scheduled BMS adjustment"},
        )
        assert upd_rec.status_code == 200, upd_rec.text
        assert upd_rec.json()["status"] == "in_progress"

    rep = client.get(f"/api/v1/reports/{bid}?mode=live&report_type=comprehensive", headers=headers)
    assert rep.status_code == 200, rep.text
    rep_json = rep.json()
    assert rep_json["forecast"]["available"] is True
    assert rep_json["anomalies"]["count"] >= 1
    assert rep_json["nilm"]["available"] is False

    html_exp = client.get(f"/api/v1/reports/{bid}/export?mode=live&format=html", headers=headers)
    assert html_exp.status_code == 200 and "ENERGIX AI 4.0" in html_exp.text
    csv_exp = client.get(f"/api/v1/reports/{bid}/export?mode=live&format=csv", headers=headers)
    assert csv_exp.status_code == 200 and "forecast_kwh" in csv_exp.text


def test_gateway_probe_offline_fails_honestly_and_jwt_logout_revokes(monkeypatch) -> None:
    tag = uuid.uuid4().hex[:8]
    headers, _ = _auth(tag)

    # Loopback is blocked by SSRF policy by default
    loopback_probe = client.post(
        "/api/v1/meters/gateway-probe",
        headers=headers,
        json={"protocol": "modbus_tcp", "endpoint": "127.0.0.1:59999", "timeout_s": 0.5},
    )
    assert loopback_probe.status_code == 400

    # Allowlisted offline LAN address -> honest UNREACHABLE (no fake readings)
    monkeypatch.setenv("ENERGIX_GATEWAY_LAN_ALLOWLIST", "10.255.255.1/32")
    probe = client.post(
        "/api/v1/meters/gateway-probe",
        headers=headers,
        json={"protocol": "modbus_tcp", "endpoint": "10.255.255.1:59999", "timeout_s": 0.2},
    )
    assert probe.status_code == 200
    assert probe.json()["reachable"] is False
    assert probe.json()["status"] == "UNREACHABLE"

    # Link-local cloud metadata blocked
    bad_probe = client.post(
        "/api/v1/meters/gateway-probe",
        headers=headers,
        json={"protocol": "http_json", "endpoint": "http://169.254.169.254/latest/meta-data/"},
    )
    assert bad_probe.status_code == 400

    # Logout must revoke Bearer JWT immediately
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_stale_job_recovery_and_auth_rate_limit(monkeypatch) -> None:
    gen = get_pg_session()
    session = next(gen)
    try:
        stale_id = f"stale_{uuid.uuid4().hex[:8]}"
        session.add(
            BackgroundJob(
                job_id=stale_id,
                job_type="personalized_training",
                target_id="Hog_education_Casandra",
                status="running",
                progress_pct=25.0,
                started_at_utc=datetime.now(timezone.utc) - timedelta(minutes=30),
            )
        )
        session.flush()
        recovered = recover_stale_background_jobs(session, max_age_minutes=15)
        assert recovered >= 1
        assert session.get(BackgroundJob, stale_id).status == "interrupted"
    finally:
        gen.close()

    _AUTH_BUCKETS.clear()
    monkeypatch.setenv("ENERGIX_AUTH_RATE_LIMIT_PER_MIN", "5")
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"email": "nobody@energix.test", "password": "wrong"})
    blocked = client.post("/api/v1/auth/login", json={"email": "nobody@energix.test", "password": "wrong"})
    assert blocked.status_code == 429
    _AUTH_BUCKETS.clear()


def test_pg_session_dependencies_commit_before_response() -> None:
    """Verify every FastAPI route using get_pg_session exits/commits with scope='function' before sending HTTP 200."""
    from api.location_routes import location_router
    from api.nilm_routes import nilm_router
    from api.v1_routes import v1_router

    def _walk(dependant):
        deps = []
        for d in getattr(dependant, "dependencies", []) or []:
            deps.append(d)
            deps.extend(_walk(d))
        return deps

    checked = 0
    for route in (*v1_router.routes, *nilm_router.routes, *location_router.routes):
        dependant = getattr(route, "dependant", None)
        if not dependant:
            continue
        for dep in _walk(dependant):
            if dep.call is get_pg_session:
                assert dep.scope == "function", f"Route {getattr(route, 'path', '?')} missing scope='function'"
                checked += 1
    assert checked >= 45
