"""Server-side reverse geocoding proxy for GPS Location Intelligence (zero key exposure)."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict, deque
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, field_validator

from api.v1_routes import AuthContext, require_auth
from realtime.security import redact_secrets

logger = logging.getLogger(__name__)

location_router = APIRouter(prefix="/api/v1/location", tags=["location"])

GOOGLE_GEOCODE_ENDPOINT = "https://maps.googleapis.com/maps/api/geocode/json"
NOMINATIM_REVERSE_ENDPOINT = "https://nominatim.openstreetmap.org/reverse"
_CONCURRENCY_GUARD = threading.BoundedSemaphore(value=8)
_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_DEDUP_LOCK = threading.Lock()
# Ephemeral in-flight / short dedup map hashed by sha256 (15s TTL, zero raw coordinate retention)
_RECENT_RESULTS: dict[str, tuple[float, dict[str, Any]]] = {}
_DEDUP_TTL_S = 15.0
_MAX_DEDUP_ENTRIES = 64
_MAX_RATE_BUCKETS = 2048


class ReverseGeocodeRequest(BaseModel):
    """Strict reverse-geocoding payload rejecting strings, booleans, non-finite numbers, and extra fields."""

    model_config = ConfigDict(extra="forbid")

    latitude: float
    longitude: float

    @field_validator("latitude", "longitude", mode="before")
    @classmethod
    def _reject_non_numeric_bool_or_string(cls, val: Any) -> float:
        if isinstance(val, (bool, str)) or not isinstance(val, (int, float)):
            raise ValueError("Coordinates must be finite numeric values (booleans and strings rejected).")
        num = float(val)
        if not math.isfinite(num):
            raise ValueError("Coordinates must be finite numbers (NaN and Infinity rejected).")
        return num

    @field_validator("latitude")
    @classmethod
    def _validate_lat_bounds(cls, val: float) -> float:
        if val < -90.0 or val > 90.0:
            raise ValueError("latitude must be between -90 and 90 degrees.")
        return val

    @field_validator("longitude")
    @classmethod
    def _validate_lng_bounds(cls, val: float) -> float:
        if val < -180.0 or val > 180.0:
            raise ValueError("longitude must be between -180 and 180 degrees.")
        return val


class ReverseGeocodeResponse(BaseModel):
    """Coarse privacy-preserving reverse geocode result."""

    status: str
    locality: str | None = None
    city: str | None = None
    region: str | None = None
    country: str | None = None
    country_code: str | None = None
    place_label: str | None = None
    provider: str = "google_geocoding"


def _enforce_geocode_rate_limit(actor_key: str) -> None:
    limit = max(3, int(os.getenv("ENERGIX_GEOCODE_RATE_LIMIT_PER_MIN", "30")))
    now = time.monotonic()
    with _RATE_LOCK:
        if len(_RATE_BUCKETS) > 1024:
            stale_actors = [k for k, vals in _RATE_BUCKETS.items() if not vals or now - vals[-1] > 60.0]
            for k in stale_actors:
                _RATE_BUCKETS.pop(k, None)
        while len(_RATE_BUCKETS) >= _MAX_RATE_BUCKETS and actor_key not in _RATE_BUCKETS:
            oldest_key = min(_RATE_BUCKETS.items(), key=lambda kv: kv[1][-1] if kv[1] else 0.0)[0]
            _RATE_BUCKETS.pop(oldest_key, None)
        dq = _RATE_BUCKETS[actor_key]
        while dq and now - dq[0] > 60.0:
            dq.popleft()
        if len(dq) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Reverse geocoding rate limit exceeded ({limit}/min). Please wait briefly.",
            )
        dq.append(now)


def _extract_coarse_components(results: list[dict[str, Any]]) -> dict[str, str | None]:
    """Extract coarse city/region/country components without street-level address exposure."""
    locality: str | None = None
    city: str | None = None
    region: str | None = None
    country: str | None = None
    country_code: str | None = None

    for item in results:
        for comp in item.get("address_components", []):
            types = set(comp.get("types") or [])
            long_name = str(comp.get("long_name") or "").strip() or None
            short_name = str(comp.get("short_name") or "").strip() or None
            if not locality and ("locality" in types or "postal_town" in types or "sublocality_level_1" in types):
                locality = long_name
            if not city and ("locality" in types or "postal_town" in types or "administrative_area_level_2" in types):
                city = long_name
            if not region and "administrative_area_level_1" in types:
                region = long_name
            if not country and "country" in types:
                country = long_name
                country_code = short_name

    parts = [p for p in (city or locality, region, country_code or country) if p]
    place_label = ", ".join(dict.fromkeys(parts)) if parts else None
    return {
        "locality": locality,
        "city": city or locality,
        "region": region,
        "country": country,
        "country_code": country_code,
        "place_label": place_label,
    }


def _extract_nominatim_coarse_components(payload: dict[str, Any]) -> dict[str, str | None] | None:
    """Extract coarse city/region/country fields from Nominatim without street-level fields."""
    addr = payload.get("address")
    if not isinstance(addr, dict):
        return None
    locality = (
        str(addr.get("city_district") or addr.get("town") or addr.get("village") or addr.get("suburb") or "").strip()
        or None
    )
    city = (
        str(
            addr.get("city")
            or addr.get("town")
            or addr.get("village")
            or addr.get("municipality")
            or addr.get("county")
            or addr.get("state_district")
            or ""
        ).strip()
        or None
    )
    region = str(addr.get("state") or addr.get("region") or addr.get("province") or "").strip() or None
    country = str(addr.get("country") or "").strip() or None
    raw_cc = str(addr.get("country_code") or "").strip().upper()
    country_code = raw_cc or None

    parts = [p for p in (city or locality, region, country_code or country) if p]
    place_label = ", ".join(dict.fromkeys(parts)) if parts else None
    if not any((locality, city, region, country, place_label)):
        return None
    return {
        "locality": locality,
        "city": city or locality,
        "region": region,
        "country": country,
        "country_code": country_code,
        "place_label": place_label,
    }


def _fallback_nominatim_reverse_geocode(lat: float, lng: float, *, timeout_s: float = 6.0) -> ReverseGeocodeResponse | None:
    """Best-effort OpenStreetMap Nominatim fallback when Google Geocoding fails or is denied."""
    params = urllib.parse.urlencode(
        {
            "lat": f"{lat:.6f}",
            "lon": f"{lng:.6f}",
            "format": "jsonv2",
            "zoom": "10",
            "addressdetails": "1",
            "accept-language": "en",
        }
    )
    req = urllib.request.Request(
        f"{NOMINATIM_REVERSE_ENDPOINT}?{params}",
        headers={"User-Agent": "ENERGIX-AI-LocationProxy/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            if getattr(resp, "status", 200) != 200:
                return None
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        logger.warning("Nominatim fallback unavailable (%s)", type(exc).__name__)
        return None

    if not isinstance(payload, dict):
        return None
    coarse = _extract_nominatim_coarse_components(payload)
    if coarse is None:
        return None
    return ReverseGeocodeResponse(status="ok", provider="osm_nominatim", **coarse)


def _call_google_geocoding(lat: float, lng: float, api_key: str, *, timeout_s: float = 6.0) -> dict[str, Any]:
    """Perform bounded fixed-destination HTTPS request to Google Geocoding API."""
    params = urllib.parse.urlencode(
        {
            "latlng": f"{lat:.6f},{lng:.6f}",
            "result_type": "locality|administrative_area_level_1|country",
            "language": "en",
            "key": api_key,
        }
    )
    url = f"{GOOGLE_GEOCODE_ENDPOINT}?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "ENERGIX-AI-LocationProxy/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            if getattr(resp, "status", 200) != 200:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Reverse geocoding upstream returned a non-200 status.",
                )
            raw_text = resp.read().decode("utf-8")
            payload = json.loads(raw_text)
    except HTTPException:
        raise
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Reverse geocoding quota temporarily exceeded.",
            ) from exc
        logger.warning("Reverse geocoding HTTP error code=%s", exc.code)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Reverse geocoding provider HTTP error.",
        ) from exc
    except (TimeoutError, socket.timeout) as exc:
        logger.warning("Reverse geocoding upstream timed out")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Reverse geocoding provider timed out.",
        ) from exc
    except urllib.error.URLError as exc:
        safe_reason = redact_secrets(str(exc.reason), [api_key])
        if isinstance(exc.reason, (TimeoutError, socket.timeout)) or "timed out" in safe_reason.lower():
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Reverse geocoding provider timed out.",
            ) from exc
        logger.warning("Reverse geocoding network failure: %s", safe_reason)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Reverse geocoding provider network unreachable.",
        ) from exc
    except (ValueError, UnicodeDecodeError) as exc:
        logger.warning("Malformed JSON response from reverse geocoding provider")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Malformed response received from reverse geocoding provider.",
        ) from exc

    if not isinstance(payload, dict) or "status" not in payload:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Invalid schema received from reverse geocoding provider.",
        )
    return payload


@location_router.post("/reverse-geocode", response_model=ReverseGeocodeResponse)
def post_reverse_geocode(
    body: ReverseGeocodeRequest,
    ctx: AuthContext = Depends(require_auth),
) -> ReverseGeocodeResponse:
    """Resolve user coordinates to coarse city/region/country without persisting or logging coordinates."""
    # Rate-limit strictly on authenticated actor_id (immune to spoofed IP headers or multi-IP rotation)
    _enforce_geocode_rate_limit(ctx.actor_id)

    api_key = (os.getenv("GOOGLE_GEOCODING_API_KEY") or "").strip()
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google reverse geocoding is not configured on this server.",
        )

    # Short 15s deduplication hashed over rounded 2-dec region so zero raw coordinates sit in memory
    dedup_raw = f"{ctx.actor_id}:{round(body.latitude, 2):.2f},{round(body.longitude, 2):.2f}".encode("utf-8")
    dedup_key = hashlib.sha256(dedup_raw).hexdigest()
    now_mono = time.monotonic()
    with _DEDUP_LOCK:
        # Evict expired entries strictly
        expired = [k for k, (ts, _) in _RECENT_RESULTS.items() if now_mono - ts > _DEDUP_TTL_S]
        for k in expired:
            _RECENT_RESULTS.pop(k, None)
        cached = _RECENT_RESULTS.get(dedup_key)
        if cached is not None:
            return ReverseGeocodeResponse(**cached[1])

    acquired = _CONCURRENCY_GUARD.acquire(timeout=2.0)
    if not acquired:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Reverse geocoding service is busy; please retry.",
        )
    out: dict[str, Any] | None = None
    google_exc: HTTPException | None = None
    try:
        payload = _call_google_geocoding(body.latitude, body.longitude, api_key)
        prov_status = str(payload.get("status", "")).upper()
        if prov_status == "ZERO_RESULTS":
            out = ReverseGeocodeResponse(status="zero_results").model_dump()
        elif prov_status == "OK":
            results = payload.get("results")
            if not isinstance(results, list):
                google_exc = HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Unexpected reverse geocoding results payload.",
                )
            else:
                coarse = _extract_coarse_components(results)
                out = ReverseGeocodeResponse(status="ok", **coarse).model_dump()
        elif prov_status == "OVER_QUERY_LIMIT":
            google_exc = HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Reverse geocoding provider quota exceeded.",
            )
        elif prov_status == "REQUEST_DENIED":
            logger.warning("Google Geocoding API returned REQUEST_DENIED")
            google_exc = HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Reverse geocoding request denied by provider configuration.",
            )
        elif prov_status == "INVALID_REQUEST":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid reverse geocoding coordinates.",
            )
        else:
            logger.warning("Unexpected Google Geocoding status=%s", redact_secrets(prov_status, [api_key]))
            google_exc = HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Reverse geocoding provider returned an unexpected error status.",
            )
    except HTTPException as exc:
        if exc.status_code == status.HTTP_504_GATEWAY_TIMEOUT:
            raise
        google_exc = exc
    finally:
        _CONCURRENCY_GUARD.release()

    if out is None:
        if google_exc is not None and google_exc.status_code in {
            status.HTTP_429_TOO_MANY_REQUESTS,
            status.HTTP_502_BAD_GATEWAY,
        }:
            nom_res = _fallback_nominatim_reverse_geocode(body.latitude, body.longitude)
            if nom_res is not None:
                out = nom_res.model_dump()
            else:
                raise google_exc
        elif google_exc is not None:
            raise google_exc
        else:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Reverse geocoding failed.",
            )

    with _DEDUP_LOCK:
        if len(_RECENT_RESULTS) >= _MAX_DEDUP_ENTRIES:
            oldest = min(_RECENT_RESULTS.items(), key=lambda kv: kv[1][0])[0]
            _RECENT_RESULTS.pop(oldest, None)
        _RECENT_RESULTS[dedup_key] = (time.monotonic(), out)

    return ReverseGeocodeResponse(**out)
