"""Tests for realtime configuration and security foundation (Phase 2)."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from realtime.config import load_config
from realtime.security import (
    enforce_request_size,
    redact_secrets,
    require_content_type,
    sanitize_identifier,
    verify_api_key,
)


def test_load_config_defaults_and_validation() -> None:
    cfg = load_config({})
    assert cfg.api_key == ""
    assert cfg.local_dev_override is False
    assert cfg.min_history_hours == 192
    assert cfg.stale_threshold_minutes == 90
    assert cfg.tariff_inr_per_kwh == 8.0
    assert cfg.carbon_factor == 0.71
    assert "*" not in cfg.allowed_origins

    with pytest.raises(ValueError, match="Wildcard"):
        load_config({"ENERGIX_ALLOWED_ORIGINS": "*"})

    with pytest.raises(ValueError, match="ENERGIX_MIN_HISTORY_HOURS"):
        load_config({"ENERGIX_MIN_HISTORY_HOURS": "5"})

    with pytest.raises(ValueError, match="Invalid boolean"):
        load_config({"ENERGIX_LOCAL_DEV_OVERRIDE": "maybe"})


def test_api_key_authentication_and_local_override() -> None:
    unconfigured = load_config({})
    with pytest.raises(HTTPException) as exc:
        verify_api_key("anything", unconfigured)
    assert exc.value.status_code == 503

    override_cfg = load_config({"ENERGIX_LOCAL_DEV_OVERRIDE": "true"})
    verify_api_key(None, override_cfg)

    protected = load_config({"ENERGIX_API_KEY": "super-secret-key-123"})
    with pytest.raises(HTTPException) as missing_exc:
        verify_api_key(None, protected)
    assert missing_exc.value.status_code == 401

    with pytest.raises(HTTPException) as wrong_exc:
        verify_api_key("wrong-key", protected)
    assert wrong_exc.value.status_code == 401

    verify_api_key("super-secret-key-123", protected)
    summary = protected.safe_summary()
    assert summary["api_key_configured"] is True
    assert "super-secret-key-123" not in str(summary)
    assert "[REDACTED]" in redact_secrets("failed key super-secret-key-123", [protected.api_key])


def test_identifier_size_and_content_type_checks() -> None:
    assert sanitize_identifier("Hog_education_Casandra") == "Hog_education_Casandra"
    for bad in ["", "../etc/passwd", "B1;DROP", "a/b", "bad space"]:
        with pytest.raises(ValueError):
            sanitize_identifier(bad)

    cfg = load_config({"ENERGIX_MAX_REQUEST_BYTES": "1024"})
    enforce_request_size("512", 512, cfg)
    with pytest.raises(HTTPException) as size_exc:
        enforce_request_size("2048", None, cfg)
    assert size_exc.value.status_code == 413

    require_content_type("application/json; charset=utf-8", ("application/json",))
    with pytest.raises(HTTPException) as ct_exc:
        require_content_type("text/plain", ("application/json",))
    assert ct_exc.value.status_code == 415
