"""Centralized configuration and validation for real-time ENERGIX AI services."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from recommend import config as recommend_config

DEFAULT_ALLOWED_ORIGINS: tuple[str, ...] = (
    "http://localhost:8501",
    "http://127.0.0.1:8501",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
)

SUPPORTED_MODES: frozenset[str] = frozenset({"historical", "replay", "live"})
DYNAMIC_MODES: frozenset[str] = frozenset({"replay", "live"})


def _parse_bool(raw: str | None, default: bool, name: str) -> bool:
    if raw is None or not raw.strip():
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Invalid boolean value for {name}: {raw!r}")


def _parse_int(raw: str | None, default: int, name: str, *, minimum: int, maximum: int) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid integer value for {name}: {raw!r}") from exc
    if value < minimum or value > maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}, got {value}")
    return value


def _parse_float(raw: str | None, default: float, name: str, *, minimum: float, maximum: float) -> float:
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid numeric value for {name}: {raw!r}") from exc
    if value < minimum or value > maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}, got {value}")
    return value


def _parse_origins(environ: Mapping[str, str]) -> tuple[str, ...]:
    raw = environ.get("ENERGIX_ALLOWED_ORIGINS")
    if raw is None or not raw.strip():
        raw = environ.get("ENERGIX_CORS_ORIGINS", "")
    if not raw.strip():
        return DEFAULT_ALLOWED_ORIGINS
    origins = tuple(item.strip() for item in raw.split(",") if item.strip())
    if not origins:
        return DEFAULT_ALLOWED_ORIGINS
    if "*" in origins:
        raise ValueError("Wildcard '*' is not allowed in ENERGIX_ALLOWED_ORIGINS.")
    return origins


@dataclass(frozen=True)
class RealtimeConfig:
    """Validated runtime settings for real-time ingestion, inference, replay, and security."""

    db_path: Path = Path("runtime/energix.sqlite3")
    api_key: str = ""
    enable_live_ingestion: bool = True
    enable_replay: bool = True
    local_dev_override: bool = False
    max_batch_size: int = 5000
    max_request_bytes: int = 2_097_152
    stale_threshold_minutes: int = 90
    min_history_hours: int = 192
    replay_speed: float = 24.0
    scheduler_enabled: bool = True
    allowed_origins: tuple[str, ...] = DEFAULT_ALLOWED_ORIGINS
    tariff_inr_per_kwh: float = recommend_config.ELECTRICITY_TARIFF_INR_PER_KWH
    carbon_factor: float = recommend_config.CO2_EMISSION_FACTOR_KG_PER_KWH

    @property
    def auth_configured(self) -> bool:
        """Return True when a non-empty API key or explicit local override is set."""
        return bool(self.api_key) or self.local_dev_override

    def safe_summary(self) -> dict[str, object]:
        """Return configuration flags safe to expose in diagnostics without secrets."""
        return {
            "db_path": str(self.db_path),
            "api_key_configured": bool(self.api_key),
            "local_dev_override": self.local_dev_override,
            "enable_live_ingestion": self.enable_live_ingestion,
            "enable_replay": self.enable_replay,
            "scheduler_enabled": self.scheduler_enabled,
            "max_batch_size": self.max_batch_size,
            "max_request_bytes": self.max_request_bytes,
            "stale_threshold_minutes": self.stale_threshold_minutes,
            "min_history_hours": self.min_history_hours,
            "replay_speed": self.replay_speed,
            "tariff_inr_per_kwh": self.tariff_inr_per_kwh,
            "carbon_factor": self.carbon_factor,
        }


def load_config(environ: Mapping[str, str] | None = None) -> RealtimeConfig:
    """Load and validate RealtimeConfig from an environment mapping."""
    env = os.environ if environ is None else environ
    raw_db = (env.get("ENERGIX_DB_PATH") or "runtime/energix.sqlite3").strip()
    if not raw_db:
        raise ValueError("ENERGIX_DB_PATH cannot be empty.")

    api_key = (env.get("ENERGIX_API_KEY") or "").strip()

    return RealtimeConfig(
        db_path=Path(raw_db),
        api_key=api_key,
        enable_live_ingestion=_parse_bool(env.get("ENERGIX_ENABLE_LIVE_INGESTION"), True, "ENERGIX_ENABLE_LIVE_INGESTION"),
        enable_replay=_parse_bool(env.get("ENERGIX_ENABLE_REPLAY"), True, "ENERGIX_ENABLE_REPLAY"),
        local_dev_override=_parse_bool(env.get("ENERGIX_LOCAL_DEV_OVERRIDE"), False, "ENERGIX_LOCAL_DEV_OVERRIDE"),
        max_batch_size=_parse_int(env.get("ENERGIX_MAX_BATCH_SIZE"), 5000, "ENERGIX_MAX_BATCH_SIZE", minimum=1, maximum=50000),
        max_request_bytes=_parse_int(env.get("ENERGIX_MAX_REQUEST_BYTES"), 2_097_152, "ENERGIX_MAX_REQUEST_BYTES", minimum=1024, maximum=26_214_400),
        stale_threshold_minutes=_parse_int(env.get("ENERGIX_STALE_THRESHOLD_MINUTES"), 90, "ENERGIX_STALE_THRESHOLD_MINUTES", minimum=1, maximum=10080),
        min_history_hours=_parse_int(env.get("ENERGIX_MIN_HISTORY_HOURS"), 192, "ENERGIX_MIN_HISTORY_HOURS", minimum=24, maximum=8760),
        replay_speed=_parse_float(env.get("ENERGIX_REPLAY_SPEED"), 24.0, "ENERGIX_REPLAY_SPEED", minimum=0.1, maximum=5000.0),
        scheduler_enabled=_parse_bool(env.get("ENERGIX_SCHEDULER_ENABLED"), True, "ENERGIX_SCHEDULER_ENABLED"),
        allowed_origins=_parse_origins(env),
        tariff_inr_per_kwh=_parse_float(env.get("ENERGIX_TARIFF_INR_PER_KWH"), recommend_config.ELECTRICITY_TARIFF_INR_PER_KWH, "ENERGIX_TARIFF_INR_PER_KWH", minimum=0.01, maximum=1000.0),
        carbon_factor=_parse_float(env.get("ENERGIX_CARBON_FACTOR"), recommend_config.CO2_EMISSION_FACTOR_KG_PER_KWH, "ENERGIX_CARBON_FACTOR", minimum=0.0, maximum=10.0),
    )
