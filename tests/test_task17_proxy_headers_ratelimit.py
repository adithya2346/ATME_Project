"""Task 17 regression tests: trust forwarded headers from Caddy only and verify rate-limit client isolation."""

from __future__ import annotations

import asyncio
from pathlib import Path

from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from api import v1_routes
from api.main import app

REPO_ROOT = Path(__file__).resolve().parents[1]


async def _call_asgi(asgi_app, *, client_ip: str, path: str, headers: list[tuple[bytes, bytes]]) -> tuple[int, bytes]:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": headers,
        "client": (client_ip, 51234),
        "server": ("127.0.0.1", 8000),
    }
    status_code = 0
    body_chunks: list[bytes] = []
    sent_body = False

    async def receive():
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": b'{"email":"nobody@example.com","password":"wrong"}', "more_body": False}
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = int(message["status"])
        elif message["type"] == "http.response.body":
            body_chunks.append(message.get("body", b""))

    await asgi_app(scope, receive, send)
    return status_code, b"".join(body_chunks)


def test_staging_entrypoint_and_compose_trust_caddy_only() -> None:
    entrypoint = (REPO_ROOT / "scripts" / "staging_entrypoint.sh").read_text(encoding="utf-8")
    compose = (REPO_ROOT / "docker-compose.staging.yml").read_text(encoding="utf-8")
    assert "--forwarded-allow-ips" in entrypoint
    assert "172.28.42.10" in entrypoint
    assert "172.28.42.10" in compose
    assert "FORWARDED_ALLOW_IPS" in compose


def test_two_clients_behind_caddy_and_spoofed_xff_rate_limit(monkeypatch) -> None:
    monkeypatch.setenv("ENERGIX_AUTH_RATE_LIMIT_PER_MIN", "3")
    with v1_routes._AUTH_RATE_LOCK:
        v1_routes._AUTH_BUCKETS.clear()

    trusted_app = ProxyHeadersMiddleware(app, trusted_hosts="172.28.42.10,127.0.0.1")
    base_headers = [(b"content-type", b"application/json"), (b"host", b"localhost:8443")]

    async def _run() -> None:
        # Client 1 via Caddy hits limit after 3 requests
        for i in range(3):
            code, _ = await _call_asgi(
                trusted_app,
                client_ip="172.28.42.10",
                path="/api/v1/auth/login",
                headers=[*base_headers, (b"x-forwarded-for", b"203.0.113.10")],
            )
            assert code == 401, f"Attempt {i} expected 401, got {code}"
        code4, _ = await _call_asgi(
            trusted_app,
            client_ip="172.28.42.10",
            path="/api/v1/auth/login",
            headers=[*base_headers, (b"x-forwarded-for", b"203.0.113.10")],
        )
        assert code4 == 429

        # Client 2 via Caddy has an independent bucket -> NOT blocked!
        code_c2, _ = await _call_asgi(
            trusted_app,
            client_ip="172.28.42.10",
            path="/api/v1/auth/login",
            headers=[*base_headers, (b"x-forwarded-for", b"203.0.113.20")],
        )
        assert code_c2 == 401

        # Spoofed header from untrusted direct peer (198.51.100.55) cannot evade its own rate limit bucket
        for spoof in (b"10.0.0.1", b"10.0.0.2", b"10.0.0.3"):
            c, _ = await _call_asgi(
                trusted_app,
                client_ip="198.51.100.55",
                path="/api/v1/auth/login",
                headers=[*base_headers, (b"x-forwarded-for", spoof)],
            )
            assert c == 401
        c_blocked, _ = await _call_asgi(
            trusted_app,
            client_ip="198.51.100.55",
            path="/api/v1/auth/login",
            headers=[*base_headers, (b"x-forwarded-for", b"10.0.0.4")],
        )
        assert c_blocked == 429

        # Spoofed leftmost X-Forwarded-For passed through Caddy uses rightmost untrusted hop (198.51.100.77)
        for left_spoof in ("1.1.1.1, 198.51.100.77", "2.2.2.2, 198.51.100.77", "3.3.3.3, 198.51.100.77"):
            c, _ = await _call_asgi(
                trusted_app,
                client_ip="172.28.42.10",
                path="/api/v1/auth/login",
                headers=[*base_headers, (b"x-forwarded-for", left_spoof.encode("ascii"))],
            )
            assert c == 401
        c_spoof_blocked, _ = await _call_asgi(
            trusted_app,
            client_ip="172.28.42.10",
            path="/api/v1/auth/login",
            headers=[*base_headers, (b"x-forwarded-for", b"4.4.4.4, 198.51.100.77")],
        )
        assert c_spoof_blocked == 429

    asyncio.run(_run())
