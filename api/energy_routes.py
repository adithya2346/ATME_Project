"""Backend API endpoints for the single-page sequential AI Energy Intelligence workflow."""

from __future__ import annotations

import logging
import math
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Literal

import anyio
import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status

from api.v1_routes import AuthContext, enforce_endpoint_rate_limit, require_auth, require_scope
from nilm.datasets import UCI_HOUSEHOLD_1MIN_CSV_GZ
from universal.energy_pipeline import (
    MAX_ANALYZE_CSV_BYTES,
    execute_sequential_energy_analysis,
    preprocess_uploaded_csv,
)

logger = logging.getLogger(__name__)

energy_router = APIRouter(prefix="/api/v1/energy", tags=["energy-intelligence"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_JOBS_LOCK = threading.Lock()
_ANALYZE_JOBS: dict[str, dict[str, Any]] = {}
_MAX_ANALYZE_JOBS = 128

_CLEAN_CSV_PATH = Path("data/clean.csv")


def _prune_jobs_unlocked() -> None:
    if len(_ANALYZE_JOBS) < _MAX_ANALYZE_JOBS:
        return
    oldest_id = min(_ANALYZE_JOBS.items(), key=lambda kv: kv[1].get("_created_mono", 0.0))[0]
    _ANALYZE_JOBS.pop(oldest_id, None)


def _validate_upload_metadata(file: UploadFile, raw_bytes: bytes) -> str:
    fname = (file.filename or "upload.csv").strip()
    if not fname.lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .csv files are supported for electricity consumption upload.",
        )
    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded CSV file is empty.")
    if len(raw_bytes) > MAX_ANALYZE_CSV_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Uploaded CSV file exceeds the 5 MB limit.",
        )
    return fname


def _validate_user_form(
    *,
    full_name: str,
    email: str,
    building_type: str,
    occupants: int,
    area_sqft: float,
    location: str,
    tariff_inr_per_kwh: float,
    monthly_budget_inr: float,
) -> dict[str, Any]:
    clean_name = full_name.strip()
    clean_email = email.strip()
    clean_loc = location.strip()
    if len(clean_name) < 2:
        raise HTTPException(status_code=422, detail="Full Name must be at least 2 characters.")
    if not _EMAIL_RE.match(clean_email):
        raise HTTPException(status_code=422, detail="Enter a valid Email Address.")
    if len(clean_loc) < 2:
        raise HTTPException(status_code=422, detail="Location must be at least 2 characters.")
    if not math.isfinite(area_sqft) or area_sqft <= 0:
        raise HTTPException(status_code=422, detail="Building Area must be greater than 0 sq ft.")
    if not math.isfinite(tariff_inr_per_kwh) or tariff_inr_per_kwh < 0:
        raise HTTPException(status_code=422, detail="Electricity Tariff must be a finite non-negative number.")
    if not math.isfinite(monthly_budget_inr) or monthly_budget_inr < 0:
        raise HTTPException(status_code=422, detail="Monthly Electricity Budget must be non-negative.")

    return {
        "full_name": clean_name,
        "email": clean_email,
        "building_type": building_type.strip(),
        "occupants": int(occupants),
        "area_sqft": float(area_sqft),
        "location": clean_loc,
        "tariff_inr_per_kwh": float(tariff_inr_per_kwh),
        "monthly_budget_inr": float(monthly_budget_inr),
    }


def _resolve_request_id(request: Request) -> str:
    raw = (request.headers.get("X-Request-ID") or "").strip()
    if raw and re.fullmatch(r"[A-Za-z0-9._-]{1,64}", raw):
        return raw
    return f"req_{uuid.uuid4().hex[:12]}"


def _run_background_job(
    job_id: str,
    raw_bytes: bytes,
    filename: str,
    user_details: dict[str, Any],
    request_id: str,
) -> None:
    def _on_step(step: str, step_status: str, result: dict[str, Any] | None, err: str | None) -> None:
        with _JOBS_LOCK:
            job = _ANALYZE_JOBS.get(job_id)
            if not job:
                return
            job["steps"][step] = {"status": step_status, "error": err}
            if step == "forecasting" and result is not None:
                job["forecast_result"] = result
            elif step == "nilm" and result is not None:
                job["nilm_result"] = result
            elif step == "recommendations" and result is not None:
                job["recommendation_result"] = result

    try:
        out = execute_sequential_energy_analysis(
            raw_bytes,
            filename=filename,
            user_details=user_details,
            on_step_update=_on_step,
        )
        with _JOBS_LOCK:
            job = _ANALYZE_JOBS.get(job_id)
            if job:
                job["status"] = "completed"
                job["generated_at_utc"] = out["generated_at_utc"]
                job["user_details"] = out["user_details"]
                job["csv_metadata"] = out["csv_metadata"]
                job["summary"] = out["summary"]
    except ValueError as exc:
        logger.warning("Energy analysis background job %s validation error (request_id=%s): %s", job_id, request_id, exc)
        with _JOBS_LOCK:
            job = _ANALYZE_JOBS.get(job_id)
            if job:
                job["status"] = "failed"
                job["error"] = str(exc)
    except Exception:
        logger.exception("Energy analysis background job %s failed (request_id=%s)", job_id, request_id)
        with _JOBS_LOCK:
            job = _ANALYZE_JOBS.get(job_id)
            if job:
                job["status"] = "failed"
                job["error"] = f"Energy analysis failed (reference: {request_id})."


@energy_router.post("/analyze")
async def analyze_energy_consumption(
    request: Request,
    file: UploadFile = File(...),
    full_name: str = Form(...),
    email: str = Form(...),
    building_type: str = Form(...),
    occupants: int = Form(..., ge=1, le=50000),
    area_sqft: float = Form(..., gt=0.0, le=50_000_000.0),
    location: str = Form(...),
    tariff_inr_per_kwh: float = Form(..., ge=0.0, le=500.0),
    monthly_budget_inr: float = Form(..., ge=0.0, le=1_000_000_000.0),
    async_mode: bool = Query(False),
    ctx: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    """Validate user inputs + CSV and execute XGBoost -> NILM -> Recommendations sequentially without blocking the event loop."""
    request_id = _resolve_request_id(request)
    require_scope(ctx, "analyze")
    enforce_endpoint_rate_limit(
        request,
        bucket="analyze",
        env_var="ENERGIX_ANALYZE_RATE_LIMIT_PER_MIN",
        default_limit=20,
        label="analysis requests",
    )
    user_details = _validate_user_form(
        full_name=full_name,
        email=email,
        building_type=building_type,
        occupants=occupants,
        area_sqft=area_sqft,
        location=location,
        tariff_inr_per_kwh=tariff_inr_per_kwh,
        monthly_budget_inr=monthly_budget_inr,
    )
    raw_bytes = await file.read()
    filename = _validate_upload_metadata(file, raw_bytes)

    # Validate & preprocess CSV synchronously first so malformed uploads fail immediately with HTTP 400
    try:
        prep = await anyio.to_thread.run_sync(
            lambda: preprocess_uploaded_csv(
                raw_bytes,
                filename=filename,
                building_type=user_details["building_type"],
                area_sqft=user_details["area_sqft"],
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if async_mode:
        job_id = f"energy_{uuid.uuid4().hex[:12]}"
        job_record: dict[str, Any] = {
            "job_id": job_id,
            "organization_id": ctx.org_id,
            "actor_id": ctx.actor_id,
            "status": "processing",
            "error": None,
            "_created_mono": time.monotonic(),
            "user_details": {
                **user_details,
                "normalized_category": prep.building_category,
                "floor_area_m2": prep.floor_area_m2,
            },
            "csv_metadata": {
                "filename": prep.filename,
                "file_size_bytes": prep.file_size_bytes,
                "sampling_interval_seconds": prep.sampling_interval_seconds,
                "value_source_column": prep.value_source_column,
                "value_source_unit": prep.value_source_unit,
                "raw_rows": prep.raw_rows,
                "valid_rows": prep.valid_rows,
                "missing_values_count": prep.missing_values_count,
                "duplicate_timestamps_dropped": prep.duplicate_timestamps_dropped,
                "imputed_intervals": prep.imputed_intervals,
                "preview_rows": prep.preview_rows,
            },
            "steps": {
                "forecasting": {"status": "waiting", "error": None},
                "nilm": {"status": "waiting", "error": None},
                "recommendations": {"status": "waiting", "error": None},
            },
            "forecast_result": None,
            "nilm_result": None,
            "recommendation_result": None,
            "summary": None,
        }
        with _JOBS_LOCK:
            _prune_jobs_unlocked()
            _ANALYZE_JOBS[job_id] = job_record

        worker = threading.Thread(
            target=_run_background_job,
            args=(job_id, raw_bytes, filename, user_details, request_id),
            daemon=True,
        )
        worker.start()
        return {k: v for k, v in job_record.items() if not k.startswith("_") and k not in {"organization_id", "actor_id"}}

    try:
        return await anyio.to_thread.run_sync(
            lambda: execute_sequential_energy_analysis(
                raw_bytes,
                filename=filename,
                user_details=user_details,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Energy analysis pipeline failure (request_id=%s)", request_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Energy analysis failed (reference: {request_id}).",
        ) from exc


@energy_router.get("/analyze/{job_id}")
def get_energy_analysis_job(
    job_id: str,
    ctx: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    """Poll progressive step statuses and completed model outputs for an async energy analysis run."""
    with _JOBS_LOCK:
        job = _ANALYZE_JOBS.get(job_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Analysis job '{job_id}' not found.")
        if job["organization_id"] != ctx.org_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden: analysis job belongs to another organization.")
        return {k: v for k, v in job.items() if not k.startswith("_") and k not in {"organization_id", "actor_id"}}


@energy_router.get("/sample-csv")
def download_sample_energy_csv(
    kind: Literal["hourly", "residential_1min"] = Query("hourly"),
    _ctx: AuthContext = Depends(require_auth),
) -> Response:
    """Return a bounded real sample CSV slice from committed BDG2 hourly data or local UCI 1-minute household data."""
    if kind == "hourly":
        if not _CLEAN_CSV_PATH.exists():
            raise HTTPException(status_code=404, detail="Sample hourly dataset unavailable.")
        df = pd.read_csv(_CLEAN_CSV_PATH)
        sub = df[df["building_id"] == "Hog_education_Casandra"].tail(192)[["timestamp", "kwh", "temp_c"]]
        csv_body = sub.to_csv(index=False)
        return Response(
            content=csv_body,
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="sample_hourly_building.csv"'},
        )

    if not UCI_HOUSEHOLD_1MIN_CSV_GZ.exists():
        raise HTTPException(
            status_code=404,
            detail="UCI 1-minute household sample archive is unavailable on this host.",
        )
    df = pd.read_csv(UCI_HOUSEHOLD_1MIN_CSV_GZ, compression="gzip", nrows=1500)
    sub = df[["timestamp_utc", "energy_kwh", "Global_active_power"]]
    return Response(
        content=sub.to_csv(index=False),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="sample_residential_1min_uci.csv"'},
    )
