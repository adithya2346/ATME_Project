"""Backend API endpoints for the single-page sequential AI Energy Intelligence workflow."""

from __future__ import annotations

import copy
import logging
import math
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import anyio
import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from sqlalchemy.orm import Session, sessionmaker

from api.v1_routes import (
    AuthContext,
    enforce_endpoint_rate_limit,
    get_pg_session,
    get_pg_session_factory,
    require_auth,
    require_scope,
)
from db.models import BackgroundJob
from nilm.datasets import UCI_HOUSEHOLD_1MIN_CSV_GZ
from universal.energy_pipeline import (
    MAX_ANALYZE_CSV_BYTES,
    execute_sequential_energy_analysis,
    preprocess_uploaded_csv,
)

logger = logging.getLogger(__name__)

energy_router = APIRouter(prefix="/api/v1/energy", tags=["energy-intelligence"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_CLEAN_CSV_PATH = Path("data/clean.csv")
_STEP_PROGRESS = {"forecasting": 33.3, "nilm": 66.7, "recommendations": 100.0}


def _json_safe(value: Any) -> Any:
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _serialize_analysis_job(job: BackgroundJob) -> dict[str, Any]:
    raw_snap = copy.deepcopy(job.result_json) if isinstance(job.result_json, dict) else {}
    raw_snap.setdefault("job_id", job.job_id)
    if job.status in {"queued", "running"}:
        ui_status = "processing"
    elif job.status == "completed":
        ui_status = "completed"
    else:
        ui_status = "failed"
    raw_snap["status"] = ui_status
    if ui_status == "failed" and not raw_snap.get("error"):
        raw_snap["error"] = job.failure_reason or "Analysis job failed."
    raw_snap.setdefault("steps", {
        "forecasting": {"status": "waiting", "error": None},
        "nilm": {"status": "waiting", "error": None},
        "recommendations": {"status": "waiting", "error": None},
    })
    return raw_snap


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
    session_factory: sessionmaker[Session],
) -> None:
    def _mutate_job(mutator: Any) -> None:
        s = session_factory()
        try:
            job = s.get(BackgroundJob, job_id)
            if job is None:
                return
            mutator(job)
            s.commit()
        except Exception:
            s.rollback()
            logger.exception("Failed updating BackgroundJob %s state (request_id=%s)", job_id, request_id)
        finally:
            s.close()

    def _on_step(step: str, step_status: str, result: dict[str, Any] | None, err: str | None) -> None:
        def _apply(job: BackgroundJob) -> None:
            snap = copy.deepcopy(job.result_json) if isinstance(job.result_json, dict) else {"job_id": job.job_id}
            steps = dict(snap.get("steps") or {})
            steps[step] = {"status": step_status, "error": err}
            snap["steps"] = steps
            if step == "forecasting" and result is not None:
                snap["forecast_result"] = _json_safe(result)
            elif step == "nilm" and result is not None:
                snap["nilm_result"] = _json_safe(result)
            elif step == "recommendations" and result is not None:
                snap["recommendation_result"] = _json_safe(result)
            if step_status == "completed":
                job.progress_pct = max(float(job.progress_pct or 0.0), _STEP_PROGRESS.get(step, 0.0))
            job.result_json = _json_safe(snap)

        _mutate_job(_apply)

    try:
        out = execute_sequential_energy_analysis(
            raw_bytes,
            filename=filename,
            user_details=user_details,
            on_step_update=_on_step,
        )

        def _finish(job: BackgroundJob) -> None:
            snap = copy.deepcopy(job.result_json) if isinstance(job.result_json, dict) else {"job_id": job.job_id}
            snap["status"] = "completed"
            snap["generated_at_utc"] = out["generated_at_utc"]
            snap["user_details"] = out["user_details"]
            snap["csv_metadata"] = out["csv_metadata"]
            snap["summary"] = out["summary"]
            job.status = "completed"
            job.progress_pct = 100.0
            job.completed_at_utc = datetime.now(timezone.utc)
            job.result_json = _json_safe(snap)

        _mutate_job(_finish)
    except ValueError as exc:
        logger.warning("Energy analysis background job %s validation error (request_id=%s): %s", job_id, request_id, exc)
        err_msg = str(exc)

        def _fail_val(job: BackgroundJob) -> None:
            snap = copy.deepcopy(job.result_json) if isinstance(job.result_json, dict) else {"job_id": job.job_id}
            snap["status"] = "failed"
            snap["error"] = err_msg
            job.status = "failed"
            job.completed_at_utc = datetime.now(timezone.utc)
            job.failure_reason = err_msg
            job.result_json = _json_safe(snap)

        _mutate_job(_fail_val)
    except Exception:
        logger.exception("Energy analysis background job %s failed (request_id=%s)", job_id, request_id)
        safe_msg = f"Energy analysis failed (reference: {request_id})."

        def _fail_exc(job: BackgroundJob) -> None:
            snap = copy.deepcopy(job.result_json) if isinstance(job.result_json, dict) else {"job_id": job.job_id}
            snap["status"] = "failed"
            snap["error"] = safe_msg
            job.status = "failed"
            job.completed_at_utc = datetime.now(timezone.utc)
            job.failure_reason = safe_msg
            job.result_json = _json_safe(snap)

        _mutate_job(_fail_exc)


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
    session: Session = Depends(get_pg_session, scope="function"),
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
            "status": "processing",
            "error": None,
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
        session_factory = get_pg_session_factory()
        session.add(
            BackgroundJob(
                job_id=job_id,
                organization_id=ctx.org_id,
                job_type="energy_analysis",
                target_id=prep.filename[:64],
                status="running",
                progress_pct=0.0,
                started_at_utc=datetime.now(timezone.utc),
                result_json=_json_safe(job_record),
            )
        )
        session.commit()

        worker = threading.Thread(
            target=_run_background_job,
            args=(job_id, raw_bytes, filename, user_details, request_id, session_factory),
            daemon=True,
        )
        worker.start()
        return job_record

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
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    """Poll progressive step statuses and completed model outputs for a PostgreSQL-backed analysis job."""
    job = session.get(BackgroundJob, job_id)
    if job is None or job.job_type != "energy_analysis" or job.organization_id != ctx.org_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Analysis job '{job_id}' not found.")
    return _serialize_analysis_job(job)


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
