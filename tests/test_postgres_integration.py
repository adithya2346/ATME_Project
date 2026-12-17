"""Live PostgreSQL integration, SQLite migration, promotion/rollback & constraint tests (Phase A9)."""

from __future__ import annotations

import os
import subprocess
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from db.migrate_sqlite import migrate_sqlite_to_postgres
from db.models import Building, EnergyReading, ModelRegistryEntry
from db.repository import bootstrap_registry_to_postgres, ingest_readings_pg, promote_model_version
from db.session import build_engine, check_postgres_ready, db_session, init_schema_direct
from realtime.storage import ReadingWriteItem, RealtimeStorage


def _require_live_postgres():
    url = (os.getenv("ENERGIX_TEST_DATABASE_URL") or os.getenv("ENERGIX_DATABASE_URL") or "").strip()
    if not url:
        pytest.skip("ENERGIX_TEST_DATABASE_URL / ENERGIX_DATABASE_URL not configured")
    eng = build_engine(url)
    ok, err = check_postgres_ready(eng)
    if not ok:
        pytest.skip(f"Live PostgreSQL not running on 5432: {err}")
    return url, eng


def test_postgres_bootstrap_ingestion_promotion_rollback_and_sqlite_migration(tmp_path: Path) -> None:
    db_url, eng = _require_live_postgres()
    init_schema_direct(eng)
    factory = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)

    test_bld_id = f"PG_RES_{uuid.uuid4().hex[:8]}"
    with db_session(factory) as s:
        bootstrap_registry_to_postgres(s)
        s.add(
            Building(
                building_id=test_bld_id,
                organization_id="org_default",
                display_name="PG Test Residence",
                building_category="Residential",
                timezone="UTC",
                model_applicable=True,
                forecasting_level=2,
            )
        )
        s.flush()
        res = ingest_readings_pg(
            s,
            building_id=test_bld_id,
            mode="live",
            rows=[
                {"timestamp_utc": "2026-12-17T08:00:00Z", "energy_kwh": 12.5},
                {"timestamp_utc": "2026-12-17T09:00:00Z", "energy_kwh": 14.0},
            ],
            source="pytest_pg",
            provenance_class="test_data",
        )
        assert res == {"inserted": 2, "updated": 0, "duplicates": 0}

        # Idempotent revision & update check
        res2 = ingest_readings_pg(
            s,
            building_id=test_bld_id,
            mode="live",
            rows=[
                {"timestamp_utc": "2026-12-17T08:00:00Z", "energy_kwh": 12.5},
                {"timestamp_utc": "2026-12-17T09:00:00Z", "energy_kwh": 15.0},
            ],
            source="pytest_pg",
            provenance_class="test_data",
        )
        assert res2 == {"inserted": 0, "updated": 1, "duplicates": 1}

    # Verify model promotion & rollback in registry
    cand_id = f"cand_{uuid.uuid4().hex[:8]}"
    base_id = f"base_{uuid.uuid4().hex[:8]}"
    with db_session(factory) as s:
        s.add(
            ModelRegistryEntry(
                model_id=base_id,
                model_type="test_promo_family",
                version="1.0",
                domain_scope="test",
                artifact_path="universal/artifacts/universal_lgbm.txt",
                artifact_sha256="a" * 64,
                metrics_json={"mae": 10.0},
                lifecycle_status="ACTIVE",
            )
        )
        s.add(
            ModelRegistryEntry(
                model_id=cand_id,
                model_type="test_promo_family",
                version="2.0",
                domain_scope="test",
                artifact_path="universal/artifacts/universal_lgbm.txt",
                artifact_sha256="b" * 64,
                metrics_json={"mae": 8.0},
                lifecycle_status="VALIDATED",
            )
        )
        s.flush()
        promo = promote_model_version(s, cand_id)
        assert base_id in promo["archived_previous"]
        rollback = promote_model_version(s, base_id)
        assert cand_id in rollback["archived_previous"]

    # SQLite -> PostgreSQL dry-run + execute + idempotency
    sq_path = tmp_path / "source.sqlite3"
    sq = RealtimeStorage(sq_path)
    sq.initialize()
    mig_bld = f"SQLITE_MIG_{uuid.uuid4().hex[:6]}"
    sq.upsert_building(
        building_id=mig_bld,
        display_name="Migrated Facility",
        timezone="UTC",
        model_building_code="Hog_education_Casandra",
        model_applicable=True,
    )
    ts = datetime(2026, 12, 16, 10, 0, 0, tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sq.ingest_readings(
        [
            ReadingWriteItem(
                building_id=mig_bld,
                mode="live",
                timestamp_utc=ts,
                kwh=42.0,
                temp_c=20.0,
                received_at_utc=ts,
                available_at_utc=ts,
                source="sqlite_hist",
                quality_flag="ok",
            )
        ]
    )
    dry = migrate_sqlite_to_postgres(sqlite_path=sq_path, database_url=db_url, dry_run=True)
    assert dry["source_counts"]["readings"] == 1
    exe = migrate_sqlite_to_postgres(sqlite_path=sq_path, database_url=db_url, dry_run=False)
    assert exe["migrated_counts"]["readings"] == 1
    exe_again = migrate_sqlite_to_postgres(sqlite_path=sq_path, database_url=db_url, dry_run=False)
    assert exe_again["migrated_counts"]["readings"] == 0  # Idempotent!

    # Cleanup test rows cleanly
    with db_session(factory) as s:
        s.query(EnergyReading).filter(EnergyReading.building_id.in_([test_bld_id, mig_bld])).delete(synchronize_session=False)
        s.query(Building).filter(Building.building_id.in_([test_bld_id, mig_bld])).delete(synchronize_session=False)
        s.query(ModelRegistryEntry).filter(ModelRegistryEntry.model_id.in_([cand_id, base_id])).delete(synchronize_session=False)
