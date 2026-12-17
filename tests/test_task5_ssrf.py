"""Task 5 + Amendment E regression tests: SSRF protection across HTTP, MQTT, Modbus, DNS pinning, redirects, and TLS SNI."""

from __future__ import annotations

import http.client
import socket
import ssl

import pytest

from universal import connectors


def test_blocks_loopback_private_link_local_reserved_unspecified() -> None:
    blocked_hosts = [
        ("http_json", "http://127.0.0.1:8080/health"),
        ("http_json", "http://localhost:8000/"),
        ("http_json", "http://169.254.169.254/latest/meta-data/"),
        ("http_json", "http://10.0.0.1/status"),
        ("http_json", "http://192.168.1.50/api"),
        ("http_json", "http://172.16.0.5/api"),
        ("http_json", "http://0.0.0.0:80/"),
        ("http_json", "http://[::1]:80/"),
        ("mqtt_tcp", "127.0.0.1:1883"),
        ("mqtt_tcp", "10.0.0.5:1883"),
        ("modbus_tcp", "192.168.0.10:502"),
        ("modbus_tcp", "169.254.169.254:502"),
    ]
    for proto, ep in blocked_hosts:
        with pytest.raises(ValueError):
            connectors.probe_gateway(protocol=proto, endpoint=ep, timeout_s=0.5)  # type: ignore[arg-type]


def test_blocks_multi_record_dns_if_any_ip_is_private(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_getaddrinfo(host: str, port: int, *args, **kwargs):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.2", port)),
        ]

    monkeypatch.setattr(connectors.socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(ValueError):
        connectors.probe_gateway(protocol="http_json", endpoint="https://dual.example.com/status", timeout_s=0.5)


def test_lan_allowlist_permits_only_configured_private_cidr(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_create_connection(addr, timeout=None):
        raise OSError("connection refused")

    monkeypatch.setenv("ENERGIX_GATEWAY_LAN_ALLOWLIST", "10.20.0.0/16")
    monkeypatch.setattr(connectors.socket, "create_connection", fake_create_connection)

    # Allowed CIDR -> reaches connect attempt and returns generic UNREACHABLE
    res = connectors.probe_gateway(protocol="modbus_tcp", endpoint="10.20.1.5:502", timeout_s=0.5)
    assert res.reachable is False
    assert res.status == "UNREACHABLE"
    assert "connection refused" not in res.detail.lower()

    # Non-allowlisted private IP -> still blocked
    with pytest.raises(ValueError):
        connectors.probe_gateway(protocol="modbus_tcp", endpoint="192.168.1.5:502", timeout_s=0.5)


def test_https_connects_to_checked_ip_with_original_host_sni_and_no_redirects(monkeypatch: pytest.MonkeyPatch) -> None:
    observed: dict[str, object] = {}

    def fake_getaddrinfo(host: str, port: int, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    class DummySock:
        def settimeout(self, t): pass
        def close(self): pass

    def fake_create_connection(addr, timeout=None):
        observed["connected_ip"] = addr[0]
        observed["connected_port"] = addr[1]
        return DummySock()

    class DummySSLContext:
        check_hostname = True
        verify_mode = ssl.CERT_REQUIRED

        def wrap_socket(self, sock, server_hostname=None):
            observed["sni_hostname"] = server_hostname
            return sock

    class DummyResp:
        status = 302
        def read(self, n=0): return b""

    class DummyHTTPSConn:
        def __init__(self, host, port=443, timeout=None, context=None):
            observed["conn_host"] = host
            self.sock = None

        def request(self, method, path, headers=None):
            observed["req_headers"] = headers or {}

        def getresponse(self):
            return DummyResp()

        def close(self): pass

    monkeypatch.setattr(connectors.socket, "getaddrinfo", fake_getaddrinfo)
    monkeypatch.setattr(connectors.socket, "create_connection", fake_create_connection)
    monkeypatch.setattr(connectors.ssl, "create_default_context", lambda: DummySSLContext())
    monkeypatch.setattr(connectors.http.client, "HTTPSConnection", DummyHTTPSConn)

    res = connectors.probe_gateway(protocol="http_json", endpoint="https://meter.example.com/api/v1", timeout_s=1.0)
    assert observed["connected_ip"] == "93.184.216.34"
    assert observed["connected_port"] == 443
    assert observed["sni_hostname"] == "meter.example.com"
    assert observed["req_headers"]["Host"] == "meter.example.com"  # type: ignore[index]
    # 302 redirect must not be followed
    assert res.status == "HTTP_302"
    assert res.reachable is False
