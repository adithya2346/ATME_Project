"""Phase 3-5 Release Gate verification tests: leakage immutability, scheduler recovery, DB backup, concurrency & security."""

from __future__ import annotations

import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api.main import app
from realtime.config import load_config
from realtime.inference import generate_forecast_for_building
from realtime.scheduler import evaluate_due_forecasts
from realtime.storage import ReadingWriteItem, RealtimeStorage
from realtime.time_utils import format_utc, parse_bdg2_naive_timestamp


def _seed_casandra(store: RealtimeStorage, mode: str = "live") -> datetime:
    clean = pd.read_csv("data/clean.csv")
    sub = clean[
        (clean["building_id"] == "Hog_education_Casandra")
        & (clean["timestamp"] >= "2017-12-20T00:00:00")
        & (clean["timestamp"] <= "2017-12-31T23:00:00")
    ]
    items = []
    for row in sub.itertuples(index=False):
        ts = format_utc(parse_bdg2_naive_timestamp(str(row.timestamp), "US/Central"))
        items.append(
            ReadingWriteItem(
                building_id="Hog_education_Casandra",
                mode=mode,
                timestamp_utc=ts,
                kwh=float(row.kwh),
                temp_c=None if pd.isna(row.temp_c) else float(row.temp_c),
                received_at_utc=ts,
                available_at_utc=ts,
                source="bdg2_seed",
                quality_flag="ok",
            )
        )
    store.ingest_readings(items)
    return parse_bdg2_naive_timestamp("2017-12-31T23:00:00", "US/Central")


def test_immutability_late_temp_and_concurrent_forecast_versions(tmp_path: Path) -> None:
    db = tmp_path / "gate.sqlite3"
    store = RealtimeStorage(db)
    store.initialize()
    cfg = load_config({"ENERGIX_API_KEY": "k"})
    origin = _seed_casandra(store, "live")

    v1 = generate_forecast_for_building(
        store,
        building_id="Hog_education_Casandra",
        mode="live",
        config=cfg,
        origin_utc=origin,
        now_fn=lambda: origin + timedelta(minutes=5),
    )
    v1_points = [p["predicted_kwh"] for p in v1["points"]]

    # Later readings & temperature revisions arriving AFTER origin cannot mutate v1
    after = format_utc(origin + timedelta(hours=2))
    store.ingest_readings(
        [
            ReadingWriteItem(
                building_id="Hog_education_Casandra",
                mode="live",
                timestamp_utc=format_utc(origin - timedelta(hours=1)),
                kwh=88888.0,
                temp_c=55.0,
                received_at_utc=after,
                available_at_utc=after,
                source="late_revision",
                quality_flag="corrected",
            )
        ]
    )
    hist_before = store.get_latest_forecast(building_id="Hog_education_Casandra", mode="live")
    assert hist_before is not None
    assert [p["predicted_kwh"] for p in hist_before[1]] == v1_points

    # Concurrent forced manual forecast generations assign distinct clean versions without IntegrityError
    def run_concurrent(_idx: int) -> int:
        res = generate_forecast_for_building(
            RealtimeStorage(db),
            building_id="Hog_education_Casandra",
            mode="live",
            config=cfg,
            origin_utc=origin,
            force_new_version=True,
            now_fn=lambda: origin + timedelta(hours=3),
        )
        return int(res["run"]["version"])

    with ThreadPoolExecutor(max_workers=4) as pool:
        versions = sorted(pool.map(run_concurrent, range(4)))
    assert versions == [2, 3, 4, 5]


def test_scheduler_stale_claim_failed_retry_and_backup_restore(tmp_path: Path) -> None:
    db = tmp_path / "sched_gate.sqlite3"
    store = RealtimeStorage(db)
    store.initialize()
    cfg = load_config({"ENERGIX_API_KEY": "k"})
    origin = _seed_casandra(store, "live")
    origin_str = format_utc(origin)

    # Simulate a crashed worker leaving a stale 'claimed' lock 10 minutes ago
    crashed_at = origin + timedelta(minutes=6)
    assert store.claim_scheduler_run(
        building_id="Hog_education_Casandra",
        mode="live",
        scheduled_origin_utc=origin_str,
        now_utc=crashed_at,
    )
    # Within TTL (60s later), claim must NOT be stolen
    assert not store.claim_scheduler_run(
        building_id="Hog_education_Casandra",
        mode="live",
        scheduled_origin_utc=origin_str,
        now_utc=crashed_at + timedelta(seconds=60),
        stale_claim_seconds=300,
    )
    # After TTL (10 min later), stale 'claimed' lock is reclaimed and scheduler generates real-time forecast
    recovery_now = crashed_at + timedelta(minutes=10)
    recovered = evaluate_due_forecasts(store, cfg, mode="live", now_fn=lambda: recovery_now, lookback_days=1)
    assert len(recovered) == 1
    assert recovered[0]["status"] == "completed"
    latest = store.get_latest_forecast(building_id="Hog_education_Casandra", mode="live")
    assert latest is not None
    # Verify recovery records authentic wall-clock generated_at, never backdated to crashed_at
    assert latest[0]["generated_at_utc"] == format_utc(recovery_now)

    # Failed inference retry test
    next_origin = origin + timedelta(days=1)
    next_str = format_utc(next_origin)
    assert store.claim_scheduler_run(building_id="Hog_education_Donnie", mode="live", scheduled_origin_utc=next_str, now_utc=recovery_now)
    store.finish_scheduler_run(
        building_id="Hog_education_Donnie",
        mode="live",
        scheduled_origin_utc=next_str,
        execution_status="failed",
        failure_reason="simulated transient error",
    )
    assert store.claim_scheduler_run(
        building_id="Hog_education_Donnie",
        mode="live",
        scheduled_origin_utc=next_str,
        now_utc=recovery_now + timedelta(minutes=1),
    )

    # Online SQLite WAL backup and restore verification
    backup_path = tmp_path / "backup" / "energix.backup.sqlite3"
    store.backup_to(backup_path)
    restored = RealtimeStorage(backup_path)
    assert restored.health_check() is True
    assert restored.count_readings(building_id="Hog_education_Casandra", mode="live") == 288
    assert restored.count_forecast_runs(mode="live") == 1


def test_comprehensive_security_and_git_hygiene_matrix(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    db_file = tmp_path / "sec.sqlite3"
    monkeypatch.setenv("ENERGIX_DB_PATH", str(db_file))
    monkeypatch.setenv("ENERGIX_SCHEDULER_ENABLED", "false")
    monkeypatch.setenv("ENERGIX_MAX_REQUEST_BYTES", "2048")

    # 1. Unconfigured auth (no key & no override) disables ALL 8 state-changing routes while preserving historical reads
    monkeypatch.delenv("ENERGIX_API_KEY", raising=False)
    monkeypatch.setenv("ENERGIX_LOCAL_DEV_OVERRIDE", "false")

    protected_calls = [
        ("POST", "/readings", {"json": {"readings": []}}),
        ("POST", "/readings/csv", {"content": b"timestamp,kwh\n", "headers": {"Content-Type": "text/csv"}}),
        ("POST", "/forecast/run", {"json": {}}),
        ("POST", "/replay/start", {"json": {}}),
        ("POST", "/replay/pause", {"json": {}}),
        ("POST", "/replay/resume", {"json": {}}),
        ("POST", "/replay/step", {"json": {"steps": 1}}),
        ("POST", "/replay/reset", {"json": {}}),
    ]
    with TestClient(app) as client:
        assert client.get("/buildings").status_code == 200
        for _method, path, kwargs in protected_calls:
            resp = client.post(path, **kwargs)
            assert resp.status_code == 503, f"Expected 503 on unconfigured auth for {path}, got {resp.status_code}"

    # 2. Configured auth rejects missing/bad keys with 401 and validates payloads strictly
    monkeypatch.setenv("ENERGIX_API_KEY", "gate-secret-key-xyz")
    auth_headers = {"X-API-Key": "gate-secret-key-xyz"}
    with TestClient(app) as client:
        for _method, path, kwargs in protected_calls:
            assert client.post(path, **kwargs).status_code == 401
            bad_headers = {**kwargs.get("headers", {}), "X-API-Key": "wrong-key"}
            bad_kwargs = {**kwargs, "headers": bad_headers}
            assert client.post(path, **bad_kwargs).status_code == 401

        # NaN / Infinity JSON rejection
        nan_resp = client.post(
            "/readings",
            content='{"readings":[{"building_id":"Hog_education_Casandra","timestamp":"2026-12-17T08:00:00Z","kwh":NaN}]}',
            headers={**auth_headers, "Content-Type": "application/json"},
        )
        assert nan_resp.status_code in (400, 422)

        # Negative kWh rejection
        neg_resp = client.post(
            "/readings",
            json={"readings": [{"building_id": "Hog_education_Casandra", "timestamp": "2026-12-17T08:00:00Z", "kwh": -1.5}]},
            headers=auth_headers,
        )
        assert neg_resp.status_code == 400

        # Oversized payload rejection (413)
        big_resp = client.post(
            "/readings",
            content=("x" * 3000),
            headers={**auth_headers, "Content-Type": "application/json"},
        )
        assert big_resp.status_code == 413

        # SQL injection and cross-mode boundary checks (authenticated)
        assert client.get("/readings/latest?building_id=' OR 1=1;--", headers=auth_headers).status_code == 400
        assert client.get("/readings/latest?building_id=Hog_education_Casandra&mode=historical", headers=auth_headers).status_code == 422

    # 3. Verify tracked files never include .env or runtime sqlite databases
    tracked = subprocess.check_output(["git", "ls-files"], text=True).splitlines()
    assert not any(f.endswith(".sqlite3") or f == ".env" or f.startswith("runtime/") for f in tracked)
