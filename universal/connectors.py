"""Honest gateway connector adapters (HTTP/JSON, MQTT-TCP probe, Modbus-TCP probe) without fabricated telemetry."""

from __future__ import annotations

import ipaddress
import socket
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from typing import Any, Literal

SUPPORTED_PROTOCOLS: frozenset[str] = frozenset({"http_json", "mqtt_tcp", "modbus_tcp"})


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


def _validate_endpoint_host(host: str) -> str:
    clean = host.strip()
    if not clean:
        raise ValueError("Gateway host cannot be empty.")
    try:
        ip = ipaddress.ip_address(clean)
        if ip.is_link_local:
            raise ValueError("Link-local cloud metadata addresses are blocked.")
    except ValueError as exc:
        if "blocked" in str(exc):
            raise
    return clean


def probe_gateway(
    *,
    protocol: Literal["http_json", "mqtt_tcp", "modbus_tcp"],
    endpoint: str,
    timeout_s: float = 2.0,
) -> GatewayProbeResult:
    """Perform an explicit network reachability probe; fail honestly when device/broker is offline."""
    if protocol not in SUPPORTED_PROTOCOLS:
        raise ValueError(f"Unsupported connector protocol '{protocol}'.")

    if protocol == "http_json":
        parsed = urllib.parse.urlparse(endpoint.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("HTTP gateway endpoint requires http:// or https:// URL with hostname.")
        _validate_endpoint_host(parsed.hostname)
        try:
            req = urllib.request.Request(endpoint.strip(), headers={"User-Agent": "ENERGIX-4-GatewayProbe/1.0"})
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                return GatewayProbeResult(
                    protocol=protocol,
                    endpoint=endpoint.strip(),
                    reachable=True,
                    status=f"HTTP_{resp.status}",
                    detail=f"HTTP gateway responded with status {resp.status}.",
                )
        except Exception as exc:
            return GatewayProbeResult(
                protocol=protocol,
                endpoint=endpoint.strip(),
                reachable=False,
                status="UNREACHABLE",
                detail=f"Hardware/HTTP gateway unreachable ({type(exc).__name__}: {exc}). No telemetry simulated.",
            )

    # TCP reachability check for MQTT broker (default 1883) or Modbus-TCP PLC (default 502)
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

    _validate_endpoint_host(host)
    if not (1 <= port <= 65535):
        raise ValueError("Port must be between 1 and 65535.")

    try:
        with socket.create_connection((host, port), timeout=timeout_s):
            return GatewayProbeResult(
                protocol=protocol,
                endpoint=f"{host}:{port}",
                reachable=True,
                status="TCP_CONNECTED",
                detail=f"TCP socket connected to {protocol} endpoint {host}:{port}.",
            )
    except OSError as exc:
        return GatewayProbeResult(
            protocol=protocol,
            endpoint=f"{host}:{port}",
            reachable=False,
            status="UNREACHABLE",
            detail=f"No active {protocol} hardware listener at {host}:{port} ({exc}). No data fabricated.",
        )
