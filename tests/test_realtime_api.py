"""End-to-end HTTP tests for real-time ingestion, forecasting, replay, status, and rolling metrics."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app


@pytest.fixture()
def api_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    db_file = tmp_path / "api_test.sqlite3"
    monkeypatch.setenv("ENERGIX_DB_PATH", str(db_file))
    monkeypatch.setenv("ENERGIX_API_KEY", "test-secret-key-999")
    monkeypatch.setenv("ENERGIX_SCHEDULER_ENABLED", "false")
    monkeypatch.setenv("ENERGIX_LOCAL_DEV_OVERRIDE", "false")
    return db_file


def test_auth_disabled_unconfigured_keeps_historical_endpoints_working(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ENERGIX_DB_PATH", str(tmp_path / "noauth.sqlite3"))
    monkeypatch.delenv("ENERGIX_API_KEY", raising=False)
    monkeypatch.setenv("ENERGIX_SCHEDULER_ENABLED", "false")
    monkeypatch.setenv("ENERGIX_LOCAL_DEV_OVERRIDE", "false")

    with TestClient(app) as client:
        # Read-only historical endpoints remain operational; realtime routes require auth (401)
        assert client.get("/buildings").status_code == 200
        assert client.get("/metrics").status_code == 200
        assert client.get("/status?mode=live").status_code == 401

        # State-changing operations fail explicitly with 503 when no API key is configured
        r = client.post("/readings", json={"readings": []})
        assert r.status_code == 503
        assert client.post("/replay/start", json={}).status_code == 503


def test_live_json_csv_ingestion_forecast_history_and_security(api_env: Path) -> None:
    with TestClient(app) as client:
        # Wrong/missing key rejected with 401
        assert client.post("/readings", json={"readings": []}).status_code == 401
        assert client.post("/readings", json={"readings": []}, headers={"X-API-Key": "bad"}).status_code == 401

        # Unsupported content type rejected with 415
        ct = client.post(
            "/readings",
            content="not json",
            headers={"X-API-Key": "test-secret-key-999", "Content-Type": "text/plain"},
        )
        assert ct.status_code == 415

        # Inject 200h ending BEFORE an explicit 23:00 CST origin by running ingestion at simulated T_ingest == origin
        origin_dt = datetime(2026, 12, 16, 5, 0, 0, tzinfo=timezone.utc)  # 2026-12-15 23:00 CST
        ingest_clock = origin_dt
        start = origin_dt - timedelta(hours=199)
        batch = [
            {
                "building_id": "Hog_education_Casandra",
                "timestamp": (start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "kwh": 650.0 + (i % 24) * 5.0,
                "temp_c": 10.0,
                "source": "pytest_live",
                "quality_flag": "test_data",
            }
            for i in range(200)
        ]
        # First verify late-arriving telemetry (received at real now > origin) is strictly blocked from earlier origin!
        late_res = client.post(
            "/readings",
            json={"readings": batch[:1]},
            headers={"X-API-Key": "test-secret-key-999"},
        )
        assert late_res.status_code == 200
        blocked_fc = client.post(
            "/forecast/run",
            json={"building_id": "Hog_education_Casandra", "mode": "live", "origin": origin_dt.strftime("%Y-%m-%dT%H:%M:%SZ")},
            headers={"X-API-Key": "test-secret-key-999"},
        )
        assert blocked_fc.status_code == 409

        # Now ingest on-time readings arriving before origin_dt
        from realtime import time_utils as tu
        orig_utc_now = tu.utc_now
        try:
            tu.utc_now = lambda: ingest_clock  # type: ignore[assignment]
            res = client.post(
                "/readings",
                json={"readings": batch},
                headers={"X-API-Key": "test-secret-key-999"},
            )
            assert res.status_code == 200
            assert res.json()["inserted"] == 199
            assert res.json()["duplicates"] == 1

            # Also test CSV upload for Donnie
            csv_body = (
                f"timestamp,kwh,temp_c\n"
                f"{origin_dt.strftime('%Y-%m-%dT%H:%M:%SZ')},250.5,8.2\n"
            ).encode("utf-8")
            csv_res = client.post(
                "/readings/csv?building_id=Hog_education_Donnie",
                content=csv_body,
                headers={"X-API-Key": "test-secret-key-999", "Content-Type": "text/csv"},
            )
            assert csv_res.status_code == 200
            assert csv_res.json()["inserted"] == 1

            # Trigger manual forecast run for origin_dt (valid since available_at <= origin_dt)
            tu.utc_now = lambda: origin_dt + timedelta(minutes=5)  # type: ignore[assignment]
            fc_run = client.post(
                "/forecast/run",
                json={"building_id": "Hog_education_Casandra", "mode": "live", "origin": origin_dt.strftime("%Y-%m-%dT%H:%M:%SZ")},
                headers={"X-API-Key": "test-secret-key-999"},
            )
            assert fc_run.status_code == 200
            assert fc_run.json()["generated"] == 1
        finally:
            tu.utc_now = orig_utc_now

        # Latest forecast, history, status, readings, recommendations (authenticated)
        hdr = {"X-API-Key": "test-secret-key-999"}
        latest_fc = client.get("/forecast/latest?building_id=Hog_education_Casandra&mode=live", headers=hdr)
        assert latest_fc.status_code == 200
        body = latest_fc.json()
        assert len(body["points"]) == 24
        assert body["run"]["model_artifact"] == "model/artifacts/model.txt"

        hist = client.get("/forecast/history?building_id=Hog_education_Casandra&mode=live", headers=hdr)
        assert hist.status_code == 200
        assert len(hist.json()["runs"]) == 1

        recs = client.get("/recommendations/latest?building_id=Hog_education_Casandra&mode=live", headers=hdr)
        assert recs.status_code == 200
        assert recs.json()["mode"] == "live"

        # Invalid & unknown buildings
        assert client.get("/readings/latest?building_id=../bad", headers=hdr).status_code == 400
        assert client.get("/readings/latest?building_id=NoSuchBuilding", headers=hdr).status_code == 404


def test_replay_endpoints_step_metrics_pause_reset(api_env: Path) -> None:
    headers = {"X-API-Key": "test-secret-key-999"}
    with TestClient(app) as client:
        st0 = client.get("/replay/status", headers=headers)
        assert st0.status_code == 200
        assert st0.json()["playback_state"] == "idle"

        step = client.post(
            "/replay/step",
            json={"steps": 48, "start_date": "2017-12-01", "end_date": "2017-12-31"},
            headers=headers,
        )
        assert step.status_code == 200
        assert step.json()["hours_replayed"] == 48
        assert step.json()["forecast_runs_generated"] == 6

        rolling = client.get("/metrics/rolling?mode=replay", headers=headers)
        assert rolling.status_code == 200
        m = rolling.json()
        assert m["evaluated_points"] == 72
        assert m["is_out_of_sample"] is True
        assert m["mape"] is not None

        status_replay = client.get("/status?mode=replay", headers=headers)
        assert status_replay.status_code == 200
        assert status_replay.json()["overall_health"] == "READY"

        # Live readings remain isolated
        live_readings = client.get("/readings/latest?building_id=Hog_education_Casandra&mode=live", headers=headers)
        assert live_readings.status_code == 200
        assert live_readings.json()["count"] == 0

        reset = client.post("/replay/reset", json={}, headers=headers)
        assert reset.status_code == 200
        assert reset.json()["playback_state"] == "idle"
