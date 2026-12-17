"""PostgreSQL drop-in store matching RealtimeStorage API so /realtime/* runs natively on PostgreSQL 16."""

from __future__ import annotations

from datetime import datetime, timezone
import subprocess
from pathlib import Path
from typing import Any

from sqlalchemy import delete, desc, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import sessionmaker

from db.models import (
    Building,
    EnergyReading,
    ForecastPoint,
    ForecastRun,
    Organization,
    ReplayStateRecord,
    SchedulerRunRecord,
)
from db.session import build_engine, check_postgres_ready, db_session, get_database_url, init_schema_direct
from realtime.storage import DEFAULT_BUILDINGS, ReadingWriteItem
from realtime.time_utils import format_utc, parse_utc_iso, utc_now


class PostgresRealtimeStore:
    """Drop-in PostgreSQL replacement for SQLite RealtimeStorage (live, replay, scheduler, forecasts)."""

    def __init__(self, database_url: str | None = None, organization_id: str = "org_default") -> None:
        self.database_url = database_url or get_database_url()
        self.organization_id = organization_id
        self.engine = build_engine(self.database_url)
        self.factory = sessionmaker(bind=self.engine, autoflush=False, expire_on_commit=False)

    def initialize(self) -> None:
        ok, err = check_postgres_ready(self.engine)
        if not ok:
            raise RuntimeError(err or "PostgreSQL database unavailable.")
        init_schema_direct(self.engine)
        with db_session(self.factory) as s:
            if s.get(Organization, self.organization_id) is None:
                s.add(Organization(id=self.organization_id, name="Default Campus Organization", slug="default"))
                s.flush()
            for item in DEFAULT_BUILDINGS:
                if s.get(Building, item["building_id"]) is None:
                    s.add(
                        Building(
                            building_id=item["building_id"],
                            organization_id=self.organization_id,
                            display_name=item["display_name"],
                            building_category="Education",
                            building_subcategory="College/University",
                            timezone=item["timezone"],
                            model_building_code=item["model_building_code"],
                            model_applicable=bool(item["model_applicable"]),
                            forecasting_level=2 if item["model_applicable"] else 0,
                            enabled=bool(item["enabled"]),
                        )
                    )

    def health_check(self) -> bool:
        ok, _ = check_postgres_ready(self.engine)
        return ok

    def list_buildings(self, *, enabled_only: bool = True) -> list[dict[str, Any]]:
        with db_session(self.factory) as s:
            stmt = select(Building).order_by(Building.building_id.asc())
            if enabled_only:
                stmt = stmt.where(Building.enabled.is_(True))
            rows = list(s.scalars(stmt).all())
        return [self._bld_to_dict(r) for r in rows]

    def get_building(self, building_id: str) -> dict[str, Any] | None:
        with db_session(self.factory) as s:
            rec = s.get(Building, building_id)
        return self._bld_to_dict(rec) if rec else None

    def upsert_building(
        self,
        *,
        building_id: str,
        display_name: str,
        timezone: str,
        model_building_code: str | None = None,
        model_applicable: bool = False,
        proxy_source: str | None = None,
        enabled: bool = True,
    ) -> dict[str, Any]:
        with db_session(self.factory) as s:
            rec = s.get(Building, building_id)
            if rec is None:
                rec = Building(
                    building_id=building_id,
                    organization_id=self.organization_id,
                    display_name=display_name,
                    building_category="Education" if "education" in building_id.lower() else "Unknown",
                    timezone=timezone,
                    model_building_code=model_building_code,
                    model_applicable=model_applicable,
                    forecasting_level=2 if model_applicable else 0,
                    enabled=enabled,
                )
                s.add(rec)
            else:
                rec.display_name = display_name
                rec.timezone = timezone
                rec.model_building_code = model_building_code
                rec.model_applicable = model_applicable
                rec.enabled = enabled
            s.flush()
            return self._bld_to_dict(rec)

    @staticmethod
    def _bld_to_dict(rec: Building) -> dict[str, Any]:
        return {
            "building_id": rec.building_id,
            "organization_id": rec.organization_id,
            "display_name": rec.display_name,
            "building_category": rec.building_category,
            "floor_area_m2": rec.floor_area_m2,
            "timezone": rec.timezone,
            "model_building_code": rec.model_building_code,
            "model_applicable": 1 if rec.model_applicable else 0,
            "proxy_source": None,
            "enabled": 1 if rec.enabled else 0,
            "created_at_utc": format_utc(rec.created_at_utc),
        }

    def ingest_readings(self, items: list[ReadingWriteItem]) -> dict[str, int]:
        inserted = 0
        updated = 0
        duplicates = 0
        if not items:
            return {"inserted": 0, "updated": 0, "duplicates": 0}

        with db_session(self.factory) as s:
            for item in items:
                ts_dt = parse_utc_iso(item.timestamp_utc)
                rec_dt = parse_utc_iso(item.received_at_utc)
                avail_dt = parse_utc_iso(item.available_at_utc)
                existing = s.scalar(
                    select(EnergyReading).where(
                        EnergyReading.building_id == item.building_id,
                        EnergyReading.mode == item.mode,
                        EnergyReading.timestamp_utc == ts_dt,
                        EnergyReading.is_latest.is_(True),
                    )
                )
                if existing is None:
                    s.add(
                        EnergyReading(
                            building_id=item.building_id,
                            mode=item.mode,
                            timestamp_utc=ts_dt,
                            interval_duration_seconds=3600,
                            energy_kwh=float(item.kwh),
                            average_power_kw=float(item.kwh),
                            temperature_c=None if item.temp_c is None else float(item.temp_c),
                            received_at_utc=rec_dt,
                            available_at_utc=avail_dt,
                            source=item.source,
                            provenance_class="replay_data" if item.mode == "replay" else "live_data",
                            quality_flag=item.quality_flag,
                            revision=1,
                            is_latest=True,
                        )
                    )
                    s.flush()
                    inserted += 1
                    continue

                same_kwh = abs(float(existing.energy_kwh) - float(item.kwh)) <= 1e-9
                old_t = existing.temperature_c
                new_t = item.temp_c
                same_t = (old_t is None and new_t is None) or (
                    old_t is not None and new_t is not None and abs(float(old_t) - float(new_t)) <= 1e-9
                )
                same_meta = existing.source == item.source and existing.quality_flag == item.quality_flag
                if same_kwh and same_t and same_meta:
                    duplicates += 1
                    continue

                next_rev = int(existing.revision) + 1
                existing.is_latest = False
                s.flush()
                s.add(
                    EnergyReading(
                        building_id=item.building_id,
                        mode=item.mode,
                        timestamp_utc=ts_dt,
                        interval_duration_seconds=3600,
                        energy_kwh=float(item.kwh),
                        average_power_kw=float(item.kwh),
                        temperature_c=None if item.temp_c is None else float(item.temp_c),
                        received_at_utc=rec_dt,
                        available_at_utc=avail_dt,
                        source=item.source,
                        provenance_class="replay_data" if item.mode == "replay" else "live_data",
                        quality_flag=item.quality_flag,
                        revision=next_rev,
                        is_latest=True,
                    )
                )
                s.flush()
                updated += 1
        return {"inserted": inserted, "updated": updated, "duplicates": duplicates}

    @staticmethod
    def _reading_to_dict(r: EnergyReading) -> dict[str, Any]:
        return {
            "reading_id": r.reading_id,
            "building_id": r.building_id,
            "mode": r.mode,
            "timestamp_utc": format_utc(r.timestamp_utc),
            "kwh": float(r.energy_kwh),
            "temp_c": r.temperature_c,
            "received_at_utc": format_utc(r.received_at_utc),
            "available_at_utc": format_utc(r.available_at_utc),
            "source": r.source,
            "quality_flag": r.quality_flag,
            "revision": r.revision,
            "is_latest": 1 if r.is_latest else 0,
        }

    def get_readings_as_of(
        self,
        *,
        building_id: str,
        mode: str,
        as_of_utc: str | None = None,
        since_utc: str | None = None,
        until_utc: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        with db_session(self.factory) as s:
            if as_of_utc is not None:
                as_of_dt = parse_utc_iso(as_of_utc)
                sub = select(
                    EnergyReading.timestamp_utc,
                    func.max(EnergyReading.revision).label("max_rev"),
                ).where(
                    EnergyReading.building_id == building_id,
                    EnergyReading.mode == mode,
                    EnergyReading.available_at_utc <= as_of_dt,
                )
                if since_utc is not None:
                    sub = sub.where(EnergyReading.timestamp_utc >= parse_utc_iso(since_utc))
                if until_utc is not None:
                    sub = sub.where(EnergyReading.timestamp_utc <= parse_utc_iso(until_utc))
                sub = sub.group_by(EnergyReading.timestamp_utc).subquery()

                stmt = (
                    select(EnergyReading)
                    .join(
                        sub,
                        (EnergyReading.building_id == building_id)
                        & (EnergyReading.mode == mode)
                        & (EnergyReading.timestamp_utc == sub.c.timestamp_utc)
                        & (EnergyReading.revision == sub.c.max_rev),
                    )
                )
                if limit is not None:
                    rows = list(s.scalars(stmt.order_by(EnergyReading.timestamp_utc.desc()).limit(int(limit))).all())
                    rows.reverse()
                else:
                    rows = list(s.scalars(stmt.order_by(EnergyReading.timestamp_utc.asc())).all())
                return [self._reading_to_dict(r) for r in rows]

            stmt = select(EnergyReading).where(
                EnergyReading.building_id == building_id,
                EnergyReading.mode == mode,
                EnergyReading.is_latest.is_(True),
            )
            if since_utc is not None:
                stmt = stmt.where(EnergyReading.timestamp_utc >= parse_utc_iso(since_utc))
            if until_utc is not None:
                stmt = stmt.where(EnergyReading.timestamp_utc <= parse_utc_iso(until_utc))
            if limit is not None:
                rows = list(s.scalars(stmt.order_by(EnergyReading.timestamp_utc.desc()).limit(int(limit))).all())
                rows.reverse()
            else:
                rows = list(s.scalars(stmt.order_by(EnergyReading.timestamp_utc.asc())).all())
            return [self._reading_to_dict(r) for r in rows]

    def get_latest_reading(self, *, building_id: str, mode: str, as_of_utc: str | None = None) -> dict[str, Any] | None:
        rows = self.get_readings_as_of(building_id=building_id, mode=mode, as_of_utc=as_of_utc, limit=1)
        return rows[-1] if rows else None

    def count_readings(self, *, building_id: str, mode: str, as_of_utc: str | None = None) -> int:
        with db_session(self.factory) as s:
            if as_of_utc is not None:
                cnt = s.scalar(
                    select(func.count(func.distinct(EnergyReading.timestamp_utc))).where(
                        EnergyReading.building_id == building_id,
                        EnergyReading.mode == mode,
                        EnergyReading.available_at_utc <= parse_utc_iso(as_of_utc),
                    )
                )
            else:
                cnt = s.scalar(
                    select(func.count(EnergyReading.reading_id)).where(
                        EnergyReading.building_id == building_id,
                        EnergyReading.mode == mode,
                        EnergyReading.is_latest.is_(True),
                    )
                )
        return int(cnt or 0)

    def delete_mode_data(self, mode: str) -> None:
        if mode not in {"replay", "live"}:
            raise ValueError(f"Unsupported mode reset '{mode}'.")
        with db_session(self.factory) as s:
            s.execute(delete(ForecastRun).where(ForecastRun.mode == mode))
            s.execute(delete(EnergyReading).where(EnergyReading.mode == mode))
            s.execute(delete(SchedulerRunRecord).where(SchedulerRunRecord.mode == mode))
            if mode == "replay":
                s.execute(delete(ReplayStateRecord))

    def next_forecast_version(self, *, building_id: str, mode: str, forecast_origin_utc: str) -> int:
        origin_dt = parse_utc_iso(forecast_origin_utc)
        with db_session(self.factory) as s:
            mv = s.scalar(
                select(func.max(ForecastRun.version)).where(
                    ForecastRun.building_id == building_id,
                    ForecastRun.mode == mode,
                    ForecastRun.forecast_origin_utc == origin_dt,
                )
            )
        return int(mv or 0) + 1

    def get_run_by_origin(self, *, building_id: str, mode: str, forecast_origin_utc: str) -> dict[str, Any] | None:
        origin_dt = parse_utc_iso(forecast_origin_utc)
        with db_session(self.factory) as s:
            row = s.scalar(
                select(ForecastRun)
                .where(
                    ForecastRun.building_id == building_id,
                    ForecastRun.mode == mode,
                    ForecastRun.forecast_origin_utc == origin_dt,
                )
                .order_by(ForecastRun.version.desc())
            )
        return self._run_to_dict(row) if row else None

    def save_forecast_run(
        self, run: dict[str, Any], points: list[dict[str, Any]], *, auto_version: bool = False
    ) -> int:
        origin_dt = parse_utc_iso(run["forecast_origin_utc"])
        gen_dt = parse_utc_iso(run["generated_at_utc"])
        as_of_dt = parse_utc_iso(run["data_as_of_utc"]) if run.get("data_as_of_utc") else None

        with db_session(self.factory) as s:
            if auto_version:
                mv = s.scalar(
                    select(func.max(ForecastRun.version)).where(
                        ForecastRun.building_id == run["building_id"],
                        ForecastRun.mode == run["mode"],
                        ForecastRun.forecast_origin_utc == origin_dt,
                    )
                )
                assigned_version = int(mv or 0) + 1
            else:
                assigned_version = int(run["version"])

            s.add(
                ForecastRun(
                    run_id=run["run_id"],
                    building_id=run["building_id"],
                    mode=run["mode"],
                    version=assigned_version,
                    forecast_origin_utc=origin_dt,
                    forecast_origin_local=run["forecast_origin_local"],
                    target_date_local=run["target_date_local"],
                    generated_at_utc=gen_dt,
                    data_as_of_utc=as_of_dt,
                    model_artifact=run["model_artifact"],
                    model_training_cutoff=run["model_training_cutoff"],
                    input_fingerprint=run["input_fingerprint"],
                    history_hours=int(run["history_hours"]),
                    degraded=bool(run.get("degraded", False)),
                    status=run["status"],
                    trigger=run["trigger"],
                    notes=run.get("notes"),
                )
            )
            s.flush()
            s.add_all(
                [
                    ForecastPoint(
                        run_id=run["run_id"],
                        target_timestamp_utc=parse_utc_iso(pt["target_timestamp_utc"]),
                        target_timestamp_local=pt["target_timestamp_local"],
                        predicted_kwh=float(pt["predicted_kwh"]),
                        method=pt["method"],
                        clipped=bool(pt.get("clipped", False)),
                        baseline_kwh=None if pt.get("baseline_kwh") is None else float(pt["baseline_kwh"]),
                    )
                    for pt in points
                ]
            )
            s.flush()
        return assigned_version

    @staticmethod
    def _run_to_dict(r: ForecastRun) -> dict[str, Any]:
        return {
            "run_id": r.run_id,
            "building_id": r.building_id,
            "mode": r.mode,
            "version": r.version,
            "forecast_origin_utc": format_utc(r.forecast_origin_utc),
            "forecast_origin_local": r.forecast_origin_local,
            "target_date_local": r.target_date_local,
            "generated_at_utc": format_utc(r.generated_at_utc),
            "data_as_of_utc": format_utc(r.data_as_of_utc) if r.data_as_of_utc else None,
            "model_artifact": r.model_artifact,
            "model_training_cutoff": r.model_training_cutoff,
            "input_fingerprint": r.input_fingerprint,
            "history_hours": r.history_hours,
            "degraded": 1 if r.degraded else 0,
            "status": r.status,
            "trigger": r.trigger,
            "notes": r.notes,
        }

    def _attach_actuals_for_points(
        self, s: Any, building_id: str, mode: str, pts: list[ForecastPoint]
    ) -> list[dict[str, Any]]:
        ts_list = [p.target_timestamp_utc for p in pts]
        actual_map: dict[datetime, float] = {}
        if ts_list:
            actual_rows = s.scalars(
                select(EnergyReading).where(
                    EnergyReading.building_id == building_id,
                    EnergyReading.mode == mode,
                    EnergyReading.is_latest.is_(True),
                    EnergyReading.timestamp_utc.in_(ts_list),
                )
            ).all()
            actual_map = {r.timestamp_utc: float(r.energy_kwh) for r in actual_rows}
        return [
            {
                "run_id": p.run_id,
                "target_timestamp_utc": format_utc(p.target_timestamp_utc),
                "target_timestamp_local": p.target_timestamp_local,
                "predicted_kwh": float(p.predicted_kwh),
                "method": p.method,
                "clipped": 1 if p.clipped else 0,
                "baseline_kwh": p.baseline_kwh,
                "actual_kwh": actual_map.get(p.target_timestamp_utc),
            }
            for p in pts
        ]

    def get_forecast_by_run_id(self, run_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
        with db_session(self.factory) as s:
            run_row = s.get(ForecastRun, run_id)
            if run_row is None:
                return None
            pts = list(
                s.scalars(
                    select(ForecastPoint)
                    .where(ForecastPoint.run_id == run_id)
                    .order_by(ForecastPoint.target_timestamp_utc.asc())
                ).all()
            )
            return self._run_to_dict(run_row), self._attach_actuals_for_points(s, run_row.building_id, run_row.mode, pts)

    def get_latest_forecast(self, *, building_id: str, mode: str) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
        with db_session(self.factory) as s:
            run_row = s.scalar(
                select(ForecastRun)
                .where(ForecastRun.building_id == building_id, ForecastRun.mode == mode)
                .order_by(ForecastRun.forecast_origin_utc.desc(), ForecastRun.version.desc(), ForecastRun.generated_at_utc.desc())
            )
            if run_row is None:
                return None
            pts = list(
                s.scalars(
                    select(ForecastPoint)
                    .where(ForecastPoint.run_id == run_row.run_id)
                    .order_by(ForecastPoint.target_timestamp_utc.asc())
                ).all()
            )
            return self._run_to_dict(run_row), self._attach_actuals_for_points(s, building_id, mode, pts)

    def list_forecast_history(self, *, building_id: str, mode: str, limit: int = 50) -> list[dict[str, Any]]:
        with db_session(self.factory) as s:
            rows = list(
                s.scalars(
                    select(ForecastRun)
                    .where(ForecastRun.building_id == building_id, ForecastRun.mode == mode)
                    .order_by(ForecastRun.forecast_origin_utc.desc(), ForecastRun.version.desc(), ForecastRun.generated_at_utc.desc())
                    .limit(int(limit))
                ).all()
            )
        return [self._run_to_dict(r) for r in rows]

    def list_evaluated_forecast_points(self, *, mode: str, building_id: str | None = None) -> list[dict[str, Any]]:
        with db_session(self.factory) as s:
            stmt = select(ForecastRun).where(ForecastRun.mode == mode, ForecastRun.status != "failed")
            if building_id is not None:
                stmt = stmt.where(ForecastRun.building_id == building_id)
            runs = list(stmt_rows := s.scalars(stmt.order_by(ForecastRun.version.desc(), ForecastRun.generated_at_utc.desc())).all())
            latest_runs: dict[tuple[str, datetime], ForecastRun] = {}
            for r in runs:
                key = (r.building_id, r.forecast_origin_utc)
                if key not in latest_runs:
                    latest_runs[key] = r
            if not latest_runs:
                return []

            run_ids = [r.run_id for r in latest_runs.values()]
            pts = list(
                s.scalars(
                    select(ForecastPoint)
                    .where(ForecastPoint.run_id.in_(run_ids))
                    .order_by(ForecastPoint.target_timestamp_utc.asc())
                ).all()
            )
            run_map = {r.run_id: r for r in latest_runs.values()}
            readings = list(
                s.scalars(
                    select(EnergyReading).where(
                        EnergyReading.mode == mode,
                        EnergyReading.is_latest.is_(True),
                    )
                ).all()
            )
            act_map = {(rd.building_id, rd.timestamp_utc): float(rd.energy_kwh) for rd in readings}

            out: list[dict[str, Any]] = []
            for p in pts:
                rr = run_map[p.run_id]
                act = act_map.get((rr.building_id, p.target_timestamp_utc))
                if act is None:
                    continue
                out.append(
                    {
                        "building_id": rr.building_id,
                        "forecast_origin_utc": format_utc(rr.forecast_origin_utc),
                        "model_artifact": rr.model_artifact,
                        "target_timestamp_utc": format_utc(p.target_timestamp_utc),
                        "predicted_kwh": float(p.predicted_kwh),
                        "baseline_kwh": p.baseline_kwh,
                        "method": p.method,
                        "actual_kwh": act,
                    }
                )
        out.sort(key=lambda d: (d["target_timestamp_utc"], d["building_id"]))
        return out

    def count_forecast_runs(self, *, mode: str) -> int:
        with db_session(self.factory) as s:
            cnt = s.scalar(select(func.count(ForecastRun.run_id)).where(ForecastRun.mode == mode))
        return int(cnt or 0)

    def claim_scheduler_run(
        self,
        *,
        building_id: str,
        mode: str,
        scheduled_origin_utc: str,
        now_utc: Any | None = None,
        stale_claim_seconds: int = 300,
    ) -> bool:
        ref_now = now_utc or utc_now()
        origin_dt = parse_utc_iso(scheduled_origin_utc)
        with db_session(self.factory) as s:
            existing = s.get(SchedulerRunRecord, (building_id, mode, origin_dt))
            if existing is not None:
                if existing.execution_status in {"completed", "skipped"}:
                    return False
                if existing.execution_status == "claimed":
                    age = (ref_now - existing.last_execution_utc).total_seconds()
                    if age < stale_claim_seconds:
                        return False
                    existing.failure_reason = "Reclaimed stale claimed run"
                else:
                    existing.failure_reason = None
                existing.execution_status = "claimed"
                existing.attempt_count = int(existing.attempt_count) + 1
                existing.last_execution_utc = ref_now
                s.flush()
                return True

            s.add(
                SchedulerRunRecord(
                    building_id=building_id,
                    mode=mode,
                    scheduled_origin_utc=origin_dt,
                    execution_status="claimed",
                    attempt_count=1,
                    last_execution_utc=ref_now,
                )
            )
            s.flush()
            return True

    def finish_scheduler_run(
        self,
        *,
        building_id: str,
        mode: str,
        scheduled_origin_utc: str,
        execution_status: str,
        run_id: str | None = None,
        failure_reason: str | None = None,
    ) -> None:
        origin_dt = parse_utc_iso(scheduled_origin_utc)
        with db_session(self.factory) as s:
            rec = s.get(SchedulerRunRecord, (building_id, mode, origin_dt))
            if rec is not None:
                rec.execution_status = execution_status
                rec.last_execution_utc = utc_now()
                rec.run_id = run_id
                rec.failure_reason = failure_reason
                s.flush()

    def list_scheduler_runs(self, *, mode: str, limit: int = 50) -> list[dict[str, Any]]:
        with db_session(self.factory) as s:
            rows = list(
                s.scalars(
                    select(SchedulerRunRecord)
                    .where(SchedulerRunRecord.mode == mode)
                    .order_by(SchedulerRunRecord.scheduled_origin_utc.desc())
                    .limit(int(limit))
                ).all()
            )
        return [
            {
                "building_id": r.building_id,
                "mode": r.mode,
                "scheduled_origin_utc": format_utc(r.scheduled_origin_utc),
                "execution_status": r.execution_status,
                "attempt_count": r.attempt_count,
                "last_execution_utc": format_utc(r.last_execution_utc),
                "run_id": r.run_id,
                "failure_reason": r.failure_reason,
            }
            for r in rows
        ]

    def get_replay_state(self, session_id: str = "default") -> dict[str, Any] | None:
        with db_session(self.factory) as s:
            r = s.get(ReplayStateRecord, session_id)
        if r is None:
            return None
        return {
            "session_id": r.session_id,
            "start_date": r.start_date,
            "end_date": r.end_date,
            "simulated_time_utc": format_utc(r.simulated_time_utc),
            "speed": r.speed,
            "playback_state": r.playback_state,
            "warmup_loaded": 1 if r.warmup_loaded else 0,
            "hours_replayed": r.hours_replayed,
            "total_hours": r.total_hours,
            "last_error": r.last_error,
            "updated_at_utc": format_utc(r.updated_at_utc),
        }

    def upsert_replay_state(self, state: dict[str, Any]) -> None:
        sid = state.get("session_id", "default")
        now_dt = utc_now()
        sim_dt = parse_utc_iso(state["simulated_time_utc"])
        with db_session(self.factory) as s:
            rec = s.get(ReplayStateRecord, sid)
            if rec is None:
                rec = ReplayStateRecord(
                    session_id=sid,
                    start_date=state["start_date"],
                    end_date=state["end_date"],
                    simulated_time_utc=sim_dt,
                    speed=float(state["speed"]),
                    playback_state=state["playback_state"],
                    warmup_loaded=bool(state.get("warmup_loaded")),
                    hours_replayed=int(state.get("hours_replayed", 0)),
                    total_hours=int(state.get("total_hours", 0)),
                    last_error=state.get("last_error"),
                    updated_at_utc=now_dt,
                )
                s.add(rec)
            else:
                rec.start_date = state["start_date"]
                rec.end_date = state["end_date"]
                rec.simulated_time_utc = sim_dt
                rec.speed = float(state["speed"])
                rec.playback_state = state["playback_state"]
                rec.warmup_loaded = bool(state.get("warmup_loaded"))
                rec.hours_replayed = int(state.get("hours_replayed", 0))
                rec.total_hours = int(state.get("total_hours", 0))
                rec.last_error = state.get("last_error")
                rec.updated_at_utc = now_dt
            s.flush()
