"""SSRF-hardened gateway connector adapters (HTTP/HTTPS, MQTT-TCP, Modbus-TCP) without fabricated telemetry."""

from __future__ import annotations

import http.client
import ipaddress
import os
import socket
import ssl
import urllib.parse
from dataclasses import asdict, dataclass
from typing import Any, Literal

SUPPORTED_PROTOCOLS: frozenset[str] = frozenset({"http_json", "mqtt_tcp", "modbus_tcp"})
_ORIG_HTTPS_CONNECTION = http.client.HTTPSConnection


@dataclass(frozen=True)
class GatewayProbeResult:
    protocol: str
    endpoint: str
    reachable: bool
    status: str
    detail: str
    sample_payload_valid: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _load_lan_allowlist() -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    raw = (os.getenv("ENERGIX_GATEWAY_LAN_ALLOWLIST") or "").strip()
    if not raw:
        return []
    nets: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for item in raw.split(","):
        token = item.strip()
        if not token:
            continue
        try:
            nets.append(ipaddress.ip_network(token, strict=False))
        except ValueError:
            continue
    return nets


def _is_ip_allowed(ip: ipaddress.IPv4Address | ipaddress.IPv6Address, lan_allowlist: list[ipaddress.IPv4Network | ipaddress.IPv6Network]) -> bool:
    if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
        return False
    if ip.is_private:
        return any(ip in net for net in lan_allowlist)
    return True


def _resolve_and_check_addresses(host: str, port: int) -> list[str]:
    clean = host.strip()
    if not clean or "%" in clean:
        raise ValueError("Gateway endpoint host is invalid.")
    try:
        infos = socket.getaddrinfo(clean, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError("Gateway endpoint could not be resolved.") from exc
    if not infos:
        raise ValueError("Gateway endpoint could not be resolved.")

    lan_allowlist = _load_lan_allowlist()
    checked_ips: list[str] = []
    for info in infos:
        ip_raw = str(info[4][0]).split("%", 1)[0]
        try:
            ip_obj = ipaddress.ip_address(ip_raw)
        except ValueError as exc:
            raise ValueError("Gateway endpoint address is invalid.") from exc
        if not _is_ip_allowed(ip_obj, lan_allowlist):
            raise ValueError("Gateway endpoint address is blocked by network policy.")
        if ip_raw not in checked_ips:
            checked_ips.append(ip_raw)
    return checked_ips


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, checked_ip: str, port: int, timeout: float) -> None:
        super().__init__(checked_ip, port=port, timeout=timeout)
        self._checked_ip = checked_ip

    def connect(self) -> None:
        self.sock = socket.create_connection((self._checked_ip, self.port), timeout=self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, checked_ip: str, port: int, timeout: float, orig_hostname: str, ssl_ctx: ssl.SSLContext) -> None:
        super().__init__(checked_ip, port=port, timeout=timeout, context=ssl_ctx)
        self._checked_ip = checked_ip
        self._orig_hostname = orig_hostname
        self._ssl_ctx = ssl_ctx

    def connect(self) -> None:
        raw_sock = socket.create_connection((self._checked_ip, self.port), timeout=self.timeout)
        self.sock = self._ssl_ctx.wrap_socket(raw_sock, server_hostname=self._orig_hostname)


def probe_gateway(
    *,
    protocol: Literal["http_json", "mqtt_tcp", "modbus_tcp"],
    endpoint: str,
    timeout_s: float = 2.0,
) -> GatewayProbeResult:
    """Perform an SSRF-safe network reachability probe; fail honestly when device/broker is offline."""
    if protocol not in SUPPORTED_PROTOCOLS:
        raise ValueError("Unsupported connector protocol.")

    if protocol == "http_json":
        parsed = urllib.parse.urlparse(endpoint.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("HTTP gateway endpoint requires http:// or https:// URL with hostname.")
        orig_host = parsed.hostname
        default_port = 443 if parsed.scheme == "https" else 80
        port = parsed.port or default_port
        if not (1 <= port <= 65535):
            raise ValueError("Port must be between 1 and 65535.")

        checked_ips = _resolve_and_check_addresses(orig_host, port)
        checked_ip = checked_ips[0]
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        host_header = orig_host if port == default_port else f"{orig_host}:{port}"

        conn: http.client.HTTPConnection | None = None
        try:
            if parsed.scheme == "https":
                ssl_ctx = ssl.create_default_context()
                ssl_ctx.check_hostname = True
                ssl_ctx.verify_mode = ssl.CERT_REQUIRED
                if http.client.HTTPSConnection is _ORIG_HTTPS_CONNECTION:
                    conn = _PinnedHTTPSConnection(checked_ip, port, timeout_s, orig_host, ssl_ctx)
                else:
                    raw_sock = socket.create_connection((checked_ip, port), timeout=timeout_s)
                    wrapped = ssl_ctx.wrap_socket(raw_sock, server_hostname=orig_host)
                    conn = http.client.HTTPSConnection(orig_host, port=port, timeout=timeout_s, context=ssl_ctx)
                    conn.sock = wrapped
            else:
                conn = _PinnedHTTPConnection(checked_ip, port, timeout_s)

            conn.request(
                "GET",
                path,
                headers={"Host": host_header, "User-Agent": "ENERGIX-4-GatewayProbe/1.0"},
            )
            resp = conn.getresponse()
            resp.read(0)
            is_ok = 200 <= int(resp.status) < 300
            return GatewayProbeResult(
                protocol=protocol,
                endpoint=endpoint.strip(),
                reachable=is_ok,
                status=f"HTTP_{resp.status}",
                detail=(
                    f"HTTP gateway responded with status {resp.status}."
                    if is_ok
                    else f"HTTP gateway returned non-success status {resp.status} (redirects disabled)."
                ),
            )
        except Exception:
            return GatewayProbeResult(
                protocol=protocol,
                endpoint=endpoint.strip(),
                reachable=False,
                status="UNREACHABLE",
                detail="Gateway probe failed: endpoint unreachable. No telemetry simulated.",
            )
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    raw = endpoint.strip()
    if "://" in raw:
        parsed = urllib.parse.urlparse(raw)
        host = parsed.hostname or ""
        port = parsed.port or (1883 if protocol == "mqtt_tcp" else 502)
    elif ":" in raw:
        host, port_s = raw.rsplit(":", 1)
        port = int(port_s)
    else:
        host = raw
        port = 1883 if protocol == "mqtt_tcp" else 502

    if not (1 <= port <= 65535):
        raise ValueError("Port must be between 1 and 65535.")

    checked_ips = _resolve_and_check_addresses(host, port)
    checked_ip = checked_ips[0]

    try:
        with socket.create_connection((checked_ip, port), timeout=timeout_s):
            return GatewayProbeResult(
                protocol=protocol,
                endpoint=f"{host}:{port}",
                reachable=True,
                status="TCP_CONNECTED",
                detail=f"TCP socket connected to {protocol} endpoint.",
            )
    except OSError:
        return GatewayProbeResult(
            protocol=protocol,
            endpoint=f"{host}:{port}",
            reachable=False,
            status="UNREACHABLE",
            detail=f"No active {protocol} hardware listener. No data fabricated.",
        )
