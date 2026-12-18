"""Deterministic tests for server-side reverse geocoding proxy security, validation, and error handling."""

from __future__ import annotations

import json
import logging
import socket
import urllib.error
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from api import location_routes
from api.main import app

client = TestClient(app)


class _FakeResp:
    def __init__(self, payload: Any, status_code: int = 200, raw_bytes: bytes | None = None) -> None:
        self._payload = payload
        self.status = status_code
        self._raw = raw_bytes

    def read(self) -> bytes:
        if self._raw is not None:
            return self._raw
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self) -> _FakeResp:
        return self

    def __exit__(self, *args: Any) -> None:
        return None


def _auth_headers() -> dict[str, str]:
    tag = uuid.uuid4().hex[:8]
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"loc-{tag}@energix.test",
            "password": "TestPassword!123",
            "full_name": "Location Tester",
            "organization_name": f"Loc Org {tag}",
        },
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture(autouse=True)
def _reset_rate_and_dedup(monkeypatch: pytest.MonkeyPatch) -> None:
    location_routes._RATE_BUCKETS.clear()
    location_routes._RECENT_RESULTS.clear()
    monkeypatch.setenv("ENERGIX_GEOCODE_RATE_LIMIT_PER_MIN", "30")


def test_reverse_geocode_requires_auth_and_validates_inputs(monkeypatch: pytest.MonkeyPatch) -> None:
    unauth = client.post("/api/v1/location/reverse-geocode", json={"latitude": 12.97, "longitude": 77.59})
    assert unauth.status_code == 401

    headers = _auth_headers()
    bad_payloads = [
        {"latitude": "12.97", "longitude": 77.59},
        {"latitude": True, "longitude": 77.59},
        {"latitude": 91.0, "longitude": 77.59},
        {"latitude": -91.0, "longitude": 77.59},
        {"latitude": 12.97, "longitude": 181.0},
        {"latitude": 12.97, "longitude": -181.0},
        {"latitude": 12.97},
        {"latitude": 12.97, "longitude": 77.59, "unexpected": "x"},
    ]
    for payload in bad_payloads:
        res = client.post("/api/v1/location/reverse-geocode", headers=headers, json=payload)
        assert res.status_code == 422, f"Expected 422 for {payload}, got {res.status_code}"

    # Reject non-finite strings via raw JSON body
    nan_res = client.post(
        "/api/v1/location/reverse-geocode",
        headers={**headers, "Content-Type": "application/json"},
        content=b'{"latitude": NaN, "longitude": 77.59}',
    )
    assert nan_res.status_code == 422


def test_reverse_geocode_missing_key_returns_503_without_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOOGLE_GEOCODING_API_KEY", raising=False)
    headers = _auth_headers()
    res = client.post("/api/v1/location/reverse-geocode", headers=headers, json={"latitude": 12.9716, "longitude": 77.5946})
    assert res.status_code == 503
    assert "not configured" in res.json()["detail"].lower()


def test_reverse_geocode_success_coarse_and_no_secret_or_coord_logs(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    secret = "fake-google-secret-value-xyz"
    monkeypatch.setenv("GOOGLE_GEOCODING_API_KEY", secret)
    caplog.set_level(logging.INFO)

    captured_urls: list[str] = []

    def _fake_urlopen(req: Any, timeout: float = 6.0) -> _FakeResp:
        captured_urls.append(req.full_url)
        return _FakeResp(
            {
                "status": "OK",
                "results": [
                    {
                        "formatted_address": "123 Private Street, Bengaluru, Karnataka 560001, India",
                        "address_components": [
                            {"long_name": "Bengaluru", "short_name": "Bengaluru", "types": ["locality", "political"]},
                            {"long_name": "Karnataka", "short_name": "KA", "types": ["administrative_area_level_1", "political"]},
                            {"long_name": "India", "short_name": "IN", "types": ["country", "political"]},
                        ],
                    }
                ],
            }
        )

    monkeypatch.setattr(location_routes.urllib.request, "urlopen", _fake_urlopen)
    headers = _auth_headers()
    res = client.post("/api/v1/location/reverse-geocode", headers=headers, json={"latitude": 12.971654, "longitude": 77.594612})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["status"] == "ok"
    assert data["city"] == "Bengaluru"
    assert data["region"] == "Karnataka"
    assert data["country"] == "India"
    assert data["country_code"] == "IN"
    assert data["place_label"] == "Bengaluru, Karnataka, IN"
    # Never expose street address, secret key, or precise coordinates in response or logs
    body_dump = json.dumps(data)
    assert "123 Private Street" not in body_dump
    assert secret not in body_dump
    assert "12.971654" not in caplog.text
    assert secret not in caplog.text
    assert captured_urls and captured_urls[0].startswith(location_routes.GOOGLE_GEOCODE_ENDPOINT)


@pytest.mark.parametrize(
    ("google_status", "expected_http"),
    [
        ("ZERO_RESULTS", 200),
        ("OVER_QUERY_LIMIT", 429),
        ("REQUEST_DENIED", 502),
        ("INVALID_REQUEST", 400),
        ("UNKNOWN_ERROR", 502),
    ],
)
def test_reverse_geocode_provider_status_mappings(
    monkeypatch: pytest.MonkeyPatch, google_status: str, expected_http: int
) -> None:
    monkeypatch.setenv("GOOGLE_GEOCODING_API_KEY", "test-key-secret")
    monkeypatch.setattr(
        location_routes.urllib.request,
        "urlopen",
        lambda req, timeout=6.0: _FakeResp({"status": google_status, "results": []}),
    )
    headers = _auth_headers()
    res = client.post("/api/v1/location/reverse-geocode", headers=headers, json={"latitude": 12.34, "longitude": 56.78})
    assert res.status_code == expected_http
    if expected_http == 200:
        assert res.json()["status"] == "zero_results"
    else:
        assert "test-key-secret" not in res.text


def test_reverse_geocode_network_timeout_malformed_and_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "secret-api-key-redact-me"
    monkeypatch.setenv("GOOGLE_GEOCODING_API_KEY", secret)
    headers = _auth_headers()

    # 1. Timeout -> 504
    monkeypatch.setattr(
        location_routes.urllib.request,
        "urlopen",
        lambda req, timeout=6.0: (_ for _ in ()).throw(socket.timeout("timed out")),
    )
    assert client.post("/api/v1/location/reverse-geocode", headers=headers, json={"latitude": 10.1, "longitude": 20.1}).status_code == 504

    # 2. Network error with secret in reason -> 502 & secret stripped
    monkeypatch.setattr(
        location_routes.urllib.request,
        "urlopen",
        lambda req, timeout=6.0: (_ for _ in ()).throw(urllib.error.URLError(f"connection failed key={secret}")),
    )
    net_res = client.post("/api/v1/location/reverse-geocode", headers=headers, json={"latitude": 10.2, "longitude": 20.2})
    assert net_res.status_code == 502
    assert secret not in net_res.text

    # 3. Malformed JSON -> 502
    monkeypatch.setattr(
        location_routes.urllib.request,
        "urlopen",
        lambda req, timeout=6.0: _FakeResp(None, raw_bytes=b"{not-valid-json"),
    )
    assert client.post("/api/v1/location/reverse-geocode", headers=headers, json={"latitude": 10.3, "longitude": 20.3}).status_code == 502

    # 4. Rate limit enforced per actor
    location_routes._RATE_BUCKETS.clear()
    monkeypatch.setenv("ENERGIX_GEOCODE_RATE_LIMIT_PER_MIN", "3")
    monkeypatch.setattr(
        location_routes.urllib.request,
        "urlopen",
        lambda req, timeout=6.0: _FakeResp({"status": "ZERO_RESULTS", "results": []}),
    )
    for i in range(3):
        ok = client.post(
            "/api/v1/location/reverse-geocode",
            headers={**headers, "X-Forwarded-For": f"10.0.0.{i + 1}"},
            json={"latitude": 11.0 + i, "longitude": 21.0},
        )
        assert ok.status_code == 200
    limited = client.post(
        "/api/v1/location/reverse-geocode",
        headers={**headers, "X-Forwarded-For": "198.51.100.99"},
        json={"latitude": 15.0, "longitude": 25.0},
    )
    assert limited.status_code == 429


def test_reverse_geocode_422_redacts_coordinates_while_other_routes_keep_contract() -> None:
    headers = _auth_headers()
    # Partial coordinate payload -> 422 must NEVER echo back supplied latitude/longitude values
    partial_res = client.post("/api/v1/location/reverse-geocode", headers=headers, json={"latitude": 12.971654})
    assert partial_res.status_code == 422
    assert "12.971654" not in partial_res.text

    oob_res = client.post(
        "/api/v1/location/reverse-geocode",
        headers=headers,
        json={"latitude": 12.971654, "longitude": 999.1234},
    )
    assert oob_res.status_code == 422
    assert "12.971654" not in oob_res.text
    assert "999.1234" not in oob_res.text
    for item in oob_res.json()["detail"]:
        assert "input" not in item

    # Unrelated API route keeps standard FastAPI 422 validation schema
    other_res = client.post("/api/v1/auth/register", json={"email": "bad-email"})
    assert other_res.status_code == 422
    assert isinstance(other_res.json().get("detail"), list)
    assert "input" in other_res.json()["detail"][0]


def test_rate_bucket_capacity_is_bounded_and_dedup_key_is_hashed(monkeypatch: pytest.MonkeyPatch) -> None:
    for idx in range(location_routes._MAX_RATE_BUCKETS + 50):
        location_routes._enforce_geocode_rate_limit(f"actor-{idx}")
    assert len(location_routes._RATE_BUCKETS) <= location_routes._MAX_RATE_BUCKETS

    monkeypatch.setenv("GOOGLE_GEOCODING_API_KEY", "test-secret")
    monkeypatch.setattr(
        location_routes.urllib.request,
        "urlopen",
        lambda req, timeout=6.0: _FakeResp({"status": "ZERO_RESULTS", "results": []}),
    )
    headers = _auth_headers()
    res = client.post("/api/v1/location/reverse-geocode", headers=headers, json={"latitude": 37.421999, "longitude": -122.084057})
    assert res.status_code == 200
    for key in location_routes._RECENT_RESULTS:
        assert isinstance(key, str) and len(key) == 64
        assert "37.42" not in key and "-122.08" not in key


def test_reverse_geocode_falls_back_to_osm_nominatim_when_google_denied(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_GEOCODING_API_KEY", "test-key-secret")
    seen_urls: list[str] = []

    def _fake_urlopen(req: Any, timeout: float = 6.0) -> _FakeResp:
        seen_urls.append(req.full_url)
        if req.full_url.startswith(location_routes.GOOGLE_GEOCODE_ENDPOINT):
            return _FakeResp({"status": "REQUEST_DENIED", "results": []})
        if req.full_url.startswith(location_routes.NOMINATIM_REVERSE_ENDPOINT):
            return _FakeResp(
                {
                    "display_name": "99 Secret Street, Bengaluru, Karnataka, India",
                    "address": {
                        "road": "99 Secret Street",
                        "city_district": "Bengaluru Central",
                        "city": "Bengaluru",
                        "state": "Karnataka",
                        "country": "India",
                        "country_code": "in",
                    },
                }
            )
        raise AssertionError(f"Unexpected URL: {req.full_url}")

    monkeypatch.setattr(location_routes.urllib.request, "urlopen", _fake_urlopen)
    headers = _auth_headers()
    res = client.post("/api/v1/location/reverse-geocode", headers=headers, json={"latitude": 12.9716, "longitude": 77.5946})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["status"] == "ok"
    assert data["provider"] == "osm_nominatim"
    assert data["city"] == "Bengaluru"
    assert data["region"] == "Karnataka"
    assert data["country"] == "India"
    assert data["country_code"] == "IN"
    assert data["place_label"] == "Bengaluru, Karnataka, IN"
    assert "Secret Street" not in json.dumps(data)
    assert len(seen_urls) == 2
