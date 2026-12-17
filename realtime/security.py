"""Authentication, input sanitization, payload bounds, and secret-redaction helpers."""

from __future__ import annotations

import hmac
import logging
import re
from collections.abc import Iterable

from fastapi import HTTPException, status

from realtime.config import RealtimeConfig

logger = logging.getLogger(__name__)

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_identifier(value: str, field_name: str = "building_id") -> str:
    """Validate an identifier (e.g., building_id) against traversal and injection characters."""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    cleaned = value.strip()
    if not cleaned or ".." in cleaned or not _SAFE_ID_RE.match(cleaned):
        raise ValueError(
            f"Invalid {field_name} '{value}'. Allowed: 1-64 characters [A-Za-z0-9_.-], no '..'."
        )
    return cleaned


def redact_secrets(text: str, secrets: Iterable[str]) -> str:
    """Mask any non-empty configured secret values before logging or returning text."""
    result = text
    for secret in secrets:
        if secret and len(secret) >= 3:
            result = result.replace(secret, "[REDACTED]")
    return result


def verify_api_key(provided_key: str | None, config: RealtimeConfig) -> None:
    """Enforce constant-time X-API-Key authentication on protected operations.

    Raises:
        HTTPException(503): when no API key is configured and explicit local override is disabled.
        HTTPException(401): when a configured API key does not match the provided header.
    """
    expected = config.api_key
    if not expected:
        if config.local_dev_override:
            logger.warning(
                "Protected endpoint accessed via explicit ENERGIX_LOCAL_DEV_OVERRIDE without ENERGIX_API_KEY."
            )
            return
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Protected operation disabled: ENERGIX_API_KEY is not configured. "
                "Set ENERGIX_API_KEY (or explicitly opt in via ENERGIX_LOCAL_DEV_OVERRIDE=true for local dev)."
            ),
        )

    if provided_key is None or not provided_key.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-API-Key header.",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    if not hmac.compare_digest(provided_key.strip().encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid X-API-Key header.",
            headers={"WWW-Authenticate": "ApiKey"},
        )


def enforce_request_size(content_length_header: str | None, payload_size: int | None, config: RealtimeConfig) -> None:
    """Reject payloads exceeding configured max_request_bytes with HTTP 413."""
    if content_length_header is not None:
        try:
            declared = int(content_length_header)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Content-Length header.",
            ) from exc
        if declared > config.max_request_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Request body exceeds maximum allowed size ({config.max_request_bytes} bytes).",
            )
    if payload_size is not None and payload_size > config.max_request_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Request body exceeds maximum allowed size ({config.max_request_bytes} bytes).",
        )


def require_content_type(content_type: str | None, allowed_prefixes: tuple[str, ...]) -> None:
    """Validate Content-Type media type against allowed prefixes."""
    if not content_type:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Content-Type must be one of: {', '.join(allowed_prefixes)}.",
        )
    media_type = content_type.split(";", 1)[0].strip().lower()
    if media_type not in allowed_prefixes:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported Content-Type '{media_type}'. Expected one of: {', '.join(allowed_prefixes)}.",
        )


def strip_control_chars(value: str) -> str:
    """Remove non-printable ASCII control characters from user-supplied labels."""
    return _CONTROL_CHAR_RE.sub("", value).strip()
