"""Idempotent SQLite -> PostgreSQL runtime data migrator with dry-run & count reconciliation."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from db.models import Building, EnergyReading, ForecastPoint, ForecastRun
from db.session import build_engine, check_postgres_ready, db_session, init_schema_direct


def _parse_dt(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def migrate_sqlite_to_postgres(
    *,
    sqlite_path: Path,
    database_url: str | None = None,
    dry_run: bool = True,
    organization_id: str = "org_default",
) -> dict[str, Any]:
    """Read SQLite runtime DB read-only and migrate buildings, readings, forecasts & points to PostgreSQL."""
    if not sqlite_path.exists():
        raise FileNotFoundError(f"SQLite runtime database '{sqlite_path}' does not exist.")

    src = sqlite3.connect(f"file:{sqlite_path.resolve()}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    try:
        bld_rows = [dict(r) for r in src.execute("SELECT * FROM buildings;").fetchall()]
        rd_rows = [dict(r) for r in src.execute("SELECT * FROM readings;").fetchall()]
        fr_rows = [dict(r) for r in src.execute("SELECT * FROM forecast_runs;").fetchall()]
        fp_rows = [dict(r) for r in src.execute("SELECT * FROM forecast_points;").fetchall()]
    finally:
        src.close()

    report: dict[str, Any] = {
        "dry_run": dry_run,
        "sqlite_path": str(sqlite_path),
        "source_counts": {
            "buildings": len(bld_rows),
            "readings": len(rd_rows),
            "forecast_runs": len(fr_rows),
            "forecast_points": len(fp_rows),
        },
        "migrated_counts": {"buildings": 0, "readings": 0, "forecast_runs": 0, "forecast_points": 0},
    }
    if dry_run:
        return report

    engine = build_engine(database_url)
    ok, err = check_postgres_ready(engine)
    if not ok:
        raise RuntimeError(err or "PostgreSQL connection failed.")
    init_schema_direct(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    with db_session(factory) as s:
        for b in bld_rows:
            if s.get(Building, b["building_id"]) is None:
                s.add(
                    Building(
                        building_id=b["building_id"],
                        organization_id=organization_id,
                        display_name=b["display_name"],
                        building_category="Education" if "education" in b["building_id"].lower() else "Unknown",
                        timezone=b["timezone"],
                        model_building_code=b.get("model_building_code"),
                        model_applicable=bool(b["model_applicable"]),
                        forecasting_level=2 if b["model_applicable"] else 0,
                        enabled=bool(b["enabled"]),
                    )
                )
                report["migrated_counts"]["buildings"] += 1

        existing_rd_keys = set(
            s.execute(
                select(
                    EnergyReading.building_id,
                    EnergyReading.mode,
                    EnergyReading.timestamp_utc,
                    EnergyReading.revision,
                )
            ).all()
        )
        for r in rd_rows:
            ts_dt = _parse_dt(r["timestamp_utc"])
            key = (r["building_id"], r["mode"], ts_dt, int(r["revision"]))
            if key in existing_rd_keys:
                continue
            s.add(
                EnergyReading(
                    building_id=r["building_id"],
                    mode=r["mode"],
                    timestamp_utc=ts_dt,
                    energy_kwh=float(r["kwh"]),
                    average_power_kw=float(r["kwh"]),
                    temperature_c=r["temp_c"],
                    received_at_utc=_parse_dt(r["received_at_utc"]),
                    available_at_utc=_parse_dt(r["available_at_utc"]),
                    source=r["source"],
                    provenance_class="replay_data" if r["mode"] == "replay" else "live_data",
                    quality_flag=r["quality_flag"],
                    revision=int(r["revision"]),
                    is_latest=bool(r["is_latest"]),
                )
            )
            report["migrated_counts"]["readings"] += 1

        for fr in fr_rows:
            if s.get(ForecastRun, fr["run_id"]) is None:
                s.add(
                    ForecastRun(
                        run_id=fr["run_id"],
                        building_id=fr["building_id"],
                        mode=fr["mode"],
                        version=int(fr["version"]),
                        forecast_origin_utc=_parse_dt(fr["forecast_origin_utc"]),
                        forecast_origin_local=fr["forecast_origin_local"],
                        target_date_local=fr["target_date_local"],
                        generated_at_utc=_parse_dt(fr["generated_at_utc"]),
                        data_as_of_utc=_parse_dt(fr["data_as_of_utc"]) if fr.get("data_as_of_utc") else None,
                        model_artifact=fr["model_artifact"],
                        model_training_cutoff=fr["model_training_cutoff"],
                        input_fingerprint=fr["input_fingerprint"],
                        history_hours=int(fr["history_hours"]),
                        degraded=bool(fr["degraded"]),
                        status=fr["status"],
                        trigger=fr["trigger"],
                        notes=fr.get("notes"),
                    )
                )
                report["migrated_counts"]["forecast_runs"] += 1

        existing_fp = set(s.execute(select(ForecastPoint.run_id, ForecastPoint.target_timestamp_utc)).all())
        for fp in fp_rows:
            ts_dt = _parse_dt(fp["target_timestamp_utc"])
            if (fp["run_id"], ts_dt) in existing_fp:
                continue
            s.add(
                ForecastPoint(
                    run_id=fp["run_id"],
                    target_timestamp_utc=ts_dt,
                    target_timestamp_local=fp["target_timestamp_local"],
                    predicted_kwh=float(fp["predicted_kwh"]),
                    method=fp["method"],
                    clipped=bool(fp["clipped"]),
                    baseline_kwh=fp["baseline_kwh"],
                )
            )
            report["migrated_counts"]["forecast_points"] += 1

    with db_session(factory) as s:
        report["target_counts"] = {
            "buildings": int(s.scalar(select(func.count()).select_from(Building)) or 0),
            "readings": int(s.scalar(select(func.count()).select_from(EnergyReading)) or 0),
            "forecast_runs": int(s.scalar(select(func.count()).select_from(ForecastRun)) or 0),
            "forecast_points": int(s.scalar(select(func.count()).select_from(ForecastPoint)) or 0),
        }
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Migrate SQLite runtime database into PostgreSQL cleanly.")
    p.add_argument("--sqlite-path", type=Path, default=Path("runtime/energix.sqlite3"))
    p.add_argument("--database-url", default=None)
    p.add_argument("--execute", action="store_true", help="Apply migration (default is dry-run inspection).")
    args = p.parse_args()
    res = migrate_sqlite_to_postgres(
        sqlite_path=args.sqlite_path,
        database_url=args.database_url,
        dry_run=not args.execute,
    )
    print(res)
    sys.exit(0)
