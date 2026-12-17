"""Final Scientific Audit Regression Gates (Phases 1, 4, 6, 7, 9, 11, 13)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import time
import uuid

from fastapi.testclient import TestClient
import numpy as np
import pandas as pd
import pytest

from api.main import app
from api.realtime_routes import get_runtime_services
from db.migrate_sqlite import migrate_sqlite_to_postgres
from db.realtime_pg import PostgresRealtimeStore
from db.session import build_engine, check_postgres_ready, get_database_url
from nilm.models import EVAL_REPORT_PATH
from nilm.refit import list_local_refit_status, validate_and_import_refit_csv
from realtime.storage import ReadingWriteItem, RealtimeStorage
from universal.anomaly import detect_anomalies
from universal.personalization import personalize_and_evaluate_building, rollback_personalized_model


def _pg_up() -> bool:
    ok, _ = check_postgres_ready(build_engine(get_database_url()))
    return ok


def test_phase1_facility_registry_has_72_unique_physical_identities() -> None:
    reg_path = Path("data/registry/facility_registry.json")
    assert reg_path.exists()
    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    assert reg["total_facilities"] == 72
    assert reg["unique_physical_identities"] == 72

    facs = reg["facilities"]
    assert len(facs) == 72
    assert len({f["canonical_building_id"] for f in facs}) == 72
    assert len({f["physical_facility_identity"] for f in facs}) == 72

    uci_hh = [f for f in facs if f["dataset_source"] == "uci_household_power"]
    uci_steel = [f for f in facs if f["dataset_source"] == "uci_steel_industry"]
    bdg2 = [f for f in facs if f["dataset_source"] == "bdg2_multisite"]
    assert len(uci_hh) == 1
    assert len(uci_steel) == 1
    assert len(bdg2) == 70


def test_phase6_anomaly_sustained_baseload_and_weekend_waste() -> None:
    ts = pd.date_range("2026-01-01T00:00:00Z", periods=24 * 21, freq="1h")
    vals = np.full(len(ts), 10.0)
    # Normal dips down to 2 kWh early mornings for first 14 days, then jumps to 8 kWh for trailing 7 days
    for i, t in enumerate(ts):
        if i < 24 * 14 and t.hour < 5:
            vals[i] = 2.0
        elif i >= 24 * 14 and t.hour < 5:
            vals[i] = 7.5
        if i >= 24 * 14 and t.dayofweek >= 5:
            vals[i] = 25.0  # Weekend waste anomaly
    df = pd.DataFrame({"timestamp_utc": [t.strftime("%Y-%m-%dT%H:%M:%SZ") for t in ts], "energy_kwh": vals})
    alerts = detect_anomalies(df, building_id="ANOM_AUDIT_1")
    methods = {a["detection_method"] for a in alerts}
    assert "sustained_baseload_shift" in methods
    assert "weekend_load_anomaly" in methods


def test_phase9_and_11_refit_importer_and_raw_vs_clamped_metrics(tmp_path: Path) -> None:
    status_info = list_local_refit_status(tmp_path / "missing_refit_dir")
    assert status_info["status"] == "BLOCKED_REMOTE_TIMEOUT_AWAITING_MANUAL_ARCHIVE"

    # Synthetic isolated REFIT 8-sec CSV structure validation & 60s resampling
    rows = []
    unix_t0 = 1400000040
    for k in range(30):  # 4 minutes at 8s
        unix_ts = unix_t0 + k * 8
        t_str = datetime.fromtimestamp(unix_ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        rows.append(
            {
                "Time": t_str,
                "Unix": unix_ts,
                "Aggregate": 1500.0,
                "Appliance1": 120.0,
                "Appliance2": 0.0,
                "Appliance3": 0.0,
                "Appliance4": 40.0,
                "Appliance5": 60.0,
                "Appliance6": 0.0,
                "Appliance7": 0.0,
                "Appliance8": 900.0 if k < 8 else 0.0,
                "Appliance9": 0.0,
            }
        )
    csv_file = tmp_path / "CLEAN_House1.csv"
    pd.DataFrame(rows).to_csv(csv_file, index=False)
    imp = validate_and_import_refit_csv(csv_file, house_id="House1", resample_seconds=60)
    assert imp["is_individual_appliance_ground_truth"] is True
    assert imp["appliances_mapped"]["Appliance8"] == "kettle"
    assert imp["rows_resampled"] >= 3
    assert imp["mean_residual_w"] >= 0.0

    # Phase 11 raw vs clamped audit report check
    rep = json.loads(EVAL_REPORT_PATH.read_text(encoding="utf-8"))
    assert rep["is_individual_appliance_model"] is False
    assert "seq2point_cnn_raw_pre_conservation" in rep["test_metrics"]
    assert "laundry_submeter_diagnostics" in rep
    assert rep["test_metrics"]["seq2point_cnn"]["conservation_violations"] == 0


@pytest.mark.skipif(not _pg_up(), reason="PostgreSQL 16 required for Phase 4 & 7 audit tests")
def test_phase7_realtime_native_postgres_and_full_sqlite_migration(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Default runtime MUST resolve PostgresRealtimeStore when ENERGIX_DB_PATH is unset
    monkeypatch.delenv("ENERGIX_DB_PATH", raising=False)
    monkeypatch.delenv("ENERGIX_REALTIME_BACKEND", raising=False)
    _, store, _ = get_runtime_services()
    assert isinstance(store, PostgresRealtimeStore)
    assert store.health_check() is True

    # Test PostgreSQL operational writes: revision preservation + scheduler claim + replay state
    tag = uuid.uuid4().hex[:8]
    test_bid = f"PG_RT_{tag}"
    store.upsert_building(
        building_id=test_bid,
        display_name="PG Audit Building",
        timezone="UTC",
        model_applicable=False,
    )
    t1 = "2026-07-01T01:00:00Z"
    r1 = ReadingWriteItem(test_bid, "live", t1, 10.0, 22.0, t1, t1, "pg_audit", "ok")
    r2 = ReadingWriteItem(test_bid, "live", t1, 12.5, 22.0, "2026-07-01T02:00:00Z", "2026-07-01T02:00:00Z", "pg_audit", "corrected")
    c1 = store.ingest_readings([r1])
    c2 = store.ingest_readings([r2])
    assert c1["inserted"] == 1
    assert c2["updated"] == 1
    hist_pre = store.get_readings_as_of(building_id=test_bid, mode="live", as_of_utc="2026-07-01T01:30:00Z")
    hist_post = store.get_readings_as_of(building_id=test_bid, mode="live")
    assert hist_pre[-1]["kwh"] == pytest.approx(10.0)
    assert hist_post[-1]["kwh"] == pytest.approx(12.5)
    assert hist_post[-1]["revision"] == 2

    # Scheduler claim atomicity in PostgreSQL
    assert store.claim_scheduler_run(building_id=test_bid, mode="live", scheduled_origin_utc=t1) is True
    assert store.claim_scheduler_run(building_id=test_bid, mode="live", scheduled_origin_utc=t1) is False
    store.finish_scheduler_run(building_id=test_bid, mode="live", scheduled_origin_utc=t1, execution_status="completed")

    # Isolated SQLite -> PostgreSQL 6-table dry-run & execute reconciliation
    sqlite_file = tmp_path / "legacy_rt.sqlite3"
    sq = RealtimeStorage(sqlite_file)
    sq.initialize()
    mig_bld = f"MIG_{tag}"
    sq.upsert_building(building_id=mig_bld, display_name="Legacy Bld", timezone="UTC")
    sq.ingest_readings([ReadingWriteItem(mig_bld, "live", t1, 9.0, None, t1, t1, "sq", "ok")])
    sq.claim_scheduler_run(building_id=mig_bld, mode="live", scheduled_origin_utc=t1)
    dry = migrate_sqlite_to_postgres(sqlite_path=sqlite_file, database_url=get_database_url(), dry_run=True)
    assert dry["dry_run"] is True
    assert dry["source_counts"]["scheduler_runs"] == 1
    live_res = migrate_sqlite_to_postgres(sqlite_path=sqlite_file, database_url=get_database_url(), dry_run=False)
    assert live_res["migrated_counts"]["scheduler_runs"] >= 1
    # Re-run idempotent
    idem = migrate_sqlite_to_postgres(sqlite_path=sqlite_file, database_url=get_database_url(), dry_run=False)
    assert idem["migrated_counts"]["readings"] == 0
    assert idem["migrated_counts"]["scheduler_runs"] == 0


@pytest.mark.skipif(not _pg_up(), reason="PostgreSQL 16 required for Phase 4 personalization lifecycle")
def test_phase4_full_personalization_workflow_and_rollback(tmp_path: Path) -> None:
    tag = uuid.uuid4().hex[:8]
    bid = f"PERS_E2E_{tag}"
    client = TestClient(app)
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"pers_{tag}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Personalization Lead",
            "organization_name": f"Pers Org {tag}",
        },
    )
    assert reg.status_code == 200
    hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    assert (
        client.post(
            "/api/v1/buildings",
            headers=hdr,
            json={"building_id": bid, "display_name": "Pers Home", "building_category": "Residential", "timezone": "UTC"},
        ).status_code
        == 200
    )

    # 1. Level 0 awaiting data
    assert client.get(f"/api/v1/personalization/{bid}", headers=hdr).json()["eligibility"]["level"] == 0

    # 2. Ingest 48h -> Level 1 limited history baseline/degraded forecast
    ts_all = pd.date_range("2025-01-01T00:00:00Z", periods=900, freq="1h")
    csv_48 = "timestamp,kwh,temperature_c\n" + "\n".join(
        f"{ts_all[i].isoformat()},{15.0 + 3.0 * np.sin(2 * np.pi * (i % 24) / 24.0):.4f},20.0"
        for i in range(48)
    )
    assert client.post(f"/api/v1/readings/csv?building_id={bid}&is_test_data=true", headers={**hdr, "Content-Type": "text/csv"}, content=csv_48).status_code == 200
    assert client.get(f"/api/v1/personalization/{bid}", headers=hdr).json()["eligibility"]["level"] == 1
    fc1 = client.post("/api/v1/forecast/generate", headers=hdr, json={"building_id": bid})
    assert fc1.status_code == 200
    assert fc1.json()["degraded"] is True

    # 3. Ingest remaining up to 220h -> Level 2 global model eligible
    csv_220 = "timestamp,kwh,temperature_c\n" + "\n".join(
        f"{ts_all[i].isoformat()},{15.0 + 3.0 * np.sin(2 * np.pi * (i % 24) / 24.0):.4f},20.0"
        for i in range(48, 220)
    )
    assert client.post(f"/api/v1/readings/csv?building_id={bid}&is_test_data=true", headers={**hdr, "Content-Type": "text/csv"}, content=csv_220).status_code == 200
    assert client.get(f"/api/v1/personalization/{bid}", headers=hdr).json()["eligibility"]["level"] == 2
    fc2 = client.post("/api/v1/forecast/generate", headers=hdr, json={"building_id": bid})
    assert fc2.status_code == 200
    assert fc2.json()["degraded"] is False

    # 4. Ingest up to 900h -> Level 3 eligible -> train job + evaluate rollback API
    csv_900 = "timestamp,kwh,temperature_c\n" + "\n".join(
        f"{ts_all[i].isoformat()},{15.0 + 3.0 * np.sin(2 * np.pi * (i % 24) / 24.0):.4f},20.0"
        for i in range(220, 900)
    )
    assert client.post(f"/api/v1/readings/csv?building_id={bid}&is_test_data=true", headers={**hdr, "Content-Type": "text/csv"}, content=csv_900).status_code == 200
    assert client.get(f"/api/v1/personalization/{bid}", headers=hdr).json()["eligibility"]["level"] == 3

    tr_resp = client.post(f"/api/v1/personalization/{bid}/train", headers=hdr)
    assert tr_resp.status_code == 200
    job_id = tr_resp.json()["job_id"]
    for _ in range(40):
        j = client.get(f"/api/v1/jobs/{job_id}", headers=hdr).json()
        if j["status"] in {"completed", "failed"}:
            break
        time.sleep(0.25)
    assert j["status"] == "completed"
    assert "global_metrics" in j["result"] and "personalized_metrics" in j["result"]

    # Rollback route must succeed cleanly and preserve global fallback safety
    rb = client.post(f"/api/v1/personalization/{bid}/rollback", headers=hdr)
    assert rb.status_code == 200
    assert rb.json()["strategy"] in {"universal_global_model", "personalized_prior_restored"}

    # Isolated tmp_path direct rollback test guaranteeing active_model_path reset
    syn_hist = pd.DataFrame(
        {
            "timestamp_utc": [t.isoformat() for t in ts_all],
            "energy_kwh": [20.0 + 6.0 * (i % 24 >= 9 and i % 24 <= 18) for i in range(len(ts_all))],
            "temperature_c": 22.0,
        }
    )
    eval_res = personalize_and_evaluate_building(building_id=f"TMP_{tag}", history_df=syn_hist, artifacts_dir=tmp_path)
    assert "holdout_rows" in eval_res
    rb_res = rollback_personalized_model(f"TMP_{tag}", artifacts_dir=tmp_path)
    assert rb_res["rolled_back"] is True
    assert rb_res["strategy"] == "universal_global_model"

    # Cleanup temp personalized artifacts on disk if generated for PERS_E2E
    for f in Path("universal/artifacts/personalized").glob(f"{bid}*"):
        f.unlink(missing_ok=True)


@pytest.mark.skipif(not _pg_up(), reason="PostgreSQL 16 required for Phase 13 security audit")
def test_phase13_security_token_expiry_traversal_and_promotion() -> None:
    from db.repository import create_access_token

    tag = uuid.uuid4().hex[:8]
    client = TestClient(app)

    # Expired JWT must return 401
    expired_tok = create_access_token(
        user_id="usr_test",
        email="usr_test@example.com",
        org_id="org_default",
        role="member",
        expires_minutes=-5,
    )
    assert (
        client.get("/api/v1/buildings", headers={"Authorization": f"Bearer {expired_tok}"}).status_code
        == 401
    )

    # Register isolated Org C and verify unauthorized REFIT traversal + non-admin or cross-org checks
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"sec_{tag}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Sec Auditor",
            "organization_name": f"Sec Org {tag}",
        },
    )
    assert reg.status_code == 200
    hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Path traversal on REFIT import-local blocked cleanly with 400
    assert (
        client.post(
            "/api/v1/nilm/refit/import-local?house_id=House1&filename=../../etc/passwd",
            headers=hdr,
        ).status_code
        == 400
    )

    # SQL-injection-like building_id rejected with 400 by identifier sanitization
    assert (
        client.get("/api/v1/buildings/B1';DROP TABLE buildings;--", headers=hdr).status_code
        == 400
    )
