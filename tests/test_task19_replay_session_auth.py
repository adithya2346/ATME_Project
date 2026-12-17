"""Task 19 backend test: replay endpoints accept authenticated session/role without server API key."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from api.main import app


def test_replay_endpoints_accept_session_role_and_block_viewer(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("ENERGIX_API_KEY", "server-secret-api-key")
    monkeypatch.setenv("ENERGIX_ENABLE_REPLAY", "true")

    with TestClient(app) as client:
        tag = uuid.uuid4().hex[:8]
        # Register owner
        owner_reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"t19_owner_{tag}@example.com",
                "password": "StrongPassword!123",
                "full_name": "T19 Owner",
                "organization_name": f"T19Org_{tag}",
            },
        )
        assert owner_reg.status_code == 200
        owner_hdr = {"Authorization": f"Bearer {owner_reg.json()['access_token']}"}

        # Create viewer user in another org
        viewer_reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"t19_viewer_{tag}@example.com",
                "password": "StrongPassword!123",
                "full_name": "T19 Viewer",
                "organization_name": f"T19ViewerOrg_{tag}",
            },
        )
        assert viewer_reg.status_code == 200
        # Mint viewer JWT via repository helper to verify viewer role rejection
        from db.repository import create_access_token
        v_user = viewer_reg.json()["user"]
        viewer_tok = create_access_token(user_id=v_user["id"], email=v_user["email"], org_id=v_user["org_id"], role="viewer")
        viewer_hdr = {"Authorization": f"Bearer {viewer_tok}"}

        # Unauthenticated separate client still rejected 401
        with TestClient(app) as unauth_client:
            assert unauth_client.post("/replay/pause").status_code == 401

        # Viewer rejected 403
        v_res = client.post("/replay/pause", headers=viewer_hdr)
        assert v_res.status_code == 403, v_res.text

        # Authenticated owner/operator succeeds WITHOUT X-API-Key header
        o_res = client.post("/replay/pause", headers=owner_hdr)
        assert o_res.status_code == 200, o_res.text
