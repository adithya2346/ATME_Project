"""PostgreSQL repository operations for multi-org buildings, meters, readings, forecasts, models & jobs."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import jwt
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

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
    TariffSetting,
    User,
)
from db.session import build_engine, db_session, seed_reference_data
from sqlalchemy.orm import sessionmaker


_EPHEMERAL_JWT_SECRET: str | None = None
_PLACEHOLDER_JWT_FRAGMENTS: tuple[str, ...] = (
    "change-in-production",
    "replace-with",
    "changeme",
    "dev-ephemeral",
    "dev-secret",
    "your-secret",
    "placeholder",
    "example-secret",
)


def _is_weak_or_placeholder_secret(sec: str) -> bool:
    if len(sec) < 32 or len(set(sec)) < 8:
        return True
    low = sec.lower()
    return any(fragment in low for fragment in _PLACEHOLDER_JWT_FRAGMENTS)


def _jwt_secret() -> str:
    global _EPHEMERAL_JWT_SECRET
    sec = (os.getenv("ENERGIX_JWT_SECRET") or "").strip()
    env = (os.getenv("ENERGIX_ENV") or "development").strip().lower()
    if sec:
        if _is_weak_or_placeholder_secret(sec):
            raise RuntimeError(
                "ENERGIX_JWT_SECRET is weak or uses a placeholder value; provide a random secret (>= 32 chars)."
            )
        return sec
    allow_ephemeral = (os.getenv("ENERGIX_ALLOW_EPHEMERAL_JWT") or "").strip().lower() in ("1", "true", "yes", "on")
    if allow_ephemeral and env not in ("production", "prod", "staging", "stage"):
        if _EPHEMERAL_JWT_SECRET is None:
            _EPHEMERAL_JWT_SECRET = secrets.token_urlsafe(48)
        return _EPHEMERAL_JWT_SECRET
    raise RuntimeError(
        "ENERGIX_JWT_SECRET must be set to a strong secret (>= 32 chars). "
        "For local development fallback only, set ENERGIX_ALLOW_EPHEMERAL_JWT=true."
    )


def hash_password(password: str, *, salt: str | None = None) -> str:
    """Hash password with PBKDF2-HMAC-SHA256 (stdlib hashlib, 120k iterations)."""
    used_salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), used_salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256$120000${used_salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iters_s, salt, hex_dk = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iters_s))
        return hmac.compare_digest(dk.hex(), hex_dk)
    except Exception:
        return False


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def create_access_token(*, user_id: str, email: str, org_id: str, role: str, expires_minutes: int = 240) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "jti": uuid.uuid4().hex,
        "sub": user_id,
        "email": email,
        "org_id": org_id,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expires_minutes)).timestamp()),
    }
    return jwt.encode(payload, _jwt_secret(), algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(token, _jwt_secret(), algorithms=["HS256"])


def recover_stale_background_jobs(
    session: Session,
    *,
    max_age_minutes: int = 15,
    job_types: tuple[str, ...] | None = None,
    terminal_status: str = "interrupted",
) -> int:
    """Recover background jobs stranded in queued/running across process restarts cleanly."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=max_age_minutes)
    stmt = select(BackgroundJob).where(BackgroundJob.status.in_(["queued", "running"]))
    if job_types:
        stmt = stmt.where(BackgroundJob.job_type.in_(list(job_types)))
    stale_jobs = session.scalars(stmt).all()
    recovered = 0
    reason = (
        "Analysis job interrupted by server restart; please re-run."
        if terminal_status == "failed"
        else "Server restarted or job exceeded worker heartbeat window; safe to re-run."
    )
    for job in stale_jobs:
        ref_time = job.started_at_utc or (now - timedelta(minutes=max_age_minutes + 1))
        if max_age_minutes <= 0 or ref_time <= cutoff or job.started_at_utc is None:
            job.status = terminal_status
            job.completed_at_utc = now
            job.failure_reason = reason
            if isinstance(job.result_json, dict):
                snap = dict(job.result_json)
                snap["status"] = "failed" if terminal_status == "failed" else terminal_status
                snap["error"] = reason
                steps = snap.get("steps")
                if isinstance(steps, dict):
                    updated_steps: dict[str, Any] = {}
                    for k, v in steps.items():
                        if isinstance(v, dict) and v.get("status") == "processing":
                            updated_steps[k] = {**v, "status": "failed", "error": reason}
                        else:
                            updated_steps[k] = v
                    snap["steps"] = updated_steps
                job.result_json = snap
            recovered += 1
    if recovered:
        session.flush()
    return recovered


def bootstrap_registry_to_postgres(session: Session) -> None:
    """Populate reference categories, datasets, verified models, and recover stranded jobs idempotently."""
    seed_reference_data(session)
    recover_stale_background_jobs(session)

    # Seed dataset registry from data/registry/dataset_registry.json when present
    reg_path = Path("data/registry/dataset_registry.json")
    if reg_path.exists():
        reg = json.loads(reg_path.read_text(encoding="utf-8"))
        for ds in reg.get("datasets", []):
            did = str(ds["dataset_id"])
            if session.get(DatasetRecord, did) is None:
                sha = ds["sha256"] if isinstance(ds["sha256"], str) else json.dumps(ds["sha256"], sort_keys=True)
                session.add(
                    DatasetRecord(
                        dataset_id=did,
                        dataset_name=str(ds["dataset_name"]),
                        source_url=str(ds["source_url"]),
                        license=str(ds["license"]),
                        domain=str(ds["domain"]),
                        sampling_frequency=str(ds["sampling_frequency"]),
                        energy_unit=str(ds["energy_unit"]),
                        checksum_sha256=sha[:128],
                        metadata_json=ds,
                    )
                )

    # Seed model registry entries idempotently
    model_candidates = [
        {
            "model_id": "historical_hog_lgbm_v1",
            "model_type": "lightgbm_regression",
            "version": "1.0.0",
            "domain_scope": "Education (Hog 3-building benchmark)",
            "training_cutoff_utc": "2017-12-31T23:00:00Z",
            "artifact_path": "model/artifacts/model.txt",
            "metrics_path": Path("data/metrics.json"),
            "status": "ACTIVE",
        },
        {
            "model_id": "universal_lgbm_scale_norm_v1",
            "model_type": "lightgbm_scale_normalized",
            "version": "3.0.0",
            "domain_scope": "Residential, Commercial, Education, Industrial",
            "training_cutoff_utc": "chronological_85pct_seen",
            "artifact_path": "universal/artifacts/universal_lgbm.txt",
            "metrics_path": Path("universal/artifacts/universal_evaluation.json"),
            "status": "ACTIVE",
        },
        {
            "model_id": "industrial_lgbm_v1",
            "model_type": "lightgbm_scale_normalized_industrial",
            "version": "3.0.0",
            "domain_scope": "Industrial",
            "training_cutoff_utc": "chronological_85pct_industrial",
            "artifact_path": "universal/artifacts/industrial_lgbm.txt",
            "metrics_path": Path("universal/artifacts/industrial_evaluation.json"),
            "status": "ACTIVE",
        },
        {
            "model_id": "building_classifier_lgbm_v1",
            "model_type": "lightgbm_multiclass_classifier",
            "version": "3.0.0",
            "domain_scope": "Site-disjoint load profile classification",
            "training_cutoff_utc": "5fold_stratified_group",
            "artifact_path": "universal/artifacts/building_classifier.joblib",
            "metrics_path": Path("universal/artifacts/classification_report.json"),
            "status": "ACTIVE",
        },
        {
            "model_id": "universal_xgboost_v4",
            "model_type": "xgboost_scale_normalized",
            "version": "4.0.0",
            "domain_scope": "Residential, Commercial, Education, Industrial",
            "training_cutoff_utc": "chronological_85pct_seen",
            "artifact_path": "universal/artifacts/universal_xgb.json",
            "metrics_path": Path("universal/artifacts/v4_model_comparison.json"),
            "status": "VALIDATED",
        },
        {
            "model_id": "coldstart_lag_free_v4",
            "model_type": "lightgbm_lag_free_prior",
            "version": "4.0.0",
            "domain_scope": "Cold-start buildings (<24h meter history)",
            "training_cutoff_utc": "chronological_85pct_seen",
            "artifact_path": "universal/artifacts/coldstart_lgbm.txt",
            "metrics_path": Path("universal/artifacts/v4_model_comparison.json"),
            "status": "VALIDATED",
        },
    ]
    for mc in model_candidates:
        art = Path(mc["artifact_path"])
        if art.exists():
            mjson = json.loads(mc["metrics_path"].read_text(encoding="utf-8")) if mc["metrics_path"].exists() else None
            sha = hashlib.sha256(art.read_bytes()).hexdigest()
            existing_entry = session.get(ModelRegistryEntry, mc["model_id"])
            if existing_entry is None:
                session.add(
                    ModelRegistryEntry(
                        model_id=mc["model_id"],
                        model_type=mc["model_type"],
                        version=mc["version"],
                        domain_scope=mc["domain_scope"],
                        training_cutoff_utc=mc["training_cutoff_utc"],
                        artifact_path=mc["artifact_path"],
                        artifact_sha256=sha,
                        metrics_json=mjson,
                        lifecycle_status=mc["status"],
                        promoted_at_utc=datetime.now(timezone.utc),
                    )
                )
            elif existing_entry.artifact_sha256 != sha:
                existing_entry.artifact_sha256 = sha
                existing_entry.metrics_json = mjson

    # Seed verified Hog Education benchmark buildings under org_default
    for bid, disp in (
        ("Hog_education_Casandra", "Hog Education — Casandra"),
        ("Hog_education_Donnie", "Hog Education — Donnie"),
        ("Hog_education_Jewel", "Hog Education — Jewel"),
    ):
        if session.get(Building, bid) is None:
            session.add(
                Building(
                    building_id=bid,
                    organization_id="org_default",
                    display_name=disp,
                    building_category="Education",
                    building_subcategory="Education",
                    timezone="US/Central",
                    model_building_code=bid,
                    model_applicable=True,
                    forecasting_level=2,
                    enabled=True,
                )
            )

    # Seed illustrative default tariff record
    if session.get(TariffSetting, "tariff_default_org") is None:
        session.add(
            TariffSetting(
                id="tariff_default_org",
                organization_id="org_default",
                building_id=None,
                tariff_type="flat",
                currency="INR",
                flat_rate_per_kwh=8.0,
                carbon_factor_kg_per_kwh=0.71,
                assumption_source="Default illustrative Indian tariff assumption (₹8.00/kWh, 0.71 kg CO2/kWh) — not a site bill.",
            )
        )


def promote_model_version(session: Session, model_id: str) -> dict[str, Any]:
    """Promote VALIDATED/CANDIDATE/ARCHIVED model to ACTIVE and archive prior ACTIVE in same model_type."""
    target = session.get(ModelRegistryEntry, model_id)
    if target is None:
        raise KeyError(f"Model '{model_id}' not found in registry.")
    if target.lifecycle_status == "REJECTED":
        raise ValueError(f"Cannot promote rejected model '{model_id}'.")

    # Never promote solely without evaluation metrics attached
    if target.metrics_json is None:
        raise ValueError(f"Cannot promote model '{model_id}' without stored evaluation metrics.")

    prior_active = session.scalars(
        select(ModelRegistryEntry).where(
            ModelRegistryEntry.model_type == target.model_type,
            ModelRegistryEntry.lifecycle_status == "ACTIVE",
            ModelRegistryEntry.model_id != target.model_id,
        )
    ).all()
    archived_ids: list[str] = []
    for p in prior_active:
        p.lifecycle_status = "ARCHIVED"
        archived_ids.append(p.model_id)

    target.lifecycle_status = "ACTIVE"
    target.promoted_at_utc = datetime.now(timezone.utc)
    session.flush()
    return {
        "promoted_model_id": target.model_id,
        "lifecycle_status": target.lifecycle_status,
        "archived_previous": archived_ids,
    }


def ingest_readings_pg(
    session: Session,
    *,
    building_id: str,
    mode: str,
    rows: list[dict[str, Any]],
    source: str,
    provenance_class: str,
    meter_id: str | None = None,
) -> dict[str, int]:
    """Persist readings idempotently into PostgreSQL preserving revision history."""
    inserted = 0
    updated = 0
    duplicates = 0
    now_utc = datetime.now(timezone.utc)

    for row in rows:
        ts_raw = row["timestamp_utc"]
        ts_dt = ts_raw if isinstance(ts_raw, datetime) else datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
        if ts_dt.tzinfo is None:
            ts_dt = ts_dt.replace(tzinfo=timezone.utc)
        ts_dt = ts_dt.astimezone(timezone.utc)
        kwh = float(row["energy_kwh"])
        temp = None if row.get("temperature_c") is None else float(row["temperature_c"])

        existing = session.scalar(
            select(EnergyReading).where(
                EnergyReading.building_id == building_id,
                EnergyReading.mode == mode,
                EnergyReading.timestamp_utc == ts_dt,
                EnergyReading.is_latest.is_(True),
            )
        )
        if existing is None:
            session.add(
                EnergyReading(
                    building_id=building_id,
                    meter_id=meter_id,
                    mode=mode,
                    timestamp_utc=ts_dt,
                    interval_duration_seconds=int(row.get("interval_duration_seconds", 3600)),
                    energy_kwh=kwh,
                    average_power_kw=float(row.get("average_power_kw", kwh)),
                    temperature_c=temp,
                    received_at_utc=now_utc,
                    available_at_utc=now_utc,
                    source=source,
                    provenance_class=provenance_class,
                    quality_flag=str(row.get("quality_flag", "ok")),
                    revision=1,
                    is_latest=True,
                )
            )
            session.flush()
            inserted += 1
            continue

        same_kwh = abs(existing.energy_kwh - kwh) <= 1e-9
        same_temp = (existing.temperature_c is None and temp is None) or (
            existing.temperature_c is not None and temp is not None and abs(existing.temperature_c - temp) <= 1e-9
        )
        if same_kwh and same_temp:
            duplicates += 1
            continue

        next_rev = existing.revision + 1
        existing.is_latest = False
        session.flush()
        session.add(
            EnergyReading(
                building_id=building_id,
                meter_id=meter_id,
                mode=mode,
                timestamp_utc=ts_dt,
                interval_duration_seconds=int(row.get("interval_duration_seconds", 3600)),
                energy_kwh=kwh,
                average_power_kw=float(row.get("average_power_kw", kwh)),
                temperature_c=temp,
                received_at_utc=now_utc,
                available_at_utc=now_utc,
                source=source,
                provenance_class=provenance_class,
                quality_flag=str(row.get("quality_flag", "ok")),
                revision=next_rev,
                is_latest=True,
            )
        )
        session.flush()
        updated += 1

    return {"inserted": inserted, "updated": updated, "duplicates": duplicates}
