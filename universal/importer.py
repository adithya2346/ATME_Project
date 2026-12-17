"""Guided real-data historical import from verified canonical research archives into PostgreSQL."""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import AuditEvent, Building, EnergyReading
from realtime.security import sanitize_identifier
from realtime.time_utils import format_utc
from universal.datasets import DATASET_SPECS, REPO_ROOT
from universal.preprocessing import PROCESSED_DIR

FACILITY_REGISTRY_PATH = REPO_ROOT / "data" / "registry" / "facility_registry.json"
DEFAULT_CANONICAL_PATH = PROCESSED_DIR / "canonical_hourly.csv.gz"

SUPPORTED_IMPORT_DATASETS: frozenset[str] = frozenset(
    {"bdg2_multisite", "uci_household_power", "uci_steel_industry"}
)

EXTERNAL_ARCHIVE_STATUS: list[dict[str, str]] = [
    {
        "dataset_id": "uk_dale",
        "dataset_name": "UK-DALE",
        "status": "BLOCKED",
        "reason": "HTTP 401 Unauthorized / CEDA login portal required; no local archive supplied.",
    },
    {
        "dataset_id": "redd",
        "dataset_name": "REDD",
        "status": "BLOCKED",
        "reason": "MIT server timeout / Zenodo HTTP 403 Forbidden; no local archive supplied.",
    },
    {
        "dataset_id": "refit",
        "dataset_name": "REFIT Cleaned",
        "status": "BLOCKED",
        "reason": "PurePortal HTTP 403 / Zenodo archive stalled; manual local CSV import supported if user supplies files.",
    },
    {
        "dataset_id": "low_carbon_london",
        "dataset_name": "Low Carbon London Smart Meter",
        "status": "BLOCKED",
        "reason": "HTTPS probe failed SSL certificate verification on host; skipped without bypassing TLS verification.",
    },
    {
        "dataset_id": "iawe",
        "dataset_name": "iAWE Indian Residential",
        "status": "BLOCKED",
        "reason": "HTTPS probe failed SSL certificate verification on host; skipped without bypassing TLS verification.",
    },
]


def load_facility_registry(registry_path: Path = FACILITY_REGISTRY_PATH) -> list[dict[str, Any]]:
    """Load verified physical facility metadata from facility_registry.json."""
    if not registry_path.exists():
        raise FileNotFoundError(f"Facility registry missing at '{registry_path}'.")
    payload = json.loads(registry_path.read_text(encoding="utf-8"))
    return list(payload.get("facilities", []))


def list_historical_catalog(registry_path: Path = FACILITY_REGISTRY_PATH) -> dict[str, Any]:
    """Return selectable authentic historical datasets, verified facilities, and blocked source status."""
    facilities = load_facility_registry(registry_path)
    grouped: dict[str, list[dict[str, Any]]] = {ds_id: [] for ds_id in sorted(SUPPORTED_IMPORT_DATASETS)}
    for fac in facilities:
        ds_id = str(fac.get("dataset_source") or "")
        if ds_id in grouped:
            grouped[ds_id].append(
                {
                    "building_id": fac["canonical_building_id"],
                    "site_id": fac.get("physical_site_id"),
                    "category": fac.get("normalized_category", "Unknown"),
                    "original_category": fac.get("original_building_category"),
                    "observations": int(fac.get("number_of_observations", 0)),
                    "date_range": fac.get("date_range"),
                    "license": fac.get("source_license"),
                }
            )

    datasets = []
    for ds_id in ("bdg2_multisite", "uci_household_power", "uci_steel_industry"):
        spec = DATASET_SPECS[ds_id]
        fac_list = grouped.get(ds_id, [])
        datasets.append(
            {
                "dataset_id": spec.dataset_id,
                "dataset_name": spec.dataset_name,
                "source_url": spec.source_url,
                "license": spec.license,
                "citation": spec.citation,
                "domain": spec.domain,
                "sampling_frequency": spec.sampling_frequency,
                "energy_unit": spec.energy_unit,
                "provenance_class": "historical_data",
                "facility_count": len(fac_list),
                "facilities": fac_list,
                "known_limitations": spec.known_limitations,
            }
        )

    return {
        "datasets": datasets,
        "external_blocked": EXTERNAL_ARCHIVE_STATUS,
        "canonical_archive_available": DEFAULT_CANONICAL_PATH.exists(),
    }


def load_canonical_facility_slice(
    *,
    dataset_id: str,
    source_building_id: str,
    start_utc: datetime | None = None,
    end_utc: datetime | None = None,
    limit_hours: int | None = None,
    canonical_path: Path | None = None,
    registry_path: Path = FACILITY_REGISTRY_PATH,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Stream canonical_hourly archive cleanly for one verified facility without full-file RAM spike."""
    resolved_canonical = canonical_path or DEFAULT_CANONICAL_PATH
    if dataset_id not in SUPPORTED_IMPORT_DATASETS:
        raise ValueError(f"Unsupported dataset_id '{dataset_id}'. Expected one of {sorted(SUPPORTED_IMPORT_DATASETS)}.")
    if not resolved_canonical.exists():
        raise FileNotFoundError(f"Canonical hourly archive missing at '{resolved_canonical}'.")

    facilities = load_facility_registry(registry_path)
    fac_match = next(
        (
            f
            for f in facilities
            if f.get("dataset_source") == dataset_id and f.get("canonical_building_id") == source_building_id
        ),
        None,
    )
    if fac_match is None:
        raise KeyError(f"Facility '{source_building_id}' was not found in dataset '{dataset_id}'.")

    usecols = [
        "building_id",
        "dataset_id",
        "building_category",
        "building_subcategory",
        "timestamp_utc",
        "timezone",
        "interval_duration_seconds",
        "energy_kwh",
        "average_power_kw",
        "temperature_c",
        "floor_area_m2",
        "quality_flag",
    ]
    matched_chunks: list[pd.DataFrame] = []
    for chunk in pd.read_csv(resolved_canonical, usecols=usecols, chunksize=100_000):
        sub = chunk[(chunk["dataset_id"] == dataset_id) & (chunk["building_id"] == source_building_id)]
        if not sub.empty:
            matched_chunks.append(sub)

    if not matched_chunks:
        raise ValueError(f"No canonical observations present for '{source_building_id}' in '{dataset_id}'.")

    df = pd.concat(matched_chunks, ignore_index=True)
    df["timestamp_dt"] = pd.to_datetime(df["timestamp_utc"], utc=True, errors="coerce")
    df["energy_kwh"] = pd.to_numeric(df["energy_kwh"], errors="coerce")
    df["average_power_kw"] = pd.to_numeric(df["average_power_kw"], errors="coerce")
    df["temperature_c"] = pd.to_numeric(df["temperature_c"], errors="coerce")

    df = df.dropna(subset=["timestamp_dt", "energy_kwh"]).copy()
    df = df[np.isfinite(df["energy_kwh"]) & (df["energy_kwh"] >= 0.0)].sort_values("timestamp_dt")

    if start_utc is not None:
        df = df[df["timestamp_dt"] >= start_utc.astimezone(timezone.utc)]
    if end_utc is not None:
        df = df[df["timestamp_dt"] <= end_utc.astimezone(timezone.utc)]
    if limit_hours is not None:
        if limit_hours < 1 or limit_hours > 25_000:
            raise ValueError("limit_hours must be between 1 and 25,000.")
        df = df.tail(limit_hours)

    df = df.reset_index(drop=True)
    if df.empty:
        raise ValueError("Selected date filter produced zero valid observations.")

    return df, fac_match


def run_historical_import(
    session: Session,
    *,
    org_id: str,
    actor_id: str,
    dataset_id: str,
    source_building_id: str,
    target_building_id: str | None = None,
    display_name: str | None = None,
    start_utc: datetime | None = None,
    end_utc: datetime | None = None,
    limit_hours: int | None = None,
    dry_run: bool = True,
    canonical_path: Path | None = None,
    registry_path: Path = FACILITY_REGISTRY_PATH,
) -> dict[str, Any]:
    """Preview (dry_run=True) or idempotently import verified historical observations into PostgreSQL."""
    clean_target = sanitize_identifier(target_building_id or source_building_id, "target_building_id")
    existing_bld = session.get(Building, clean_target)
    if existing_bld is not None and existing_bld.organization_id != org_id:
        raise PermissionError("Forbidden: target building belongs to a different organization.")

    df, fac_meta = load_canonical_facility_slice(
        dataset_id=dataset_id,
        source_building_id=source_building_id,
        start_utc=start_utc,
        end_utc=end_utc,
        limit_hours=limit_hours,
        canonical_path=canonical_path,
        registry_path=registry_path,
    )

    existing_rows = session.execute(
        select(
            EnergyReading.timestamp_utc,
            EnergyReading.energy_kwh,
            EnergyReading.temperature_c,
            EnergyReading.revision,
            EnergyReading.reading_id,
        ).where(
            EnergyReading.building_id == clean_target,
            EnergyReading.mode == "historical",
            EnergyReading.is_latest.is_(True),
        )
    ).all()
    existing_map: dict[datetime, tuple[float, float | None, int, int]] = {
        r[0].astimezone(timezone.utc): (float(r[1]), None if r[2] is None else float(r[2]), int(r[3]), int(r[4]))
        for r in existing_rows
    }

    duplicate_count = 0
    new_count = 0
    revision_count = 0
    rows_to_insert: list[EnergyReading] = []
    superseded_ids: list[int] = []
    now_utc = datetime.now(timezone.utc)
    source_tag = f"hist:{dataset_id}:{source_building_id}"[:64]

    tz_val = str(df["timezone"].dropna().iloc[0]) if df["timezone"].notna().any() else "UTC"
    area_val = float(df["floor_area_m2"].dropna().iloc[0]) if df["floor_area_m2"].notna().any() else None
    category = str(fac_meta.get("normalized_category") or "Unknown")

    for rec in df.itertuples(index=False):
        ts_dt = rec.timestamp_dt.to_pydatetime().astimezone(timezone.utc)
        kwh = float(rec.energy_kwh)
        avg_kw = kwh if pd.isna(rec.average_power_kw) else float(rec.average_power_kw)
        temp = None if (pd.isna(rec.temperature_c) or not math.isfinite(float(rec.temperature_c))) else float(rec.temperature_c)
        q_flag = str(rec.quality_flag) if pd.notna(rec.quality_flag) else "ok"
        dur_sec = int(rec.interval_duration_seconds) if pd.notna(rec.interval_duration_seconds) else 3600

        prev = existing_map.get(ts_dt)
        if prev is not None:
            prev_kwh, prev_temp, prev_rev, prev_id = prev
            same_kwh = abs(prev_kwh - kwh) <= 1e-9
            same_temp = (prev_temp is None and temp is None) or (
                prev_temp is not None and temp is not None and abs(prev_temp - temp) <= 1e-9
            )
            if same_kwh and same_temp:
                duplicate_count += 1
                continue
            revision_count += 1
            superseded_ids.append(prev_id)
            rev = prev_rev + 1
        else:
            new_count += 1
            rev = 1

        rows_to_insert.append(
            EnergyReading(
                building_id=clean_target,
                meter_id=None,
                mode="historical",
                timestamp_utc=ts_dt,
                interval_duration_seconds=dur_sec,
                energy_kwh=kwh,
                average_power_kw=avg_kw,
                temperature_c=temp,
                received_at_utc=now_utc,
                available_at_utc=now_utc,
                source=source_tag,
                provenance_class="historical_data",
                quality_flag=q_flag,
                revision=rev,
                is_latest=True,
            )
        )

    spec = DATASET_SPECS[dataset_id]
    sample_rows = [
        {
            "timestamp_utc": format_utc(r.timestamp_dt.to_pydatetime()),
            "energy_kwh": round(float(r.energy_kwh), 4),
            "temperature_c": None if pd.isna(r.temperature_c) else round(float(r.temperature_c), 2),
        }
        for r in df.head(5).itertuples(index=False)
    ]

    summary = {
        "dry_run": dry_run,
        "dataset_id": dataset_id,
        "dataset_name": spec.dataset_name,
        "license": spec.license,
        "source_building_id": source_building_id,
        "target_building_id": clean_target,
        "building_category": category,
        "timezone": tz_val,
        "floor_area_m2": area_val,
        "mode": "historical",
        "provenance_class": "historical_data",
        "total_candidate_rows": int(len(df)),
        "new_rows": new_count,
        "revision_rows": revision_count,
        "duplicate_rows": duplicate_count,
        "date_range": {
            "start_utc": format_utc(df["timestamp_dt"].iloc[0].to_pydatetime()),
            "end_utc": format_utc(df["timestamp_dt"].iloc[-1].to_pydatetime()),
        },
        "stats_kwh": {
            "total": round(float(df["energy_kwh"].sum()), 4),
            "mean": round(float(df["energy_kwh"].mean()), 4),
            "min": round(float(df["energy_kwh"].min()), 4),
            "max": round(float(df["energy_kwh"].max()), 4),
        },
        "sample_rows": sample_rows,
    }

    if dry_run:
        return summary

    if existing_bld is None:
        existing_bld = Building(
            building_id=clean_target,
            organization_id=org_id,
            display_name=(display_name or f"{source_building_id} ({category})")[:128].strip(),
            building_category=category,
            building_subcategory=(fac_meta.get("original_building_category") or None),
            timezone=tz_val,
            floor_area_m2=area_val,
            model_building_code=source_building_id[:64],
            model_applicable=True,
            forecasting_level=3 if len(df) >= 720 else (2 if len(df) >= 192 else (1 if len(df) >= 24 else 0)),
        )
        session.add(existing_bld)
        session.flush()
    else:
        total_hours_after = len(existing_map) + new_count
        if total_hours_after >= 720:
            existing_bld.forecasting_level = max(existing_bld.forecasting_level, 3)
        elif total_hours_after >= 192:
            existing_bld.forecasting_level = max(existing_bld.forecasting_level, 2)
        elif total_hours_after >= 24:
            existing_bld.forecasting_level = max(existing_bld.forecasting_level, 1)

    if superseded_ids:
        for old_row in session.scalars(select(EnergyReading).where(EnergyReading.reading_id.in_(superseded_ids))).all():
            old_row.is_latest = False
        session.flush()

    if rows_to_insert:
        session.add_all(rows_to_insert)

    session.add(
        AuditEvent(
            organization_id=org_id,
            actor_id=actor_id,
            action="historical_dataset_import",
            resource=clean_target[:64],
            outcome=f"ins={new_count},upd={revision_count},dup={duplicate_count}"[:32],
        )
    )
    session.flush()
    return summary
