"""Phase B6: Authenticated PostgreSQL-backed NILM & Appliance Intelligence API routes."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
import pandas as pd
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from api.v1_routes import AuthContext, _get_org_building, enforce_endpoint_rate_limit, get_pg_session, require_auth, require_scope
from db.models import (
    Appliance,
    ApplianceEvent,
    AppliancePrediction,
    ApplianceType,
    AuditEvent,
    EnergyReading,
    Meter,
    NilmInferenceRun,
    NilmModelVersion,
)
from nilm.datasets import UCI_HOUSEHOLD_1MIN_CSV_GZ, UCI_SUBMETERS
from nilm.estimation import DomainApplicabilityError, check_nilm_eligibility, run_nilm_disaggregation
from nilm.models import EVAL_REPORT_PATH, MANIFEST_PATH
from nilm.personalization import supported_appliance_catalog, validate_appliance_registration
from nilm.preprocessing import InsufficientResolutionError, TARGET_CIRCUITS
from nilm.refit import REFIT_LOCAL_DIR, RefitArchiveError, list_local_refit_status, validate_and_import_refit_csv

nilm_router = APIRouter(prefix="/api/v1", tags=["nilm-appliances"])


def _seed_nilm_catalog_and_models(session: Session) -> None:
    """Idempotently populate appliance_types and active NILM model metadata in PostgreSQL."""
    for code, meta in UCI_SUBMETERS.items():
        if session.get(ApplianceType, code) is None:
            session.add(
                ApplianceType(
                    code=code,
                    display_name=meta["display_name"],
                    category=meta["category"],
                    on_threshold_watts=float(meta["on_threshold_watts"]),
                    applicable_domains_json=meta["applicable_domains"],
                    description=(
                        f"Circuit submeter '{meta['column']}' from UCI Household Power (ID 235). "
                        f"Outputs are NILM estimates unless directly metered."
                    ),
                )
            )

    if MANIFEST_PATH.exists():
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        eval_metrics = (
            json.loads(EVAL_REPORT_PATH.read_text(encoding="utf-8")).get("test_metrics", {})
            if EVAL_REPORT_PATH.exists()
            else {}
        )
        ver_id = f"nilm_{manifest['active_model']}_1_0_0"
        if session.get(NilmModelVersion, ver_id) is None:
            session.add(
                NilmModelVersion(
                    id=ver_id,
                    model_name=manifest["active_model"],
                    version="1.0.0",
                    artifact_path=manifest["artifact_path"],
                    artifact_sha256=manifest.get("artifact_sha256"),
                    supported_domains_json=manifest.get("supported_domains", ["residential"]),
                    max_sampling_interval_seconds=int(manifest.get("max_sampling_interval_seconds", 60)),
                    metrics_json=eval_metrics,
                    is_active=True,
                )
            )
    session.flush()


class RegisterApplianceRequest(BaseModel):
    building_id: str = Field(..., min_length=2, max_length=64)
    appliance_type_code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=128)
    rated_power_w: float | None = Field(default=None, gt=0.0, le=1_000_000.0)
    confirmed_by_user: bool = True


class UpdateApplianceRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=128)
    rated_power_w: float | None = Field(default=None, gt=0.0, le=1_000_000.0)
    confirmed_by_user: bool | None = None


class NilmReadingPoint(BaseModel):
    timestamp_utc: datetime
    value: float = Field(..., ge=0.0)


class RunNilmInferenceRequest(BaseModel):
    building_id: str = Field(..., min_length=2, max_length=64)
    unit: str = Field(default="W")
    sampling_interval_seconds: int | None = Field(default=None, ge=1, le=86400)
    readings: list[NilmReadingPoint] | None = Field(default=None, max_length=5000)


@nilm_router.get("/appliances")
def list_appliances(
    building_id: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    _seed_nilm_catalog_and_models(session)
    stmt = select(Appliance).where(Appliance.organization_id == ctx.org_id)
    if building_id:
        bld = _get_org_building(session, building_id, ctx)
        stmt = stmt.where(Appliance.building_id == bld.building_id)

    rows = list(session.scalars(stmt.order_by(Appliance.created_at_utc.desc())).all())
    return {
        "appliances": [
            {
                "id": r.id,
                "building_id": r.building_id,
                "appliance_type_code": r.appliance_type_code,
                "name": r.name,
                "rated_power_w": r.rated_power_w,
                "confirmed_by_user": r.confirmed_by_user,
                "created_at_utc": r.created_at_utc.isoformat(),
            }
            for r in rows
        ],
        "supported_catalog": supported_appliance_catalog(),
    }


@nilm_router.post("/appliances", status_code=status.HTTP_201_CREATED)
def register_appliance(
    req: RegisterApplianceRequest,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "ingest")
    _seed_nilm_catalog_and_models(session)
    bld = _get_org_building(session, req.building_id, ctx)
    try:
        meta = validate_appliance_registration(
            appliance_type_code=req.appliance_type_code,
            building_domain=bld.building_category,
            rated_power_w=req.rated_power_w,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    app_id = f"app_{uuid.uuid4().hex[:12]}"
    rec = Appliance(
        id=app_id,
        building_id=bld.building_id,
        organization_id=ctx.org_id,
        appliance_type_code=meta["appliance_type_code"],
        name=req.name.strip(),
        rated_power_w=req.rated_power_w,
        confirmed_by_user=req.confirmed_by_user,
    )
    session.add(rec)
    session.add(
        AuditEvent(
            organization_id=ctx.org_id,
            actor_id=ctx.actor_id,
            action="register_appliance",
            resource=app_id,
            outcome="success",
        )
    )
    session.flush()
    return {
        "id": rec.id,
        "building_id": rec.building_id,
        "appliance_type_code": rec.appliance_type_code,
        "name": rec.name,
        "rated_power_w": rec.rated_power_w,
        "confirmed_by_user": rec.confirmed_by_user,
        "nilm_supported": meta["nilm_supported"],
    }


def _get_org_appliance(session: Session, appliance_id: str, ctx: AuthContext) -> Appliance:
    rec = session.get(Appliance, appliance_id)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"Appliance '{appliance_id}' not found.")
    if rec.organization_id != ctx.org_id:
        raise HTTPException(status_code=403, detail="Forbidden: appliance belongs to another organization.")
    return rec


@nilm_router.get("/appliances/{appliance_id}")
def get_appliance_detail(
    appliance_id: str,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    rec = _get_org_appliance(session, appliance_id, ctx)
    latest_pred = session.scalar(
        select(AppliancePrediction)
        .where(
            AppliancePrediction.building_id == rec.building_id,
            AppliancePrediction.appliance_type_code == rec.appliance_type_code,
        )
        .order_by(desc(AppliancePrediction.timestamp_utc))
    )
    return {
        "id": rec.id,
        "building_id": rec.building_id,
        "appliance_type_code": rec.appliance_type_code,
        "name": rec.name,
        "rated_power_w": rec.rated_power_w,
        "confirmed_by_user": rec.confirmed_by_user,
        "latest_estimate": (
            {
                "timestamp_utc": latest_pred.timestamp_utc.isoformat(),
                "estimated_power_w": latest_pred.estimated_power_w,
                "estimated_energy_kwh": latest_pred.estimated_energy_kwh,
                "operating_state": latest_pred.operating_state,
                "is_measured": latest_pred.is_measured,
                "estimation_method": latest_pred.estimation_method,
            }
            if latest_pred
            else None
        ),
    }


@nilm_router.patch("/appliances/{appliance_id}")
def update_appliance(
    appliance_id: str,
    req: UpdateApplianceRequest,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "ingest")
    rec = _get_org_appliance(session, appliance_id, ctx)
    if req.name is not None:
        rec.name = req.name.strip()
    if req.rated_power_w is not None:
        rec.rated_power_w = req.rated_power_w
    if req.confirmed_by_user is not None:
        rec.confirmed_by_user = req.confirmed_by_user
    session.flush()
    return {
        "id": rec.id,
        "building_id": rec.building_id,
        "name": rec.name,
        "rated_power_w": rec.rated_power_w,
        "confirmed_by_user": rec.confirmed_by_user,
    }


@nilm_router.delete("/appliances/{appliance_id}")
def delete_appliance(
    appliance_id: str,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    require_scope(ctx, "ingest")
    rec = _get_org_appliance(session, appliance_id, ctx)
    session.delete(rec)
    session.flush()
    return {"deleted": True, "id": appliance_id}


@nilm_router.get("/appliances/{appliance_id}/consumption")
def get_appliance_consumption(
    appliance_id: str,
    limit: int = Query(default=240, ge=1, le=2000),
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    rec = _get_org_appliance(session, appliance_id, ctx)
    preds = list(
        session.scalars(
            select(AppliancePrediction)
            .where(
                AppliancePrediction.building_id == rec.building_id,
                AppliancePrediction.appliance_type_code == rec.appliance_type_code,
            )
            .order_by(desc(AppliancePrediction.timestamp_utc))
            .limit(limit)
        ).all()
    )
    preds.reverse()
    evts = list(
        session.scalars(
            select(ApplianceEvent)
            .where(
                ApplianceEvent.building_id == rec.building_id,
                ApplianceEvent.appliance_type_code == rec.appliance_type_code,
            )
            .order_by(desc(ApplianceEvent.start_utc))
            .limit(50)
        ).all()
    )
    return {
        "appliance": {
            "id": rec.id,
            "building_id": rec.building_id,
            "appliance_type_code": rec.appliance_type_code,
            "name": rec.name,
        },
        "is_measured": False,
        "provenance_note": "Estimated by CausalSeq2PointCNN NILM from aggregate telemetry, not direct plug metering.",
        "series": [
            {
                "timestamp_utc": p.timestamp_utc.isoformat(),
                "estimated_power_w": p.estimated_power_w,
                "estimated_energy_kwh": p.estimated_energy_kwh,
                "operating_state": p.operating_state,
                "unallocated_residual_w": p.unallocated_residual_w,
                "is_measured": p.is_measured,
                "estimation_method": p.estimation_method,
            }
            for p in preds
        ],
        "events": [
            {
                "start_utc": e.start_utc.isoformat(),
                "end_utc": e.end_utc.isoformat(),
                "duration_intervals": e.duration_intervals,
                "peak_power_w": e.peak_power_w,
                "estimated_energy_kwh": e.estimated_energy_kwh,
                "is_measured": e.is_measured,
            }
            for e in evts
        ],
    }


@nilm_router.get("/nilm/eligibility/{building_id}")
def get_nilm_eligibility(
    building_id: str,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    bld = _get_org_building(session, building_id, ctx)
    meter = session.scalar(select(Meter).where(Meter.building_id == bld.building_id))
    latest_reading = session.scalar(
        select(EnergyReading)
        .where(EnergyReading.building_id == bld.building_id, EnergyReading.is_latest.is_(True))
        .order_by(desc(EnergyReading.timestamp_utc))
    )
    interval_sec = int(
        meter.sampling_interval_seconds
        if meter
        else (latest_reading.interval_duration_seconds if latest_reading else 3600)
    )
    apps = list(session.scalars(select(Appliance).where(Appliance.building_id == bld.building_id)).all())
    elig = check_nilm_eligibility(
        building_domain=bld.building_category,
        sampling_interval_seconds=interval_sec,
        confirmed_appliance_types=[a.appliance_type_code for a in apps],
    )
    elig["building_id"] = bld.building_id
    return elig


@nilm_router.post("/nilm/inference", status_code=status.HTTP_201_CREATED)
def run_nilm_inference_endpoint(
    request: Request,
    req: RunNilmInferenceRequest,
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
    _seed_nilm_catalog_and_models(session)
    bld = _get_org_building(session, req.building_id, ctx)
    meter = session.scalar(select(Meter).where(Meter.building_id == bld.building_id))
    declared_interval = int(
        req.sampling_interval_seconds
        if req.sampling_interval_seconds is not None
        else (meter.sampling_interval_seconds if meter else 3600)
    )

    if req.readings is not None and len(req.readings) > 0:
        frame = pd.DataFrame(
            [{"timestamp_utc": r.timestamp_utc, "value": r.value} for r in req.readings]
        )
        unit = req.unit
    else:
        db_rows = list(
            session.scalars(
                select(EnergyReading)
                .where(EnergyReading.building_id == bld.building_id, EnergyReading.is_latest.is_(True))
                .order_by(desc(EnergyReading.timestamp_utc))
                .limit(1440)
            ).all()
        )
        if not db_rows:
            raise HTTPException(
                status_code=409,
                detail="No meter readings available for NILM inference; ingest 1-minute readings first.",
            )
        db_rows.reverse()
        if req.sampling_interval_seconds is None and meter is None:
            declared_interval = int(db_rows[-1].interval_duration_seconds)
        frame = pd.DataFrame(
            [{"timestamp_utc": r.timestamp_utc, "value": r.energy_kwh} for r in db_rows]
        )
        unit = "kWh"

    apps = list(session.scalars(select(Appliance).where(Appliance.building_id == bld.building_id)).all())
    app_dicts = [
        {"id": a.id, "name": a.name, "appliance_type_code": a.appliance_type_code}
        for a in apps
    ]

    try:
        result = run_nilm_disaggregation(
            readings_df=frame,
            building_domain=bld.building_category,
            sampling_interval_seconds=declared_interval,
            unit=unit,
            confirmed_appliances=app_dicts,
        )
    except (InsufficientResolutionError, DomainApplicabilityError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    run_id = f"nilm_{uuid.uuid4().hex[:12]}"
    model_ver_id = f"nilm_{result['model_name']}_1_0_0"
    run_row = NilmInferenceRun(
        run_id=run_id,
        building_id=bld.building_id,
        organization_id=ctx.org_id,
        model_version_id=model_ver_id,
        sampling_interval_seconds=declared_interval,
        points_analyzed=int(result["points_analyzed"]),
        aggregate_energy_kwh=float(result["aggregate_energy_kwh"]),
        disaggregated_energy_kwh=float(result["disaggregated_energy_kwh"]),
        unallocated_residual_kwh=float(result["unallocated_residual_kwh"]),
        is_measured=False,
        provenance_disclosure=result["provenance_disclosure"],
        recommendations_json=result["recommendations"],
    )
    session.add(run_row)
    session.flush()

    pred_objs = [
        AppliancePrediction(
            run_id=run_id,
            building_id=bld.building_id,
            appliance_id=p["appliance_id"],
            appliance_type_code=p["appliance_type_code"],
            timestamp_utc=datetime.fromisoformat(p["timestamp_utc"]),
            estimated_power_w=float(p["estimated_power_w"]),
            estimated_energy_kwh=float(p["estimated_energy_kwh"]),
            operating_state=p["operating_state"],
            unallocated_residual_w=float(p["unallocated_residual_w"]),
            is_measured=False,
            estimation_method=p["estimation_method"],
        )
        for p in result["predictions"]
    ]
    evt_objs = [
        ApplianceEvent(
            run_id=run_id,
            building_id=bld.building_id,
            appliance_id=None,
            appliance_type_code=e["appliance_type_code"],
            start_utc=datetime.fromisoformat(e["start_utc"]),
            end_utc=datetime.fromisoformat(e["end_utc"]),
            duration_intervals=int(e["duration_intervals"]),
            peak_power_w=float(e["peak_power_w"]),
            estimated_energy_kwh=float(e["estimated_energy_kwh"]),
            is_measured=False,
        )
        for e in result["events"]
    ]
    session.add_all(pred_objs)
    session.add_all(evt_objs)
    session.add(
        AuditEvent(
            organization_id=ctx.org_id,
            actor_id=ctx.actor_id,
            action="run_nilm_inference",
            resource=bld.building_id,
            outcome=run_id,
        )
    )
    session.flush()

    return {
        "run_id": run_id,
        "building_id": bld.building_id,
        **{k: v for k, v in result.items() if k != "predictions"},
        "prediction_count": len(pred_objs),
        "sample_predictions": result["predictions"][-30:],
    }


@nilm_router.get("/nilm/latest/{building_id}")
def get_latest_nilm(
    building_id: str,
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    bld = _get_org_building(session, building_id, ctx)
    run_row = session.scalar(
        select(NilmInferenceRun)
        .where(NilmInferenceRun.building_id == bld.building_id)
        .order_by(desc(NilmInferenceRun.created_at_utc))
    )
    if run_row is None:
        return {
            "building_id": bld.building_id,
            "has_nilm_run": False,
            "eligibility": get_nilm_eligibility(bld.building_id, ctx=ctx, session=session),
        }

    preds = list(
        session.scalars(
            select(AppliancePrediction)
            .where(AppliancePrediction.run_id == run_row.run_id)
            .order_by(AppliancePrediction.timestamp_utc.asc())
        ).all()
    )
    evts = list(
        session.scalars(
            select(ApplianceEvent)
            .where(ApplianceEvent.run_id == run_row.run_id)
            .order_by(ApplianceEvent.start_utc.asc())
        ).all()
    )

    by_type: dict[str, dict[str, Any]] = {}
    for p in preds:
        bucket = by_type.setdefault(
            p.appliance_type_code,
            {
                "appliance_type_code": p.appliance_type_code,
                "display_name": UCI_SUBMETERS.get(p.appliance_type_code, {}).get("display_name", p.appliance_type_code),
                "estimated_energy_kwh": 0.0,
                "powers": [],
                "active_intervals": 0,
                "total_intervals": 0,
                "is_measured": False,
            },
        )
        bucket["estimated_energy_kwh"] += p.estimated_energy_kwh
        bucket["powers"].append(p.estimated_power_w)
        bucket["total_intervals"] += 1
        if p.operating_state == "ON":
            bucket["active_intervals"] += 1

    summary_by_circuit = []
    for item in by_type.values():
        powers = item.pop("powers")
        item["estimated_energy_kwh"] = round(item["estimated_energy_kwh"], 4)
        item["share_of_aggregate"] = round(
            item["estimated_energy_kwh"] / max(run_row.aggregate_energy_kwh, 1e-6), 4
        )
        item["mean_power_w"] = round(sum(powers) / max(len(powers), 1), 2)
        item["peak_power_w"] = round(max(powers), 2) if powers else 0.0
        summary_by_circuit.append(item)

    return {
        "building_id": bld.building_id,
        "has_nilm_run": True,
        "capability_label": "Residential Circuit-Level Estimation (UCI ID 235)",
        "is_individual_appliance_model": False,
        "supported_circuit_classes": list(TARGET_CIRCUITS),
        "data_quality_status": "insufficient_warmup" if run_row.points_analyzed < 60 else "ok",
        "run_id": run_row.run_id,
        "model_version_id": run_row.model_version_id,
        "created_at_utc": run_row.created_at_utc.isoformat(),
        "sampling_interval_seconds": run_row.sampling_interval_seconds,
        "points_analyzed": run_row.points_analyzed,
        "aggregate_energy_kwh": round(run_row.aggregate_energy_kwh, 4),
        "disaggregated_energy_kwh": round(run_row.disaggregated_energy_kwh, 4),
        "unallocated_residual_kwh": round(run_row.unallocated_residual_kwh, 4),
        "residual_share": round(
            run_row.unallocated_residual_kwh / max(run_row.aggregate_energy_kwh, 1e-6), 4
        ),
        "is_measured": run_row.is_measured,
        "applicability_limitations": [
            "Trained on 1 household's grouped circuit submeters (UCI ID 235), NOT individual plug sensors.",
            "Laundry circuit recall is low (test F1=0.1807); unallocated residual captures unmonitored appliances.",
        ],
        "provenance_disclosure": run_row.provenance_disclosure,
        "summary_by_circuit": summary_by_circuit,
        "recommendations": run_row.recommendations_json or [],
        "events": [
            {
                "appliance_type_code": e.appliance_type_code,
                "start_utc": e.start_utc.isoformat(),
                "end_utc": e.end_utc.isoformat(),
                "duration_intervals": e.duration_intervals,
                "peak_power_w": e.peak_power_w,
                "estimated_energy_kwh": e.estimated_energy_kwh,
                "is_measured": e.is_measured,
            }
            for e in evts
        ],
        "predictions": [
            {
                "timestamp_utc": p.timestamp_utc.isoformat(),
                "appliance_type_code": p.appliance_type_code,
                "estimated_power_w": p.estimated_power_w,
                "estimated_energy_kwh": p.estimated_energy_kwh,
                "operating_state": p.operating_state,
                "unallocated_residual_w": p.unallocated_residual_w,
                "is_measured": p.is_measured,
            }
            for p in preds[-720:]
        ],
    }


@nilm_router.get("/nilm/history/{building_id}")
def get_nilm_history(
    building_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> list[dict[str, Any]]:
    bld = _get_org_building(session, building_id, ctx)
    runs = list(
        session.scalars(
            select(NilmInferenceRun)
            .where(NilmInferenceRun.building_id == bld.building_id)
            .order_by(desc(NilmInferenceRun.created_at_utc))
            .limit(limit)
        ).all()
    )
    return [
        {
            "run_id": r.run_id,
            "model_version_id": r.model_version_id,
            "points_analyzed": r.points_analyzed,
            "aggregate_energy_kwh": round(r.aggregate_energy_kwh, 4),
            "disaggregated_energy_kwh": round(r.disaggregated_energy_kwh, 4),
            "unallocated_residual_kwh": round(r.unallocated_residual_kwh, 4),
            "is_measured": r.is_measured,
            "created_at_utc": r.created_at_utc.isoformat(),
        }
        for r in runs
    ]


@nilm_router.get("/nilm/metrics")
def get_nilm_metrics(
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    _seed_nilm_catalog_and_models(session)
    if not EVAL_REPORT_PATH.exists():
        raise HTTPException(status_code=503, detail="NILM evaluation artifact not generated yet.")
    return json.loads(EVAL_REPORT_PATH.read_text(encoding="utf-8"))


@nilm_router.get("/nilm/models")
def get_nilm_models(
    ctx: AuthContext = Depends(require_auth),
    session: Session = Depends(get_pg_session, scope="function"),
) -> dict[str, Any]:
    _seed_nilm_catalog_and_models(session)
    rows = list(session.scalars(select(NilmModelVersion)).all())
    return {
        "models": [
            {
                "id": m.id,
                "model_name": m.model_name,
                "version": m.version,
                "artifact_path": m.artifact_path,
                "artifact_sha256": m.artifact_sha256,
                "supported_domains": m.supported_domains_json or [],
                "max_sampling_interval_seconds": m.max_sampling_interval_seconds,
                "metrics": m.metrics_json,
                "is_active": m.is_active,
            }
            for m in rows
        ]
    }


@nilm_router.get("/nilm/uci-benchmark-stream")
def get_uci_benchmark_stream(
    offset_rows: int = Query(default=1_800_000, ge=0),
    minutes: int = Query(default=180, ge=60, le=720),
    ctx: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    """Return authentic chronological 1-min UCI Household (ID 235) slice explicitly labelled as external dataset."""
    if not UCI_HOUSEHOLD_1MIN_CSV_GZ.exists():
        raise HTTPException(
            status_code=404,
            detail="Local UCI 1-minute dataset cache is not present on disk.",
        )
    df = pd.read_csv(
        UCI_HOUSEHOLD_1MIN_CSV_GZ,
        usecols=["timestamp_utc", "Global_active_power"],
        skiprows=range(1, offset_rows + 1) if offset_rows > 0 else None,
        nrows=minutes,
    )
    df = df.dropna(subset=["Global_active_power"])
    return {
        "dataset_id": "uci_household_power_nilm",
        "is_real_external_dataset": True,
        "is_live_campus_meter": False,
        "unit": "W",
        "sampling_interval_seconds": 60,
        "readings": [
            {
                "timestamp_utc": str(row["timestamp_utc"]),
                "value": round(float(row["Global_active_power"]) * 1000.0, 2),
            }
            for _, row in df.iterrows()
        ],
    }


@nilm_router.get("/nilm/refit/status")
def get_refit_import_status(ctx: AuthContext = Depends(require_auth)) -> dict[str, Any]:
    """Report availability & manual import instructions for REFIT multi-house individual appliance dataset."""
    return list_local_refit_status()


@nilm_router.post("/nilm/refit/import-local")
def import_local_refit_house(
    house_id: str = Query(..., description="REFIT House ID (House1, House2, House3, House5)"),
    filename: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_auth),
) -> dict[str, Any]:
    require_scope(ctx, "ingest")
    """Validate and inspect a user-supplied authentic REFIT CSV placed in data/external/refit/."""
    csv_name = filename or f"CLEAN_{house_id}.csv"
    target_path = (REFIT_LOCAL_DIR / csv_name).resolve()
    if REFIT_LOCAL_DIR.resolve() not in target_path.parents:
        raise HTTPException(status_code=400, detail="Invalid filename path traversal.")
    try:
        return validate_and_import_refit_csv(target_path, house_id=house_id, resample_seconds=60)
    except RefitArchiveError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
