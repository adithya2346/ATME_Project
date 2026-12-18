"""Stage 1 Security Tests: HttpOnly cookie auth, CSRF protection, revocation, tenant isolation & compatibility."""

from __future__ import annotations

import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from api.main import app
from api.v1_routes import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME
from db.models import (
    AuditEvent,
    Building,
    Organization,
    OrganizationMember,
    RevokedToken,
    TariffSetting,
    User,
)
from db.repository import create_access_token
from db.session import build_engine, check_postgres_ready, db_session


def _pg_ready() -> bool:
    url = (os.getenv("ENERGIX_TEST_DATABASE_URL") or os.getenv("ENERGIX_DATABASE_URL") or "").strip()
    if not url:
        return False
    ok, _ = check_postgres_ready(build_engine(url))
    return ok


@pytest.mark.skipif(not _pg_ready(), reason="Live PostgreSQL instance not available")
def test_stage1_cookie_auth_csrf_revocation_fixation_and_isolation() -> None:
    suffix = uuid.uuid4().hex[:8]
    email_a = f"s1_a_{suffix}@energix.test"
    email_b = f"s1_b_{suffix}@energix.test"
    bld_a = f"S1_A_{suffix}"
    org_ids: list[str] = []
    user_ids: list[str] = []

    try:
        # Unauthenticated rejection
        with TestClient(app) as anon:
            assert anon.get("/api/v1/buildings").status_code == 401
            assert anon.get("/api/v1/auth/me").status_code == 401

        # Browser cookie transport registration: omits access_token from JSON, sets HttpOnly + CSRF cookies
        with TestClient(app) as browser_a:
            reg_a = browser_a.post(
                "/api/v1/auth/register",
                headers={"X-Auth-Transport": "cookie"},
                json={
                    "email": email_a,
                    "password": "StrongPassword!123",
                    "full_name": "Cookie Owner A",
                    "organization_name": f"Cookie Org A {suffix}",
                },
            )
            assert reg_a.status_code == 200, reg_a.text
            body_a = reg_a.json()
            assert "access_token" not in body_a
            assert body_a["token_type"] == "cookie"
            user_ids.append(body_a["user"]["id"])
            org_ids.append(body_a["user"]["org_id"])

            set_cookies = reg_a.headers.get_list("set-cookie")
            session_header = next(h for h in set_cookies if h.startswith(f"{SESSION_COOKIE_NAME}="))
            assert "httponly" in session_header.lower()
            assert "samesite=lax" in session_header.lower()

            csrf_1 = browser_a.cookies.get(CSRF_COOKIE_NAME)
            assert csrf_1 and csrf_1 == body_a["csrf_token"]

            # GET /auth/me recovers full identity over cookie without Bearer header
            me = browser_a.get("/api/v1/auth/me")
            assert me.status_code == 200
            assert me.json()["email"] == email_a
            assert me.json()["org_id"] == body_a["user"]["org_id"]
            assert me.json()["credential_type"] == "cookie_jwt"

            # Mutation WITHOUT X-CSRF-Token is rejected 403
            no_csrf = browser_a.post(
                "/api/v1/buildings",
                json={"building_id": bld_a, "display_name": "No CSRF", "building_category": "Residential"},
            )
            assert no_csrf.status_code == 403
            assert "CSRF" in no_csrf.json()["detail"]

            # Mutation WITH wrong X-CSRF-Token is rejected 403
            bad_csrf = browser_a.post(
                "/api/v1/buildings",
                headers={"X-CSRF-Token": "tampered-token"},
                json={"building_id": bld_a, "display_name": "Bad CSRF", "building_category": "Residential"},
            )
            assert bad_csrf.status_code == 403

            # Mutation WITH valid X-CSRF-Token succeeds
            ok_bld = browser_a.post(
                "/api/v1/buildings",
                headers={"X-CSRF-Token": csrf_1},
                json={"building_id": bld_a, "display_name": "Org A Home", "building_category": "Residential"},
            )
            assert ok_bld.status_code == 200

            # Session fixation protection: re-login rotates both session JWT & CSRF cookie
            captured_cookie_before_login = browser_a.cookies.get(SESSION_COOKIE_NAME)
            re_login = browser_a.post(
                "/api/v1/auth/login",
                headers={"X-Auth-Transport": "cookie"},
                json={"email": email_a, "password": "StrongPassword!123"},
            )
            assert re_login.status_code == 200
            csrf_2 = browser_a.cookies.get(CSRF_COOKIE_NAME)
            assert csrf_2 and csrf_2 != csrf_1
            assert browser_a.cookies.get(SESSION_COOKIE_NAME) != captured_cookie_before_login

            # Refresh / new TestClient with same session cookie recovers session (simulates page reload / backend restart)
            persisted_session_cookie = browser_a.cookies.get(SESSION_COOKIE_NAME)
            with TestClient(app) as reloaded:
                reloaded.cookies.set(SESSION_COOKIE_NAME, persisted_session_cookie or "")
                reloaded.cookies.set(CSRF_COOKIE_NAME, csrf_2)
                me_reload = reloaded.get("/api/v1/auth/me")
                assert me_reload.status_code == 200
                assert me_reload.json()["email"] == email_a

                # Concurrent Org B browser session cannot read Org A's building
                with TestClient(app) as browser_b:
                    reg_b = browser_b.post(
                        "/api/v1/auth/register",
                        headers={"X-Auth-Transport": "cookie"},
                        json={
                            "email": email_b,
                            "password": "StrongPassword!123",
                            "full_name": "Cookie Owner B",
                            "organization_name": f"Cookie Org B {suffix}",
                        },
                    )
                    assert reg_b.status_code == 200
                    user_ids.append(reg_b.json()["user"]["id"])
                    org_ids.append(reg_b.json()["user"]["org_id"])
                    assert browser_b.get(f"/api/v1/buildings/{bld_a}").status_code == 403

                # Logout revokes server-side JWT jti AND clears cookies
                out = browser_a.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_2})
                assert out.status_code == 200

                # Replaying revoked cookie on a new client is rejected with 401
                assert reloaded.get("/api/v1/buildings").status_code == 401

        # Expired cookie token is rejected 401
        expired = create_access_token(
            user_id="usr_exp", email="exp@energix.test", org_id="org_exp", role="owner", expires_minutes=-5
        )
        with TestClient(app) as exp_client:
            exp_client.cookies.set(SESSION_COOKIE_NAME, expired)
            assert exp_client.get("/api/v1/auth/me").status_code == 401

        # Bearer API client backward compatibility remains intact
        with TestClient(app) as api_client:
            login_bearer = api_client.post(
                "/api/v1/auth/login",
                json={"email": email_a, "password": "StrongPassword!123"},
            )
            assert login_bearer.status_code == 200
            tok = login_bearer.json()["access_token"]
            assert api_client.get("/api/v1/buildings", headers={"Authorization": f"Bearer {tok}"}).status_code == 200

    finally:
        url = (os.getenv("ENERGIX_TEST_DATABASE_URL") or os.getenv("ENERGIX_DATABASE_URL") or "").strip()
        factory = sessionmaker(bind=build_engine(url), autoflush=False, expire_on_commit=False)
        with db_session(factory) as s:
            s.query(Building).filter(Building.building_id == bld_a).delete(synchronize_session=False)
            if org_ids:
                s.query(AuditEvent).filter(AuditEvent.organization_id.in_(org_ids)).delete(synchronize_session=False)
                s.query(TariffSetting).filter(TariffSetting.organization_id.in_(org_ids)).delete(synchronize_session=False)
                s.query(OrganizationMember).filter(OrganizationMember.organization_id.in_(org_ids)).delete(
                    synchronize_session=False
                )
                s.query(Organization).filter(Organization.id.in_(org_ids)).delete(synchronize_session=False)
            if user_ids:
                s.query(User).filter(User.id.in_(user_ids)).delete(synchronize_session=False)


def test_stage1_secure_cookie_flag_for_production_and_https(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENERGIX_ENV", "production")
    monkeypatch.setenv("ENERGIX_JWT_SECRET", "prod-test-secret-key-at-least-32-bytes!!")
    with TestClient(app) as client:
        # Even invalid credentials won't leak tokens; test HTTPS headers / cookie policy helper directly
        from starlette.requests import Request as StarletteRequest
        from api.v1_routes import _should_use_secure_cookie

        req = StarletteRequest({"type": "http", "method": "POST", "path": "/", "headers": [], "scheme": "http", "server": ("127.0.0.1", 8000)})
        assert _should_use_secure_cookie(req) is True

        monkeypatch.setenv("ENERGIX_ENV", "development")
        req_https = StarletteRequest(
            {
                "type": "http",
                "method": "POST",
                "path": "/",
                "headers": [(b"x-forwarded-proto", b"https")],
                "scheme": "http",
                "server": ("127.0.0.1", 8000),
            }
        )
        assert _should_use_secure_cookie(req_https) is True
        assert _should_use_secure_cookie(req) is False

        # LAN / Tailscale HTTP hosts in local development must omit Secure so browsers store cookies over http://<LAN-IP>:5173
        for lan_host in ("172.16.167.51", "192.168.1.42", "100.81.111.40", "172.23.144.1"):
            req_lan_http = StarletteRequest(
                {
                    "type": "http",
                    "method": "POST",
                    "path": "/api/v1/auth/login",
                    "headers": [(b"host", f"{lan_host}:5173".encode("ascii"))],
                    "scheme": "http",
                    "server": (lan_host, 5173),
                }
            )
            assert _should_use_secure_cookie(req_lan_http) is False

        # Non-local / public hosts must still enforce Secure=True even in dev HTTP
        req_public = StarletteRequest(
            {
                "type": "http",
                "method": "POST",
                "path": "/api/v1/auth/login",
                "headers": [(b"host", b"app.energix.ai")],
                "scheme": "http",
                "server": ("app.energix.ai", 80),
            }
        )
        assert _should_use_secure_cookie(req_public) is True

        # Staging must always enforce Secure=True even for LAN IPs
        monkeypatch.setenv("ENERGIX_ENV", "staging")
        assert _should_use_secure_cookie(req_lan_http) is True
