"""Phase A10/A11 — Secure multi-organization FastAPI /api/v1 routers backed by PostgreSQL."""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import ipaddress
import json
import math
import os
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from fastapi import APIRouter, BackgroundTasks, Body, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session, sessionmaker

from db.models import (
    AnomalyEvent,
    ApiKeyRecord,
    AuditEvent,
    BackgroundJob,
    Building,
    DatasetRecord,
    EnergyReading,
    ForecastPoint,
    ForecastRun,
    Meter,
    ModelRegistryEntry,
    Organization,
    OrganizationMember,
    RecommendationStatus,
    RevokedToken,
    TariffSetting,
    User,
)
from db.repository import (
    bootstrap_registry_to_postgres,
    create_access_token,
    decode_access_token,
    hash_api_key,
    hash_password,
    ingest_readings_pg,
    promote_model_version,
    verify_password,
)
from db.session import build_engine, check_postgres_ready, get_database_url, init_schema_direct
from realtime.config import load_config
from realtime.runtime_health import get_runtime_health
from realtime.security import sanitize_identifier
from realtime.time_utils import TimestampValidationError, format_local, format_utc, parse_live_timestamp, resolve_timezone, validate_origin_and_build_targets
from universal.anomaly import detect_anomalies
from universal.classification import CATEGORIES, CLASSIFIER_PATH, classify_building_load
from universal.connectors import probe_gateway
from universal.consumption import analyze_consumption
from universal.forecasting import UNIVERSAL_FEATURE_COLUMNS, UniversalForecaster, compute_universal_features_for_building
from universal.importer import list_historical_catalog, run_historical_import
from universal.industrial import compute_industrial_facility_analytics
from universal.optimization import TariffConfig, generate_domain_recommendations
from universal.personalization import PERSONALIZED_DIR, assess_building_eligibility, personalize_and_evaluate_building, rollback_personalized_model
from universal.preprocessing import normalize_power_to_energy
from universal.provenance import resolve_server_provenance_class
from universal.reports import assemble_building_report, render_report_html

v1_router = APIRouter(prefix="/api/v1", tags=["v1-universal"])

_PG_LOCK = threading.Lock()
_PG_ENGINES: dict[str, Any] = {}
_PG_FACTORIES: dict[str, sessionmaker[Session]] = {}
_PG_BOOTSTRAPPED: set[str] = set()
_UNIVERSAL_FORECASTER = UniversalForecaster()
# Process-local in-memory rate-limit buckets.
# Single-worker deployment constraint (--workers 1) is required so per-IP windows stay coherent
# until replaced by a shared external store (e.g., Redis) for multi-worker horizontal scaling.
_AUTH_RATE_LOCK = threading.Lock()
_AUTH_BUCKETS: dict[str, deque[float]] = defaultdict(deque)

VALID_API_KEY_SCOPES: frozenset[str] = frozenset(
    {"read", "ingest", "forecast", "train", "probe", "analyze", "admin"}
)
ROLE_SCOPES: dict[str, frozenset[str]] = {
    "owner": VALID_API_KEY_SCOPES,
    "admin": VALID_API_KEY_SCOPES,
    "operator": frozenset({"read", "ingest", "forecast", "train", "probe", "analyze"}),
    "member": frozenset({"read", "ingest", "forecast", "train", "probe", "analyze"}),
    "viewer": frozenset({"read"}),
}


def enforce_endpoint_rate_limit(
    request: Request,
    *,
    bucket: str,
    env_var: str,
    default_limit: int,
    label: str = "requests",
) -> None:
    """Enforce sliding 60s per-IP limits using process-local _AUTH_BUCKETS (single-worker deployment limit)."""
    limit = max(1, int(os.getenv(env_var, str(default_limit))))
    client_ip = request.client.host if request.client else "unknown"
    key = f"{bucket}:{client_ip}"
    now = time.monotonic()
    with _AUTH_RATE_LOCK:
        dq = _AUTH_BUCKETS[key]
        while dq and now - dq[0] > 60.0:
            dq.popleft()
        if len(dq) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded ({limit} {label}/minute). Please retry shortly.",
            )
        dq.append(now)


def _enforce_auth_rate_limit(request: Request) -> None:
    enforce_endpoint_rate_limit(
        request,
        bucket="auth",
        env_var="ENERGIX_AUTH_RATE_LIMIT_PER_MIN",
        default_limit=120,
        label="auth requests",
    )


def get_pg_session_factory() -> sessionmaker[Session]:
    """Return a cached SQLAlchemy sessionmaker and ensure PostgreSQL readiness & schema bootstrap."""
    url = get_database_url()
    with _PG_LOCK:
        eng = _PG_ENGINES.get(url)
        if eng is None:
            eng = build_engine(url)
            _PG_ENGINES[url] = eng
            _PG_FACTORIES[url] = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)
        factory = _PG_FACTORIES[url]

    ok, err = check_postgres_ready(eng)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=err or "PostgreSQL database is unavailable. Start PostgreSQL or check ENERGIX_DATABASE_URL.",
        )

    if url not in _PG_BOOTSTRAPPED:
        with _PG_LOCK:
            if url not in _PG_BOOTSTRAPPED:
                init_schema_direct(eng)
                s_boot = factory()
                try:
                    bootstrap_registry_to_postgres(s_boot)
                    s_boot.commit()
                finally:
                    s_boot.close()
                _PG_BOOTSTRAPPED.add(url)

    return factory


def get_pg_session() -> Iterator[Session]:
    """Dependency providing a PostgreSQL session or explicit 503 if PostgreSQL is unreachable."""
    factory = get_pg_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


SESSION_COOKIE_NAME = "energix_session"
CSRF_COOKIE_NAME = "energix_csrf"
_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_DEV_HTTP_HOSTS = {"127.0.0.1", "localhost", "::1", "testserver"}


def _is_production_env() -> bool:
    return (os.getenv("ENERGIX_ENV") or "").strip().lower() == "production"


def _is_dev_lan_ip(host: str) -> bool:
    """Return True for private/loopback/link-local/CGNAT IPs used on local LAN dev URLs."""
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    return not addr.is_global and not addr.is_multicast and not addr.is_unspecified


def _should_use_secure_cookie(request: Request) -> bool:
    """Default Secure=True; dev-only HTTP exception for loopback and private/LAN dev hosts."""
    env_mode = (os.getenv("ENERGIX_ENV") or "").strip().lower()
    if _is_production_env() or env_mode in {"prod", "staging", "stage"}:
        return True
    explicit = (os.getenv("ENERGIX_COOKIE_SECURE") or "").strip().lower()
    if explicit in {"1", "true", "yes"}:
        return True
    if explicit in {"0", "false", "no"}:
        return False
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    if request.url.scheme == "https" or forwarded_proto == "https":
        return True
    host = (request.url.hostname or "").strip().lower().strip("[]").split("%", 1)[0]
    if host in _DEV_HTTP_HOSTS or _is_dev_lan_ip(host):
        return False
    return True


def _set_auth_cookies(response: Response, request: Request, token: str) -> str:
    """Set HttpOnly session cookie + rotatable double-submit CSRF cookie (fixes session fixation)."""
    secure = _should_use_secure_cookie(request)
    csrf_token = secrets.token_urlsafe(32)
    max_age = 240 * 60
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
        max_age=max_age,
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
        max_age=max_age,
    )
    return csrf_token


def _clear_auth_cookies(response: Response, request: Request) -> None:
    secure = _should_use_secure_cookie(request)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/", samesite="lax", secure=secure, httponly=True)
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/", samesite="lax", secure=secure, httponly=False)


class AuthContext(BaseModel):
    actor_id: str
    org_id: str
    role: str
    credential_type: str  # jwt | cookie_jwt | org_api_key | server_api_key
    scopes: list[str] | None = None
    email: str | None = None
    full_name: str | None = None


def require_scope(ctx: AuthContext, scope: str) -> None:
    """Enforce centralized role and API-key scope matrix (fail closed)."""
    if ctx.credential_type == "org_api_key":
        allowed = set(ctx.scopes or [])
    else:
        role_allowed = ROLE_SCOPES.get(ctx.role.lower(), ROLE_SCOPES["viewer"])
        allowed = role_allowed & set(ctx.scopes) if ctx.scopes is not None else role_allowed
    if scope not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Forbidden: '{scope}' permission required (role={ctx.role}).",
        )


def _decode_and_check_jwt(token: str, session: Session) -> dict[str, Any]:
    try:
        claims = decode_access_token(token)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired session token: {exc}",
        ) from exc
    tok_key = str(claims.get("jti") or token)
    tok_hash = hashlib.sha256(tok_key.encode("utf-8")).hexdigest()
    if session.get(RevokedToken, tok_hash) is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session token has been logged out / revoked.",
        )
    return claims


def require_auth(
    request: Request,
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    session: Session = Depends(get_pg_session, scope="function"),
) -> AuthContext:
    """Authenticate caller via Bearer JWT, PostgreSQL/server X-API-Key, or HttpOnly cookie + CSRF."""
    if authorization and authorization.strip().lower().startswith("bearer "):
        token = authorization.strip()[7:].strip()
        claims = _decode_and_check_jwt(token, session)
        role = str(claims.get("role", "viewer")).lower()
        return AuthContext(
            actor_id=str(claims["sub"]),
            org_id=str(claims["org_id"]),
            role=role,
            credential_type="jwt",
            scopes=sorted(ROLE_SCOPES.get(role, ROLE_SCOPES["viewer"])),
            email=str(claims["email"]) if claims.get("email") else None,
        )

    if x_api_key and x_api_key.strip():
        raw_k = x_api_key.strip()
        k_hash = hash_api_key(raw_k)
        key_rec = session.scalar(
            select(ApiKeyRecord).where(ApiKeyRecord.key_hash == k_hash, ApiKeyRecord.is_active.is_(True))
        )
        if key_rec is not None:
            parsed_scopes = sorted(
                s.strip().lower()
                for s in (key_rec.scopes or "").split(",")
                if s.strip().lower() in VALID_API_KEY_SCOPES
            )
            return AuthContext(
                actor_id=key_rec.id,
                org_id=key_rec.organization_id,
                role="operator",
                credential_type="org_api_key",
                scopes=parsed_scopes,
            )
        rt_cfg = load_config()
        if rt_cfg.api_key and hmac.compare_digest(raw_k, rt_cfg.api_key):
            return AuthContext(
                actor_id="server_admin_key",
                org_id="org_default",
                role="admin",
                credential_type="server_api_key",
                scopes=sorted(VALID_API_KEY_SCOPES),
            )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid X-API-Key.")

    cookie_token = (request.cookies.get(SESSION_COOKIE_NAME) or "").strip()
    if cookie_token:
        claims = _decode_and_check_jwt(cookie_token, session)
        if request.method.upper() in _MUTATING_METHODS:
            csrf_cookie = (request.cookies.get(CSRF_COOKIE_NAME) or "").strip()
            csrf_header = (request.headers.get("x-csrf-token") or "").strip()
            if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="CSRF verification failed: missing or invalid X-CSRF-Token.",
                )
        role = str(claims.get("role", "viewer")).lower()
        return AuthContext(
            actor_id=str(claims["sub"]),
            org_id=str(claims["org_id"]),
            role=role,
            credential_type="cookie_jwt",
            scopes=sorted(ROLE_SCOPES.get(role, ROLE_SCOPES["viewer"])),
            email=str(claims["email"]) if claims.get("email") else None,
        )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required: supply valid session cookie, Bearer JWT, or X-API-Key.",
    )


def _get_org_building(session: Session, building_id: str, ctx: AuthContext) -> Building:
    try:
        clean_id = sanitize_identifier(building_id, "building_id")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    bld = session.get(Building, clean_id)
    if bld is None:
        raise HTTPException(status_code=404, detail=f"Building '{clean_id}' not found.")
    if bld.organization_id != ctx.org_id:
        session.add(
            AuditEvent(
                organization_id=ctx.org_id,
                actor_id=ctx.actor_id,
                action="cross_org_building_access",
                resource=clean_id,
                outcome="denied_403",
            )
        )
        raise HTTPException(status_code=403, detail="Forbidden: building belongs to a different organization.")
    return bld


# ------------------------------------------------------------------
# Schemas
# ------------------------------------------------------------------
class RegisterUserRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=128)
    organization_name: str = Field(..., min_length=2, max_length=128)


class LoginRequest(BaseModel):
    email: str
    password: str


class CreateBuildingRequest(BaseModel):
    building_id: str = Field(..., min_length=2, max_length=64)
    display_name: str = Field(..., min_length=2, max_length=128)
    building_category: str = Field("Unknown")
    building_subcategory: str | None = None
    timezone: str = Field("UTC")
    floor_area_m2: float | None = Field(None, gt=0.0)


class CreateMeterRequest(BaseModel):
    meter_id: str = Field(..., min_length=2, max_length=64)
    building_id: str = Field(..., min_length=2, max_length=64)
    meter_name: str = Field(..., min_length=2, max_length=128)
    sampling_interval_seconds: int = Field(3600, ge=1, le=86400)
    unit: str = Field("kwh")
    ingestion_method: str = Field("api_json")


class V1ReadingItem(BaseModel):
    timestamp: str
    value: float = Field(..., ge=0.0, le=1_000_000.0)
    unit: str = Field("kwh")
    interval_duration_seconds: int = Field(3600, ge=1, le=86400)
    temperature_c: float | None = Field(None, ge=-60.0, le=65.0)
    quality_flag: str = Field("ok")


class V1IngestRequest(BaseModel):
    building_id: str
    meter_id: str | None = None
    readings: list[V1ReadingItem] = Field(..., min_length=1, max_length=5000)
    source: str = Field("api_json", min_length=1, max_length=64)
    is_test_data: bool = False


class V1ForecastRequest(BaseModel):
    building_id: str
    origin_utc: str | None = None
    mode: Literal["live", "historical", "replay"] = "live"
    model_family: Literal["auto", "lightgbm", "xgboost"] = "auto"


class TariffUpdateRequest(BaseModel):
    building_id: str | None = None
    tariff_type: str = Field("flat")
    currency: str = Field("INR")
    flat_rate_per_kwh: float = Field(8.0, ge=0.0)
    peak_rate_per_kwh: float | None = Field(None, ge=0.0)
    offpeak_rate_per_kwh: float | None = Field(None, ge=0.0)
    carbon_factor_kg_per_kwh: float = Field(0.71, ge=0.0)
    assumption_source: str = Field("User-configured tariff schedule")


# ------------------------------------------------------------------
# Auth & Organizations
# ------------------------------------------------------------------
@v1_router.get("/health/db")
def v1_health_db(request: Request) -> Any:
    rt = get_runtime_health()
    env_mode = (os.getenv("ENERGIX_ENV") or "development").strip().lower()
    strict_env = env_mode in {"production", "prod", "staging", "stage"}
    session: Session | None = None
    dep_gen = None
    try:
        override = request.app.dependency_overrides.get(get_pg_session)
        if override is not None:
            res = override()
            session = next(res) if hasattr(res, "__next__") else res
        else:
            dep_gen = get_pg_session()
            session = next(dep_gen)
        count_b = session.scalar(select(func.count()).select_from(Building)) or 0
        count_r = session.scalar(select(func.count()).select_from(EnergyReading)) or 0
        db_degraded = bool(rt.get("degraded", False))
        return {
            "database": "postgresql",
            "status": "degraded" if db_degraded else "ok",
            "scheduler_running": bool(rt.get("scheduler_running", False)),
            "degraded": db_degraded,
            "detail": rt.get("detail"),
            "buildings": int(count_b),
            "readings": int(count_r),
        }
    except Exception as exc:
        payload = {
            "database": "unavailable",
            "status": "degraded",
            "scheduler_running": False,
            "degraded": True,
            "detail": rt.get("detail") or (str(exc.detail) if isinstance(exc, HTTPException) else "PostgreSQL database unavailable; scheduler stopped."),
            "buildings": 0,
            "readings": 0,
        }
        return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=payload)
    finally:
        if dep_gen is not None:
            try:
                dep_gen.close()
            except Exception:
                pass


@v1_router.post("/auth/register")
def v1_register(
    body: RegisterUserRequest,
    request: Request,
    response: Response,
    x_auth_transport: str | None = Header(default=None, alias="X-Auth-Transport"),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    _enforce_auth_rate_limit(request)
    email_norm = body.email.strip().lower()
    if session.scalar(select(User).where(User.email == email_norm)) is not None:
        raise HTTPException(status_code=409, detail="Email is already registered.")
    user_id = f"usr_{uuid.uuid4().hex[:12]}"
    org_id = f"org_{uuid.uuid4().hex[:12]}"
    slug = f"{org_id}_{''.join(c for c in body.organization_name.lower() if c.isalnum())[:20]}"

    session.add(Organization(id=org_id, name=body.organization_name.strip(), slug=slug))
    session.add(
        User(
            id=user_id,
            email=email_norm,
            password_hash=hash_password(body.password),
            full_name=body.full_name.strip(),
        )
    )
    session.flush()
    session.add(OrganizationMember(organization_id=org_id, user_id=user_id, role="owner"))
    session.add(
        TariffSetting(
            id=f"tariff_{org_id}",
            organization_id=org_id,
            tariff_type="flat",
            currency="INR",
            flat_rate_per_kwh=8.0,
            carbon_factor_kg_per_kwh=0.71,
            assumption_source="Default illustrative organization tariff (configurable)",
        )
    )
    try:
        token = create_access_token(user_id=user_id, email=email_norm, org_id=org_id, role="owner")
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service misconfigured: set ENERGIX_JWT_SECRET (or ENERGIX_ALLOW_EPHEMERAL_JWT=true in local dev).",
        ) from exc
    csrf_token = _set_auth_cookies(response, request, token)
    user_payload = {
        "id": user_id,
        "email": email_norm,
        "full_name": body.full_name.strip(),
        "org_id": org_id,
        "role": "owner",
    }
    if (x_auth_transport or "").strip().lower() == "cookie":
        return {"token_type": "cookie", "csrf_token": csrf_token, "user": user_payload}
    return {
        "access_token": token,
        "token_type": "bearer",
        "csrf_token": csrf_token,
        "user": user_payload,
    }


@v1_router.post("/auth/login")
def v1_login(
    body: LoginRequest,
    request: Request,
    response: Response,
    x_auth_transport: str | None = Header(default=None, alias="X-Auth-Transport"),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    _enforce_auth_rate_limit(request)
    email_norm = body.email.strip().lower()
    user = session.scalar(select(User).where(User.email == email_norm, User.is_active.is_(True)))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    mem = session.scalar(select(OrganizationMember).where(OrganizationMember.user_id == user.id))
    if mem is None:
        raise HTTPException(status_code=403, detail="User is not assigned to an organization.")
    try:
        token = create_access_token(user_id=user.id, email=user.email, org_id=mem.organization_id, role=mem.role)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service misconfigured: set ENERGIX_JWT_SECRET (or ENERGIX_ALLOW_EPHEMERAL_JWT=true in local dev).",
        ) from exc
    csrf_token = _set_auth_cookies(response, request, token)
    user_payload = {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "org_id": mem.organization_id,
        "role": mem.role,
    }
    if (x_auth_transport or "").strip().lower() == "cookie":
        return {"token_type": "cookie", "csrf_token": csrf_token, "user": user_payload}
    return {
        "access_token": token,
        "token_type": "bearer",
        "csrf_token": csrf_token,
        "user": user_payload,
    }


@v1_router.get("/auth/me")
def v1_me(
    request: Request,
    response: Response,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> AuthContext:
    user_rec = session.get(User, ctx.actor_id) if ctx.credential_type in {"jwt", "cookie_jwt"} else None
    if ctx.credential_type == "cookie_jwt" and not (request.cookies.get(CSRF_COOKIE_NAME) or "").strip():
        response.set_cookie(
            key=CSRF_COOKIE_NAME,
            value=secrets.token_urlsafe(32),
            httponly=False,
            secure=_should_use_secure_cookie(request),
            samesite="lax",
            path="/",
            max_age=240 * 60,
        )
    return AuthContext(
        actor_id=ctx.actor_id,
        org_id=ctx.org_id,
        role=ctx.role,
        credential_type=ctx.credential_type,
        email=user_rec.email if user_rec else ctx.email,
        full_name=user_rec.full_name if user_rec else ctx.full_name,
    )


@v1_router.post("/auth/logout")
def v1_logout(
    request: Request,
    response: Response,
    authorization: str | None = Header(default=None),
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    raw_jwt: str | None = None
    if authorization and authorization.strip().lower().startswith("bearer "):
        raw_jwt = authorization.strip()[7:].strip()
    elif (request.cookies.get(SESSION_COOKIE_NAME) or "").strip():
        raw_jwt = (request.cookies.get(SESSION_COOKIE_NAME) or "").strip()

    if raw_jwt:
        try:
            claims = decode_access_token(raw_jwt)
            tok_key = str(claims.get("jti") or raw_jwt)
            tok_hash = hashlib.sha256(tok_key.encode("utf-8")).hexdigest()
            exp_ts = claims.get("exp")
            exp_dt = datetime.fromtimestamp(float(exp_ts), tz=timezone.utc) if exp_ts else None
            if session.get(RevokedToken, tok_hash) is None:
                session.add(RevokedToken(token_hash=tok_hash, expires_at_utc=exp_dt))
        except Exception:
            pass
    _clear_auth_cookies(response, request)
    return {"status": "logged_out", "actor_id": ctx.actor_id}


@v1_router.post("/auth/api-keys")
def v1_create_api_key(
    name: str = Body(...),
    scopes: list[str] | str = Body(default=["read", "ingest", "forecast"]),
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "admin")
    raw_list = scopes.split(",") if isinstance(scopes, str) else list(scopes)
    cleaned_scopes = sorted({s.strip().lower() for s in raw_list if s.strip()})
    invalid = [s for s in cleaned_scopes if s not in VALID_API_KEY_SCOPES]
    if invalid or not cleaned_scopes:
        raise HTTPException(status_code=400, detail=f"Invalid API key scopes: {invalid or 'empty'}.")
    raw_secret = f"exai_{secrets.token_urlsafe(24)}"
    rec = ApiKeyRecord(
        id=f"key_{uuid.uuid4().hex[:12]}",
        organization_id=ctx.org_id,
        name=name.strip()[:64],
        key_prefix=raw_secret[:10],
        key_hash=hash_api_key(raw_secret),
        scopes=",".join(cleaned_scopes),
    )
    session.add(rec)
    return {
        "id": rec.id,
        "name": rec.name,
        "key_prefix": rec.key_prefix,
        "scopes": cleaned_scopes,
        "api_key": raw_secret,
        "warning": "Store this key securely now; it cannot be displayed again.",
    }


# ------------------------------------------------------------------
# Buildings & Meters
# ------------------------------------------------------------------
@v1_router.get("/buildings")
def v1_list_buildings(
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    blds = session.scalars(
        select(Building).where(Building.organization_id == ctx.org_id).order_by(Building.building_id)
    ).all()
    items = []
    for b in blds:
        cnt = int(
            session.scalar(
                select(func.count()).select_from(EnergyReading).where(
                    EnergyReading.building_id == b.building_id, EnergyReading.is_latest.is_(True)
                )
            )
            or 0
        )
        items.append(
            {
                "building_id": b.building_id,
                "organization_id": b.organization_id,
                "display_name": b.display_name,
                "building_category": b.building_category,
                "building_subcategory": b.building_subcategory,
                "timezone": b.timezone,
                "floor_area_m2": b.floor_area_m2,
                "model_applicable": b.model_applicable,
                "forecasting_level": b.forecasting_level,
                "history_hours": cnt,
            }
        )
    return {"organization_id": ctx.org_id, "buildings": items}


@v1_router.post("/buildings")
def v1_register_building(
    body: CreateBuildingRequest,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "ingest")
    try:
        bid = sanitize_identifier(body.building_id, "building_id")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if session.get(Building, bid) is not None:
        raise HTTPException(status_code=409, detail=f"Building '{bid}' is already registered.")
    cat = body.building_category.strip()
    if cat not in (*CATEGORIES, "Mixed-use", "Unknown"):
        raise HTTPException(status_code=400, detail=f"Unsupported category '{cat}'.")
    try:
        resolve_timezone(body.timezone, mode="live")
    except TimestampValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    bld = Building(
        building_id=bid,
        organization_id=ctx.org_id,
        display_name=body.display_name.strip(),
        building_category=cat,
        building_subcategory=body.building_subcategory,
        timezone=body.timezone.strip(),
        floor_area_m2=body.floor_area_m2,
        model_applicable=True,  # Eligible once >= 24h/192h readings arrive via UniversalForecaster
        forecasting_level=0,
        enabled=True,
    )
    session.add(bld)
    session.add(
        AuditEvent(
            organization_id=ctx.org_id,
            actor_id=ctx.actor_id,
            action="register_building",
            resource=bid,
            outcome="success",
        )
    )
    return {"building_id": bid, "organization_id": ctx.org_id, "building_category": cat, "status": "AWAITING_DATA"}


@v1_router.get("/buildings/{building_id}")
def v1_get_building(
    building_id: str,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    bld = _get_org_building(session, building_id, ctx)
    readings = session.scalars(
        select(EnergyReading)
        .where(EnergyReading.building_id == bld.building_id, EnergyReading.is_latest.is_(True))
        .order_by(EnergyReading.timestamp_utc.asc())
    ).all()
    hist_df = pd.DataFrame(
        [{"timestamp_utc": format_utc(r.timestamp_utc), "energy_kwh": r.energy_kwh} for r in readings]
    )
    elig = assess_building_eligibility(bld.building_id, hist_df)
    return {
        "building_id": bld.building_id,
        "display_name": bld.display_name,
        "organization_id": bld.organization_id,
        "building_category": bld.building_category,
        "timezone": bld.timezone,
        "floor_area_m2": bld.floor_area_m2,
        "eligibility": elig.__dict__,
    }


@v1_router.post("/buildings/{building_id}/classify")
def v1_classify_building(
    building_id: str,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "forecast")
    bld = _get_org_building(session, building_id, ctx)
    if not CLASSIFIER_PATH.exists():
        raise HTTPException(status_code=503, detail="Building classifier artifact missing.")
    readings = session.scalars(
        select(EnergyReading)
        .where(EnergyReading.building_id == bld.building_id, EnergyReading.is_latest.is_(True))
        .order_by(EnergyReading.timestamp_utc.asc())
    ).all()
    if len(readings) < 168:
        return {
            "building_id": bld.building_id,
            "predicted_category": "UNKNOWN",
            "requires_confirmation": True,
            "reason": f"At least 168 hours required for profile classification (have {len(readings)}h).",
        }
    df = pd.DataFrame([{"timestamp_utc": format_utc(r.timestamp_utc), "energy_kwh": r.energy_kwh} for r in readings])
    return {"building_id": bld.building_id, **classify_building_load(df)}


@v1_router.post("/meters")
def v1_register_meter(
    body: CreateMeterRequest,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "ingest")
    bld = _get_org_building(session, body.building_id, ctx)
    mid = sanitize_identifier(body.meter_id, "meter_id")
    if session.get(Meter, mid) is not None:
        raise HTTPException(status_code=409, detail=f"Meter '{mid}' already registered.")
    m = Meter(
        meter_id=mid,
        building_id=bld.building_id,
        organization_id=ctx.org_id,
        meter_name=body.meter_name.strip(),
        sampling_interval_seconds=body.sampling_interval_seconds,
        unit=body.unit.lower(),
        ingestion_method=body.ingestion_method.strip(),
    )
    session.add(m)
    return {"meter_id": mid, "building_id": bld.building_id, "sampling_interval_seconds": m.sampling_interval_seconds, "unit": m.unit}


class GatewayProbeRequest(BaseModel):
    protocol: Literal["http_json", "mqtt_tcp", "modbus_tcp"]
    endpoint: str = Field(..., min_length=3, max_length=256)
    timeout_s: float = Field(2.0, ge=0.2, le=10.0)


@v1_router.post("/meters/gateway-probe")
def v1_probe_meter_gateway(
    request: Request,
    body: GatewayProbeRequest,
    ctx: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    require_scope(ctx, "probe")
    enforce_endpoint_rate_limit(
        request,
        bucket="probe",
        env_var="ENERGIX_PROBE_RATE_LIMIT_PER_MIN",
        default_limit=30,
        label="probe requests",
    )
    try:
        res = probe_gateway(protocol=body.protocol, endpoint=body.endpoint, timeout_s=body.timeout_s)
        return res.to_dict()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@v1_router.get("/meters")
def v1_list_meters(
    building_id: str | None = None,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    stmt = select(Meter).where(Meter.organization_id == ctx.org_id)
    if building_id:
        bld = _get_org_building(session, building_id, ctx)
        stmt = stmt.where(Meter.building_id == bld.building_id)
    rows = session.scalars(stmt.order_by(Meter.meter_id)).all()
    return {
        "meters": [
            {
                "meter_id": r.meter_id,
                "building_id": r.building_id,
                "meter_name": r.meter_name,
                "sampling_interval_seconds": r.sampling_interval_seconds,
                "unit": r.unit,
                "ingestion_method": r.ingestion_method,
            }
            for r in rows
        ]
    }


# ------------------------------------------------------------------
# Readings Ingestion & Inspection (PostgreSQL)
# ------------------------------------------------------------------
@v1_router.post("/readings")
def v1_ingest_readings(
    body: V1IngestRequest,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "ingest")
    bld = _get_org_building(session, body.building_id, ctx)
    norm_rows: list[dict[str, Any]] = []
    for idx, item in enumerate(body.readings):
        try:
            ts_utc = parse_live_timestamp(item.timestamp, bld.timezone)
        except TimestampValidationError as exc:
            raise HTTPException(status_code=400, detail=f"Row {idx}: {exc}") from exc
        kwh_s, kw_s = normalize_power_to_energy(
            pd.Series([item.value]),
            unit=item.unit,
            interval_duration_seconds=item.interval_duration_seconds,
        )
        if pd.isna(kwh_s.iloc[0]):
            raise HTTPException(status_code=400, detail=f"Row {idx}: invalid energy/power value.")
        norm_rows.append(
            {
                "timestamp_utc": ts_utc,
                "interval_duration_seconds": item.interval_duration_seconds,
                "energy_kwh": float(kwh_s.iloc[0]),
                "average_power_kw": float(kw_s.iloc[0]),
                "temperature_c": item.temperature_c,
                "quality_flag": "test_data" if body.is_test_data else item.quality_flag,
            }
        )

    prov_class = resolve_server_provenance_class(
        mode="live",
        credential_type=ctx.credential_type,
        explicit_test_flag=body.is_test_data or ("test" in body.source.lower()),
    )
    res = ingest_readings_pg(
        session,
        building_id=bld.building_id,
        mode="live",
        rows=norm_rows,
        source=body.source,
        provenance_class=prov_class,
        meter_id=body.meter_id,
    )
    # Refresh eligibility level cleanly
    total_cnt = int(
        session.scalar(
            select(func.count()).select_from(EnergyReading).where(
                EnergyReading.building_id == bld.building_id, EnergyReading.is_latest.is_(True)
            )
        )
        or 0
    )
    bld.forecasting_level = 3 if total_cnt >= 720 else (2 if total_cnt >= 192 else (1 if total_cnt >= 24 else 0))
    return {"building_id": bld.building_id, "provenance_class": prov_class, **res, "total_hours": total_cnt}


@v1_router.post("/readings/csv")
async def v1_ingest_csv(
    request: Request,
    building_id: str = Query(...),
    is_test_data: bool = Query(False),
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "ingest")
    bld = _get_org_building(session, building_id, ctx)
    raw_bytes = await request.body()
    if len(raw_bytes) > 5_242_880:
        raise HTTPException(status_code=413, detail="CSV body exceeds 5 MB limit.")
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"CSV must be valid UTF-8: {exc}") from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or "timestamp" not in reader.fieldnames or not (
        {"energy_kwh", "kwh"} & set(reader.fieldnames)
    ):
        raise HTTPException(status_code=400, detail="CSV must contain columns: timestamp, and kwh or energy_kwh.")

    val_col = "energy_kwh" if "energy_kwh" in reader.fieldnames else "kwh"
    items: list[dict[str, Any]] = []
    for idx, row in enumerate(reader):
        if len(items) >= 5000:
            raise HTTPException(status_code=413, detail="CSV exceeds 5,000 rows per upload.")
        ts_raw = (row.get("timestamp") or "").strip()
        if not ts_raw:
            continue
        try:
            ts_utc = parse_live_timestamp(ts_raw, bld.timezone)
            val = float(row[val_col])
            temp = float(row["temperature_c"]) if row.get("temperature_c") else None
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"CSV row {idx + 1}: {exc}") from exc
        if not math.isfinite(val) or val < 0.0:
            raise HTTPException(status_code=400, detail=f"CSV row {idx + 1}: energy_kwh must be finite and non-negative.")
        if temp is not None and not math.isfinite(temp):
            raise HTTPException(status_code=400, detail=f"CSV row {idx + 1}: temperature must be finite.")
        items.append({"timestamp_utc": ts_utc, "energy_kwh": val, "temperature_c": temp, "quality_flag": "test_data" if is_test_data else "ok"})

    prov_class = resolve_server_provenance_class(mode="historical", explicit_test_flag=is_test_data)
    res = ingest_readings_pg(
        session,
        building_id=bld.building_id,
        mode="live",
        rows=items,
        source="csv_import",
        provenance_class=prov_class,
    )
    return {"building_id": bld.building_id, "provenance_class": prov_class, **res}


@v1_router.get("/readings/{building_id}")
def v1_get_readings(
    building_id: str,
    limit: int = Query(168, ge=1, le=2000),
    mode: Literal["live", "historical", "replay"] | None = Query(None),
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    bld = _get_org_building(session, building_id, ctx)
    stmt = select(EnergyReading).where(
        EnergyReading.building_id == bld.building_id,
        EnergyReading.is_latest.is_(True),
    )
    if mode is not None:
        stmt = stmt.where(EnergyReading.mode == mode)
    rows = session.scalars(stmt.order_by(EnergyReading.timestamp_utc.desc()).limit(limit)).all()
    rows = list(reversed(rows))
    return {
        "building_id": bld.building_id,
        "timezone": bld.timezone,
        "count": len(rows),
        "readings": [
            {
                "timestamp_utc": format_utc(r.timestamp_utc),
                "energy_kwh": r.energy_kwh,
                "average_power_kw": r.average_power_kw,
                "temperature_c": r.temperature_c,
                "source": r.source,
                "provenance_class": r.provenance_class,
                "quality_flag": r.quality_flag,
                "revision": r.revision,
            }
            for r in rows
        ],
    }


# ------------------------------------------------------------------
# Forecasting, Personalization & Industrial Analytics
# ------------------------------------------------------------------
def _consumption_report(session: Session, bld: Building, mode: str,
                        start: datetime | None, end: datetime | None) -> dict[str, Any]:
    conditions = [EnergyReading.building_id == bld.building_id,
                  EnergyReading.is_latest.is_(True), EnergyReading.mode == mode]
    for value in (start, end):
        if value is not None and value.tzinfo is None:
            raise HTTPException(400, "Date filters require a timezone offset.")
    end = end or session.scalar(select(func.max(EnergyReading.timestamp_utc)).where(*conditions))
    end = end or datetime.now(timezone.utc)
    start = start or end - timedelta(days=30)
    if start > end or end - start > timedelta(days=366):
        raise HTTPException(400, "Choose an ordered date range of at most 366 days.")
    records = session.scalars(select(EnergyReading).where(*conditions,
        EnergyReading.timestamp_utc >= start, EnergyReading.timestamp_utc <= end)
        .order_by(EnergyReading.timestamp_utc).limit(10001)).all()
    if len(records) > 10000:
        raise HTTPException(400, "More than 10,000 intervals: choose a shorter date range.")
    reference = session.scalars(select(EnergyReading).where(*conditions,
        EnergyReading.timestamp_utc < start).order_by(EnergyReading.timestamp_utc.desc()).limit(720)).all()
    def reading(row: EnergyReading) -> dict[str, Any]:
        return {"timestamp_utc": format_utc(row.timestamp_utc), "energy_kwh": row.energy_kwh,
                "interval_duration_seconds": row.interval_duration_seconds}
    try:
        report = analyze_consumption([reading(row) for row in records], [reading(row) for row in reference])
    except ValueError as exc:
        raise HTTPException(409, f"Reading quality prevents this report: {exc}") from exc
    return {"building_id": bld.building_id, "mode": mode,
            "period": {"start": format_utc(start), "end": format_utc(end)},
            "provenance_classes": sorted({row.provenance_class for row in records}), **report}


@v1_router.get("/consumption/{building_id}")
def v1_consumption(building_id: str, start: datetime | None = None, end: datetime | None = None,
                   mode: Literal["live", "historical", "replay"] = "live",
                   ctx: AuthContext = Depends(require_auth), session: Session = Depends(get_pg_session, scope="function")) -> dict[str, Any]:
    return _consumption_report(session, _get_org_building(session, building_id, ctx), mode, start, end)


@v1_router.get("/consumption/{building_id}/export.csv")
def v1_consumption_csv(building_id: str, start: datetime | None = None, end: datetime | None = None,
                       mode: Literal["live", "historical", "replay"] = "live",
                       ctx: AuthContext = Depends(require_auth), session: Session = Depends(get_pg_session, scope="function")) -> Response:
    report = _consumption_report(session, _get_org_building(session, building_id, ctx), mode, start, end)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["timestamp_utc", "energy_kwh"])
    writer.writerows((row["timestamp_utc"], row["energy_kwh"]) for row in report["readings"])
    return Response(output.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="energy-consumption.csv"'})


def _resolve_verified_personalized_artifact(
    reg_meta: dict[str, Any],
    *,
    personalized_dir: Path = PERSONALIZED_DIR,
) -> Path:
    """Restrict personalized model paths to PERSONALIZED_DIR and verify stored SHA-256 before loading."""
    raw_path = str(reg_meta.get("active_model_path") or "").strip()
    expected_sha = str(reg_meta.get("artifact_sha256") or "").strip().lower()
    if not raw_path:
        raise HTTPException(status_code=400, detail="Personalized model artifact path is missing.")
    if not expected_sha or len(expected_sha) != 64:
        raise HTTPException(status_code=400, detail="Personalized model artifact checksum is missing or invalid.")

    allowed_root = personalized_dir.resolve()
    raw_candidate = Path(raw_path)
    if not raw_candidate.is_absolute():
        # Resolve relative to repo root (personalized_dir's repo parent) or CWD
        repo_candidate = (allowed_root.parents[2] / raw_candidate) if len(allowed_root.parents) >= 3 else raw_candidate
        raw_candidate = repo_candidate if repo_candidate.exists() else (Path.cwd() / raw_candidate)
    candidate = raw_candidate.resolve()

    if not candidate.is_relative_to(allowed_root) or not candidate.is_file():
        raise HTTPException(
            status_code=400,
            detail="Personalized model artifact path is invalid or outside the allowed artifacts directory.",
        )

    actual_sha = hashlib.sha256(candidate.read_bytes()).hexdigest().lower()
    if not hmac.compare_digest(actual_sha, expected_sha):
        raise HTTPException(
            status_code=500,
            detail="Personalized model artifact checksum verification failed.",
        )
    return candidate


@v1_router.post("/forecast/generate")
def v1_generate_forecast(
    body: V1ForecastRequest,
    request: Request,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "forecast")
    enforce_endpoint_rate_limit(
        request,
        bucket="forecast",
        env_var="ENERGIX_FORECAST_RATE_LIMIT_PER_MIN",
        default_limit=60,
        label="forecast requests",
    )
    bld = _get_org_building(session, body.building_id, ctx)
    origin_dt = None
    if body.origin_utc:
        try:
            origin_dt = datetime.fromisoformat(body.origin_utc.replace("Z", "+00:00"))
            if origin_dt.tzinfo is None:
                raise ValueError("Timezone offset is required")
            origin_dt = origin_dt.astimezone(timezone.utc)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Forecast origin must be an ISO timestamp with timezone.") from exc
    now_dt = datetime.now(timezone.utc)
    avail_cutoff = origin_dt if origin_dt is not None else now_dt
    sub_stmt = select(
        EnergyReading.timestamp_utc.label("ts"),
        func.max(EnergyReading.revision).label("max_rev"),
    ).where(
        EnergyReading.building_id == bld.building_id,
        EnergyReading.mode == body.mode,
        EnergyReading.available_at_utc <= avail_cutoff,
    )
    if origin_dt is not None:
        sub_stmt = sub_stmt.where(EnergyReading.timestamp_utc <= origin_dt)
    sub = sub_stmt.group_by(EnergyReading.timestamp_utc).subquery()

    rows = session.scalars(
        select(EnergyReading)
        .join(
            sub,
            (EnergyReading.building_id == bld.building_id)
            & (EnergyReading.mode == body.mode)
            & (EnergyReading.timestamp_utc == sub.c.ts)
            & (EnergyReading.revision == sub.c.max_rev),
        )
        .order_by(EnergyReading.timestamp_utc.asc())
    ).all()
    if not rows:
        raise HTTPException(status_code=409, detail="AWAITING DATA: No historical readings ingested for this building.")

    hist_df = pd.DataFrame(
        [
            {
                "building_id": bld.building_id,
                "timestamp_utc": format_utc(r.timestamp_utc),
                "timezone": bld.timezone,
                "energy_kwh": r.energy_kwh,
                "interval_duration_seconds": r.interval_duration_seconds,
                "temperature_c": r.temperature_c,
            }
            for r in rows
        ]
    )
    elig = assess_building_eligibility(bld.building_id, hist_df)
    if elig.level == 0:
        raise HTTPException(status_code=409, detail=elig.message)

    last_obs_utc = rows[-1].timestamp_utc.astimezone(timezone.utc)
    if origin_dt is None:
        origin_dt = last_obs_utc
    target_dts = [last_obs_utc + timedelta(hours=h) for h in range(1, 25)]
    target_strs = [format_utc(dt) for dt in target_dts]
    tz = resolve_timezone(bld.timezone, mode="live")

    # Select personalized model when ACTIVE in registry, otherwise Universal global model (or cold-start fallback if < 24h)
    safe_bid = "".join(c if c.isalnum() or c in "_-" else "_" for c in bld.building_id)
    reg_file = PERSONALIZED_DIR / f"{safe_bid}_registry.json"
    selected_family = "xgboost" if body.model_family == "xgboost" else "lightgbm"
    model_used = f"universal_{selected_family}_v4" if selected_family == "xgboost" else "universal_lgbm_scale_norm_v1"
    routing_reason = f"Global {selected_family.upper()} model selected ({elig.valid_history_hours}h observed)."
    confidence_level = "normal" if elig.valid_history_hours >= 192 else "degraded"
    data_regime = "normal" if elig.valid_history_hours >= 192 else "degraded"
    preds_df: pd.DataFrame

    if elig.valid_history_hours < 24:
        med = float(hist_df["energy_kwh"].median())
        preds_df = pd.DataFrame(
            {
                "timestamp_utc": target_strs,
                "predicted_kwh": [max(0.0, med)] * 24,
                "method": ["domain_median_baseline"] * 24,
                "baseline_week_kwh": [None] * 24,
            }
        )
        model_used = "domain_median_baseline"
        confidence_level = "low"
        data_regime = "limited_history"
        routing_reason = f"Limited history ({elig.valid_history_hours}h < 24h); low-confidence domain median baseline used."
    elif body.model_family == "auto" and reg_file.exists() and (json.loads(reg_file.read_text(encoding="utf-8")).get("promoted") is True):
        reg_meta = json.loads(reg_file.read_text(encoding="utf-8"))
        local_model_path = _resolve_verified_personalized_artifact(reg_meta)
        preds_df = _UNIVERSAL_FORECASTER.predict_next_24h(
            hist_df,
            target_timestamps_utc=target_strs,
            building_category=bld.building_category,
            floor_area_m2=bld.floor_area_m2,
            timezone_name=bld.timezone,
            model_family="lightgbm",
        )
        if local_model_path.exists():
            future_rows = pd.DataFrame(
                {
                    "building_id": bld.building_id,
                    "timestamp_utc": target_strs,
                    "timezone": bld.timezone,
                    "energy_kwh": np.nan,
                    "temperature_c": np.nan,
                }
            )
            combined = pd.concat([hist_df.tail(600), future_rows], ignore_index=True)
            feats = compute_universal_features_for_building(
                combined, building_category=bld.building_category, floor_area_m2=bld.floor_area_m2
            )
            tf = feats[feats["timestamp_utc"].isin(set(target_strs))].reset_index(drop=True)
            if local_model_path.suffix == ".joblib":
                ridge_cal = joblib.load(local_model_path)
                loc_ratios = ridge_cal.predict(tf[list(UNIVERSAL_FEATURE_COLUMNS)].astype(float))
            else:
                local_booster = lgb.Booster(model_str=local_model_path.read_text(encoding="utf-8").replace("\r\n", "\n"))
                loc_ratios = local_booster.predict(tf[list(UNIVERSAL_FEATURE_COLUMNS)])
            w_loc = float(reg_meta.get("blend_weight_local", 1.0))
            loc_pred = np.maximum(0.0, loc_ratios * tf["scale_kwh"].to_numpy(float))
            preds_df["predicted_kwh"] = w_loc * loc_pred + (1.0 - w_loc) * preds_df["predicted_kwh"].to_numpy(float)
            preds_df["method"] = reg_meta["strategy"]
            model_used = f"{bld.building_id}_personalized"
            routing_reason = f"Promoted personalized strategy '{reg_meta['strategy']}' selected via untouched holdout MAE gate."
    else:
        preds_df = _UNIVERSAL_FORECASTER.predict_next_24h(
            hist_df,
            target_timestamps_utc=target_strs,
            building_category=bld.building_category,
            floor_area_m2=bld.floor_area_m2,
            timezone_name=bld.timezone,
            model_family=selected_family,
        )

    existing_ver = session.scalar(
        select(func.max(ForecastRun.version)).where(
            ForecastRun.building_id == bld.building_id,
            ForecastRun.mode == body.mode,
            ForecastRun.forecast_origin_utc == origin_dt,
        )
    )
    next_ver = int(existing_ver or 0) + 1
    run_id = uuid.uuid4().hex
    degraded = not elig.eligible_for_global
    fp_payload = {
        "building_id": bld.building_id,
        "mode": body.mode,
        "origin_utc": format_utc(origin_dt),
        "model_artifact": model_used,
        "building_category": bld.building_category,
        "floor_area_m2": bld.floor_area_m2,
        "readings": [
            (
                format_utc(r.timestamp_utc),
                round(float(r.energy_kwh), 6),
                None if r.temperature_c is None else round(float(r.temperature_c), 4),
                int(r.revision),
            )
            for r in rows
        ],
    }
    input_fingerprint = hashlib.sha256(
        json.dumps(fp_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    run = ForecastRun(
        run_id=run_id,
        building_id=bld.building_id,
        mode=body.mode,
        version=next_ver,
        forecast_origin_utc=origin_dt,
        forecast_origin_local=format_local(origin_dt, tz),
        target_date_local=target_dts[0].astimezone(tz).date().isoformat(),
        generated_at_utc=datetime.now(timezone.utc),
        data_as_of_utc=max(r.available_at_utc for r in rows),
        model_artifact=model_used,
        model_training_cutoff="chronological_universal_v3",
        input_fingerprint=input_fingerprint,
        history_hours=len(hist_df),
        degraded=degraded,
        status="degraded" if degraded else "completed",
        trigger="manual",
        notes=elig.message if degraded else None,
    )
    session.add(run)
    session.flush()

    pts_out = []
    for dt_utc, row in zip(target_dts, preds_df.itertuples(index=False)):
        bw = None if (row.baseline_week_kwh is None or pd.isna(row.baseline_week_kwh)) else float(row.baseline_week_kwh)
        pt = ForecastPoint(
            run_id=run_id,
            target_timestamp_utc=dt_utc,
            target_timestamp_local=format_local(dt_utc, tz),
            predicted_kwh=float(row.predicted_kwh),
            method=str(row.method),
            clipped=False,
            baseline_kwh=bw,
        )
        session.add(pt)
        pts_out.append(
            {
                "timestamp_utc": format_utc(dt_utc),
                "timestamp_local": pt.target_timestamp_local,
                "predicted_kwh": round(pt.predicted_kwh, 3),
                "method": pt.method,
            }
        )

    is_unmapped = not bld.model_applicable or model_used.startswith("universal_") or model_used == "domain_median_baseline"
    scope_label = "universal model, not building-specific" if is_unmapped else None
    if scope_label and scope_label not in routing_reason.lower():
        routing_reason = f"{scope_label}; {routing_reason}"

    return {
        "run_id": run_id,
        "building_id": bld.building_id,
        "model_id": model_used,
        "routing_reason": routing_reason,
        "model_scope_label": scope_label,
        "confidence_level": confidence_level,
        "data_regime": data_regime,
        "version": next_ver,
        "eligibility": elig.__dict__,
        "forecast_origin_utc": format_utc(origin_dt),
        "degraded": degraded,
        "points": pts_out,
    }


@v1_router.get("/forecast/{building_id}/latest")
def v1_latest_forecast(
    building_id: str,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    bld = _get_org_building(session, building_id, ctx)
    run = session.scalar(
        select(ForecastRun)
        .where(ForecastRun.building_id == bld.building_id)
        .order_by(desc(ForecastRun.generated_at_utc), desc(ForecastRun.version))
    )
    if run is None:
        raise HTTPException(status_code=404, detail=f"No forecast runs found for '{bld.building_id}'.")
    pts = session.scalars(
        select(ForecastPoint).where(ForecastPoint.run_id == run.run_id).order_by(ForecastPoint.target_timestamp_utc.asc())
    ).all()
    is_unmapped = (
        not bld.model_applicable
        or run.model_artifact.startswith("universal_")
        or run.model_artifact == "domain_median_baseline"
        or "universal/" in run.model_artifact
    )
    return {
        "building_id": bld.building_id,
        "run_id": run.run_id,
        "model_id": run.model_artifact,
        "model_scope_label": "universal model, not building-specific" if is_unmapped else None,
        "notes": run.notes,
        "version": run.version,
        "forecast_origin_utc": format_utc(run.forecast_origin_utc),
        "degraded": run.degraded,
        "status": run.status,
        "points": [
            {
                "timestamp_utc": format_utc(p.target_timestamp_utc),
                "timestamp_local": p.target_timestamp_local,
                "predicted_kwh": p.predicted_kwh,
                "method": p.method,
            }
            for p in pts
        ],
    }


@v1_router.get("/personalization/{building_id}")
def v1_personalization_status(
    building_id: str,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    bld = _get_org_building(session, building_id, ctx)
    rows = session.scalars(
        select(EnergyReading).where(EnergyReading.building_id == bld.building_id, EnergyReading.is_latest.is_(True))
    ).all()
    hist_df = pd.DataFrame([{"timestamp_utc": format_utc(r.timestamp_utc), "energy_kwh": r.energy_kwh} for r in rows])
    elig = assess_building_eligibility(bld.building_id, hist_df)
    safe_bid = "".join(c if c.isalnum() or c in "_-" else "_" for c in bld.building_id)
    reg_file = PERSONALIZED_DIR / f"{safe_bid}_registry.json"
    reg = json.loads(reg_file.read_text(encoding="utf-8")) if reg_file.exists() else None
    return {"building_id": bld.building_id, "eligibility": elig.__dict__, "personalized_registry": reg}


def _run_personalization_job(job_id: str, building_id: str, category: str, floor_area: float | None, tz_name: str, rows_data: list[dict[str, Any]], db_url: str) -> None:
    eng = build_engine(db_url)
    factory = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)
    s = factory()
    try:
        job = s.get(BackgroundJob, job_id)
        if job:
            job.status = "running"
            job.started_at_utc = datetime.now(timezone.utc)
            s.commit()

        hist_df = pd.DataFrame(rows_data)
        res = personalize_and_evaluate_building(
            building_id=building_id,
            history_df=hist_df,
            building_category=category,
            floor_area_m2=floor_area,
        )
        bld = s.get(Building, building_id)
        if bld and res.get("promoted"):
            bld.forecasting_level = 3
        if job:
            job.status = "completed"
            job.progress_pct = 100.0
            job.completed_at_utc = datetime.now(timezone.utc)
            job.result_json = res
        s.commit()
    except Exception as exc:
        s.rollback()
        job = s.get(BackgroundJob, job_id)
        if job:
            job.status = "failed"
            job.completed_at_utc = datetime.now(timezone.utc)
            job.failure_reason = str(exc)
            s.commit()
    finally:
        s.close()


@v1_router.post("/personalization/{building_id}/train")
def v1_train_personalized(
    building_id: str,
    request: Request,
    background_tasks: BackgroundTasks,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "train")
    enforce_endpoint_rate_limit(
        request,
        bucket="train",
        env_var="ENERGIX_TRAIN_RATE_LIMIT_PER_MIN",
        default_limit=15,
        label="training requests",
    )
    bld = _get_org_building(session, building_id, ctx)
    rows = session.scalars(
        select(EnergyReading)
        .where(EnergyReading.building_id == bld.building_id, EnergyReading.is_latest.is_(True))
        .order_by(EnergyReading.timestamp_utc.asc())
    ).all()
    rows_data = [
        {
            "building_id": bld.building_id,
            "timestamp_utc": format_utc(r.timestamp_utc),
            "timezone": bld.timezone,
            "energy_kwh": r.energy_kwh,
            "temperature_c": r.temperature_c,
        }
        for r in rows
    ]
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    session.add(
        BackgroundJob(
            job_id=job_id,
            organization_id=ctx.org_id,
            job_type="personalized_training",
            target_id=bld.building_id,
            status="queued",
            progress_pct=0.0,
        )
    )
    session.commit()
    background_tasks.add_task(
        _run_personalization_job,
        job_id,
        bld.building_id,
        bld.building_category,
        bld.floor_area_m2,
        bld.timezone,
        rows_data,
        get_database_url(),
    )
    return {"job_id": job_id, "building_id": bld.building_id, "status": "queued"}


@v1_router.post("/personalization/{building_id}/rollback")
def v1_rollback_personalized(
    building_id: str,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "train")
    bld = _get_org_building(session, building_id, ctx)
    res = rollback_personalized_model(bld.building_id)
    if res.get("rolled_back") and res.get("strategy") == "universal_global_model":
        bld.forecasting_level = min(bld.forecasting_level, 2)
    session.add(
        AuditEvent(
            organization_id=ctx.org_id,
            actor_id=ctx.actor_id,
            action="rollback_personalized_model",
            resource=bld.building_id,
            outcome=str(res.get("lifecycle_status", "ok")),
        )
    )
    session.flush()
    return res


@v1_router.get("/industrial/{building_id}/analytics")
def v1_industrial_analytics(
    building_id: str,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    bld = _get_org_building(session, building_id, ctx)
    rows = session.scalars(
        select(EnergyReading)
        .where(EnergyReading.building_id == bld.building_id, EnergyReading.is_latest.is_(True))
        .order_by(EnergyReading.timestamp_utc.asc())
    ).all()
    df = pd.DataFrame(
        [
            {
                "building_id": bld.building_id,
                "timestamp_utc": format_utc(r.timestamp_utc),
                "timezone": bld.timezone,
                "energy_kwh": r.energy_kwh,
                "average_power_kw": r.average_power_kw,
            }
            for r in rows
        ]
    )
    return compute_industrial_facility_analytics(df)


class AnomalyUpdateRequest(BaseModel):
    investigation_status: Literal["open", "acknowledged", "resolved", "dismissed"]
    resolution_notes: str | None = Field(None, max_length=1000)


@v1_router.get("/anomalies/{building_id}")
def v1_building_anomalies(
    building_id: str,
    mode: Literal["live", "historical", "replay"] | None = Query(None),
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    bld = _get_org_building(session, building_id, ctx)
    stmt = select(EnergyReading).where(EnergyReading.building_id == bld.building_id, EnergyReading.is_latest.is_(True))
    if mode is not None:
        stmt = stmt.where(EnergyReading.mode == mode)
    rows = session.scalars(stmt.order_by(EnergyReading.timestamp_utc.asc())).all()
    df = pd.DataFrame([{"timestamp_utc": format_utc(r.timestamp_utc), "energy_kwh": r.energy_kwh} for r in rows])
    alerts = detect_anomalies(df, building_id=bld.building_id)

    # Sync latest anomalies idempotently into PostgreSQL so acknowledge/resolve statuses persist
    existing_events = session.scalars(select(AnomalyEvent).where(AnomalyEvent.building_id == bld.building_id)).all()
    ev_map: dict[tuple[str, str], AnomalyEvent] = {
        (format_utc(e.timestamp_utc), e.detection_method): e for e in existing_events
    }
    enriched: list[dict[str, Any]] = []
    for a in alerts[:100]:
        ts_str = str(a.get("timestamp_utc") or a["timestamp"])
        ts_dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00")).astimezone(timezone.utc)
        norm_ts = format_utc(ts_dt)
        method = str(a.get("detection_method", "statistical"))[:64]
        rec = ev_map.get((norm_ts, method))
        if rec is None:
            rec = AnomalyEvent(
                building_id=bld.building_id,
                meter_id=str(a.get("meter_id", "building_aggregate"))[:64],
                timestamp_utc=ts_dt,
                severity=str(a.get("severity", "medium"))[:16],
                observed_value=a.get("observed_value"),
                expected_value=a.get("expected_value"),
                detection_method=method,
                anomaly_class=str(a.get("anomaly_class", "unclassified"))[:32],
                supporting_explanation=str(a.get("supporting_explanation", "")),
                investigation_status="open",
            )
            session.add(rec)
            session.flush()
            ev_map[(norm_ts, method)] = rec
        enriched.append(
            {
                **a,
                "id": rec.id,
                "investigation_status": rec.investigation_status,
                "resolution_notes": rec.resolution_notes,
                "acknowledged_by": rec.acknowledged_by,
            }
        )
    return {"building_id": bld.building_id, "count": len(enriched), "anomalies": enriched}


@v1_router.patch("/anomalies/{building_id}/{anomaly_id}")
def v1_update_anomaly_status(
    building_id: str,
    anomaly_id: int,
    body: AnomalyUpdateRequest,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "ingest")
    bld = _get_org_building(session, building_id, ctx)
    ev = session.get(AnomalyEvent, anomaly_id)
    if ev is None or ev.building_id != bld.building_id:
        raise HTTPException(status_code=404, detail=f"Anomaly {anomaly_id} not found for building '{bld.building_id}'.")
    ev.investigation_status = body.investigation_status
    ev.resolution_notes = body.resolution_notes
    ev.acknowledged_by = ctx.actor_id
    ev.updated_at_utc = datetime.now(timezone.utc)
    session.flush()
    return {
        "id": ev.id,
        "building_id": ev.building_id,
        "investigation_status": ev.investigation_status,
        "resolution_notes": ev.resolution_notes,
        "acknowledged_by": ev.acknowledged_by,
    }


class RecommendationStatusRequest(BaseModel):
    rule_key: str = Field(..., min_length=2, max_length=64)
    status: Literal["open", "in_progress", "implemented", "dismissed"]
    notes: str | None = Field(None, max_length=1000)


def _compute_recommendations_for_building(
    session: Session, bld: Building, ctx: AuthContext, mode: str | None = None
) -> dict[str, Any]:
    t_rec = session.scalar(
        select(TariffSetting).where(TariffSetting.building_id == bld.building_id)
    ) or session.scalar(select(TariffSetting).where(TariffSetting.organization_id == ctx.org_id, TariffSetting.building_id.is_(None)))
    tariff = (
        TariffConfig(
            tariff_type=t_rec.tariff_type,
            currency=t_rec.currency,
            flat_rate_per_kwh=t_rec.flat_rate_per_kwh,
            peak_rate_per_kwh=t_rec.peak_rate_per_kwh,
            offpeak_rate_per_kwh=t_rec.offpeak_rate_per_kwh,
            carbon_factor_kg_per_kwh=t_rec.carbon_factor_kg_per_kwh,
            assumption_source=t_rec.assumption_source,
        )
        if t_rec
        else TariffConfig()
    )
    stmt = select(EnergyReading).where(EnergyReading.building_id == bld.building_id, EnergyReading.is_latest.is_(True))
    if mode is not None:
        stmt = stmt.where(EnergyReading.mode == mode)
    rows = session.scalars(stmt.order_by(EnergyReading.timestamp_utc.asc())).all()
    df = pd.DataFrame(
        [{"timestamp_utc": format_utc(r.timestamp_utc), "timezone": bld.timezone, "energy_kwh": r.energy_kwh} for r in rows]
    )
    latest_run = session.scalar(
        select(ForecastRun).where(ForecastRun.building_id == bld.building_id).order_by(desc(ForecastRun.generated_at_utc))
    )
    fc_df = None
    if latest_run is not None:
        pts = session.scalars(select(ForecastPoint).where(ForecastPoint.run_id == latest_run.run_id)).all()
        fc_df = pd.DataFrame([{"timestamp_utc": format_utc(p.target_timestamp_utc), "predicted_kwh": p.predicted_kwh} for p in pts])

    payload = generate_domain_recommendations(
        df,
        building_id=bld.building_id,
        building_category=bld.building_category,
        tariff=tariff,
        forecast_df=fc_df,
    )
    status_map = {
        r.rule_key: r
        for r in session.scalars(select(RecommendationStatus).where(RecommendationStatus.building_id == bld.building_id)).all()
    }
    for rec in payload.get("recommendations", []):
        raw_rk = str(rec.get("rule_key") or rec.get("rule_id") or rec.get("title", "rule"))
        rk = "".join(c if c.isalnum() or c in "_-" else "_" for c in raw_rk.lower()).strip("_")[:64] or "rule"
        rec["rule_key"] = rk
        rec["tracking_status"] = status_map[rk].status if rk in status_map else "open"
        rec["tracking_notes"] = status_map[rk].notes if rk in status_map else None
    return payload


@v1_router.get("/recommendations/{building_id}")
def v1_building_recommendations(
    building_id: str,
    mode: Literal["live", "historical", "replay"] | None = Query(None),
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    bld = _get_org_building(session, building_id, ctx)
    return _compute_recommendations_for_building(session, bld, ctx, mode)


@v1_router.patch("/recommendations/{building_id}/status")
def v1_update_recommendation_status(
    building_id: str,
    body: RecommendationStatusRequest,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "ingest")
    bld = _get_org_building(session, building_id, ctx)
    rk = sanitize_identifier(body.rule_key, "rule_key")[:64]
    existing = session.scalar(
        select(RecommendationStatus).where(
            RecommendationStatus.building_id == bld.building_id,
            RecommendationStatus.rule_key == rk,
        )
    )
    now_utc = datetime.now(timezone.utc)
    if existing is None:
        existing = RecommendationStatus(
            building_id=bld.building_id,
            organization_id=ctx.org_id,
            rule_key=rk,
            status=body.status,
            notes=body.notes,
            updated_by=ctx.actor_id,
            updated_at_utc=now_utc,
        )
        session.add(existing)
    else:
        existing.status = body.status
        existing.notes = body.notes
        existing.updated_by = ctx.actor_id
        existing.updated_at_utc = now_utc
    session.flush()
    return {"building_id": bld.building_id, "rule_key": rk, "status": existing.status, "notes": existing.notes}


@v1_router.get("/reports/{building_id}")
def v1_building_report(
    building_id: str,
    report_type: Literal["consumption", "forecast", "anomaly", "nilm", "comprehensive"] = "comprehensive",
    mode: Literal["live", "historical", "replay"] = "live",
    start: datetime | None = None,
    end: datetime | None = None,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    bld = _get_org_building(session, building_id, ctx)
    cons = _consumption_report(session, bld, mode, start, end)
    recs = _compute_recommendations_for_building(session, bld, ctx, mode)
    return assemble_building_report(
        session, bld=bld, mode=mode, report_type=report_type, consumption_summary=cons, recommendations_payload=recs
    )


@v1_router.get("/reports/{building_id}/export")
def v1_export_building_report(
    building_id: str,
    format: Literal["csv", "html"] = "html",
    report_type: Literal["consumption", "forecast", "anomaly", "nilm", "comprehensive"] = "comprehensive",
    mode: Literal["live", "historical", "replay"] = "live",
    start: datetime | None = None,
    end: datetime | None = None,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> Response:
    bld = _get_org_building(session, building_id, ctx)
    cons = _consumption_report(session, bld, mode, start, end)
    recs = _compute_recommendations_for_building(session, bld, ctx, mode)
    rep = assemble_building_report(
        session, bld=bld, mode=mode, report_type=report_type, consumption_summary=cons, recommendations_payload=recs
    )
    if format == "csv":
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(["section", "timestamp_or_key", "value_or_status", "detail"])
        for row in rep["consumption"].get("readings", []):
            writer.writerow(["consumption_kwh", row["timestamp_utc"], row["energy_kwh"], mode])
        for pt in rep["forecast"].get("points", []):
            writer.writerow(["forecast_kwh", pt["timestamp_utc"], pt["predicted_kwh"], pt["method"]])
        for rec in rep["recommendations"].get("items", []):
            writer.writerow(["recommendation", rec.get("rule_key"), rec.get("tracking_status"), rec.get("title")])
        return Response(
            output.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="energix-report-{bld.building_id}.csv"'},
        )
    html_doc = render_report_html(rep)
    return Response(
        html_doc,
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'inline; filename="energix-report-{bld.building_id}.html"'},
    )


@v1_router.get("/tariffs")
def v1_get_tariffs(ctx: AuthContext = Depends(require_auth), session: Session = Depends(get_pg_session, scope="function")) -> dict[str, Any]:
    rows = session.scalars(select(TariffSetting).where(TariffSetting.organization_id == ctx.org_id)).all()
    return {
        "tariffs": [
            {
                "id": t.id,
                "building_id": t.building_id,
                "tariff_type": t.tariff_type,
                "currency": t.currency,
                "flat_rate_per_kwh": t.flat_rate_per_kwh,
                "peak_rate_per_kwh": t.peak_rate_per_kwh,
                "offpeak_rate_per_kwh": t.offpeak_rate_per_kwh,
                "carbon_factor_kg_per_kwh": t.carbon_factor_kg_per_kwh,
                "assumption_source": t.assumption_source,
            }
            for t in rows
        ]
    }


@v1_router.post("/tariffs")
def v1_upsert_tariff(
    body: TariffUpdateRequest,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "ingest")
    if body.building_id:
        _get_org_building(session, body.building_id, ctx)
        tid = f"tariff_{body.building_id}"
    else:
        tid = f"tariff_{ctx.org_id}"
    cfg = TariffConfig(
        tariff_type=body.tariff_type,
        currency=body.currency,
        flat_rate_per_kwh=body.flat_rate_per_kwh,
        peak_rate_per_kwh=body.peak_rate_per_kwh,
        offpeak_rate_per_kwh=body.offpeak_rate_per_kwh,
        carbon_factor_kg_per_kwh=body.carbon_factor_kg_per_kwh,
        assumption_source=body.assumption_source,
    )
    try:
        cfg.validate()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    existing = session.get(TariffSetting, tid)
    if existing is None:
        existing = TariffSetting(id=tid, organization_id=ctx.org_id, building_id=body.building_id)
        session.add(existing)
    existing.tariff_type = cfg.tariff_type
    existing.currency = cfg.currency
    existing.flat_rate_per_kwh = cfg.flat_rate_per_kwh
    existing.peak_rate_per_kwh = cfg.peak_rate_per_kwh
    existing.offpeak_rate_per_kwh = cfg.offpeak_rate_per_kwh
    existing.carbon_factor_kg_per_kwh = cfg.carbon_factor_kg_per_kwh
    existing.assumption_source = cfg.assumption_source
    return {"id": tid, "status": "saved"}


# ------------------------------------------------------------------
# Datasets, Model Registry & Promotion, Jobs
# ------------------------------------------------------------------
@v1_router.get("/datasets")
def v1_list_datasets(ctx: AuthContext = Depends(require_auth), session: Session = Depends(get_pg_session, scope="function")) -> dict[str, Any]:
    rows = session.scalars(select(DatasetRecord).order_by(DatasetRecord.dataset_id)).all()
    return {
        "datasets": [
            {
                "dataset_id": d.dataset_id,
                "dataset_name": d.dataset_name,
                "source_url": d.source_url,
                "license": d.license,
                "domain": d.domain,
                "sampling_frequency": d.sampling_frequency,
                "energy_unit": d.energy_unit,
                "checksum_sha256": d.checksum_sha256,
            }
            for d in rows
        ]
    }


class HistoricalImportRequest(BaseModel):
    dataset_id: Literal["bdg2_multisite", "uci_household_power", "uci_steel_industry"]
    source_building_id: str = Field(..., min_length=2, max_length=128)
    target_building_id: str | None = Field(None, min_length=2, max_length=64)
    display_name: str | None = Field(None, min_length=2, max_length=128)
    start_utc: datetime | None = None
    end_utc: datetime | None = None
    limit_hours: int | None = Field(2160, ge=1, le=25000)
    dry_run: bool = True


@v1_router.get("/datasets/historical-catalog")
def v1_historical_catalog(ctx: AuthContext = Depends(require_auth)) -> dict[str, Any]:
    return list_historical_catalog()


@v1_router.post("/datasets/historical-import")
def v1_historical_import(
    body: HistoricalImportRequest,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "ingest")
    for bound in (body.start_utc, body.end_utc):
        if bound is not None and bound.tzinfo is None:
            raise HTTPException(status_code=400, detail="Date bounds require a timezone offset.")
    try:
        return run_historical_import(
            session,
            org_id=ctx.org_id,
            actor_id=ctx.actor_id,
            dataset_id=body.dataset_id,
            source_building_id=body.source_building_id,
            target_building_id=body.target_building_id,
            display_name=body.display_name,
            start_utc=body.start_utc,
            end_utc=body.end_utc,
            limit_hours=body.limit_hours,
            dry_run=body.dry_run,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@v1_router.get("/models")
def v1_list_models(ctx: AuthContext = Depends(require_auth), session: Session = Depends(get_pg_session, scope="function")) -> dict[str, Any]:
    rows = session.scalars(select(ModelRegistryEntry).order_by(ModelRegistryEntry.model_id)).all()
    return {
        "models": [
            {
                "model_id": m.model_id,
                "model_type": m.model_type,
                "version": m.version,
                "domain_scope": m.domain_scope,
                "training_cutoff_utc": m.training_cutoff_utc,
                "artifact_path": m.artifact_path,
                "artifact_sha256": m.artifact_sha256,
                "lifecycle_status": m.lifecycle_status,
                "metrics_json": m.metrics_json,
            }
            for m in rows
        ]
    }


@v1_router.get("/models/comparison")
def v1_models_comparison(ctx: AuthContext = Depends(require_auth)) -> dict[str, Any]:
    """Return authoritative saved benchmark comparisons across LightGBM, XGBoost, Ridge, Classifier, Industrial & NILM."""
    def _load(rel: str) -> dict[str, Any] | None:
        p = Path(rel)
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    return {
        "v4_comparison": _load("universal/artifacts/v4_model_comparison.json"),
        "served_pipeline_evaluation": _load("universal/artifacts/served_pipeline_evaluation.json"),
        "universal_evaluation": _load("universal/artifacts/universal_evaluation.json"),
        "classification_report": _load("universal/artifacts/classification_report.json"),
        "industrial_evaluation": _load("universal/artifacts/industrial_evaluation.json"),
        "nilm_evaluation": _load("nilm/artifacts/nilm_deployed_evaluation.json") or _load("nilm/artifacts/nilm_evaluation.json"),
        "legacy_hog_metrics": _load("data/metrics.json"),
    }


@v1_router.post("/models/{model_id}/promote")
def v1_promote_model(
    model_id: str,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "admin")
    existing = session.get(ModelRegistryEntry, model_id)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"Model '{model_id}' not found in registry.")
    if existing.building_id:
        _get_org_building(session, existing.building_id, ctx)
    try:
        res = promote_model_version(session, model_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    session.add(
        AuditEvent(
            organization_id=ctx.org_id,
            actor_id=ctx.actor_id,
            action="promote_model",
            resource=model_id,
            outcome="success",
        )
    )
    return res


@v1_router.get("/jobs")
def v1_list_jobs(
    limit: int = Query(25, ge=1, le=100),
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    filtered = session.scalars(
        select(BackgroundJob)
        .where(BackgroundJob.organization_id == ctx.org_id)
        .order_by(desc(BackgroundJob.started_at_utc))
        .limit(limit)
    ).all()
    return {
        "jobs": [
            {
                "job_id": j.job_id,
                "job_type": j.job_type,
                "target_id": j.target_id,
                "status": j.status,
                "progress_pct": j.progress_pct,
                "started_at_utc": None if j.started_at_utc is None else format_utc(j.started_at_utc),
                "completed_at_utc": None if j.completed_at_utc is None else format_utc(j.completed_at_utc),
                "failure_reason": j.failure_reason,
            }
            for j in filtered
        ]
    }


@v1_router.get("/jobs/{job_id}")
def v1_get_job(
    job_id: str,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    job = session.get(BackgroundJob, job_id)
    if job is None or job.organization_id != ctx.org_id:
        raise HTTPException(status_code=404, detail=f"Background job '{job_id}' not found.")
    return {
        "job_id": job.job_id,
        "job_type": job.job_type,
        "target_id": job.target_id,
        "status": job.status,
        "progress_pct": job.progress_pct,
        "started_at_utc": None if job.started_at_utc is None else format_utc(job.started_at_utc),
        "completed_at_utc": None if job.completed_at_utc is None else format_utc(job.completed_at_utc),
        "failure_reason": job.failure_reason,
        "result": job.result_json,
    }
