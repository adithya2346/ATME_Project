"""End-to-end integration tests between Member 1 outputs and Member 2 API/recommendations."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from api import main as api_main
from recommend import config as recommend_config
from recommend.engine import generate_recommendations

client = TestClient(api_main.app, raise_server_exceptions=False)

EXPECTED_BUILDINGS = [
    "Hog_education_Casandra",
    "Hog_education_Donnie",
    "Hog_education_Jewel",
]


def test_real_buildings_metrics_forecast_and_recommendations_e2e() -> None:
    r_bld = client.get("/buildings")
    assert r_bld.status_code == 200
    assert r_bld.json() == {"buildings": EXPECTED_BUILDINGS, "data_source": "real"}

    r_met = client.get("/metrics")
    assert r_met.status_code == 200
    assert r_met.json() == {
        "mape": pytest.approx(9.67279481420204),
        "baseline_mape": pytest.approx(11.88684802549154),
    }
    assert r_met.headers["x-metrics-verified"] == "true"
    assert r_met.headers["x-data-mode"] == "real"
    assert r_met.headers["x-training-status"] == "completed"

    for building_id in EXPECTED_BUILDINGS:
        r_fc = client.get("/forecast", params={"building_id": building_id})
        assert r_fc.status_code == 200
        rows = r_fc.json()
        assert len(rows) == 744
        future = [row for row in rows if row["timestamp"] > "2017-12-31T23:00:00"]
        historical = [row for row in rows if row["timestamp"] <= "2017-12-31T23:00:00"]
        assert len(historical) == 720
        assert len(future) == 24
        assert all(row["actual_kwh"] is not None for row in historical)
        assert all(row["actual_kwh"] is None for row in future)
        assert future[0]["timestamp"] == "2018-01-01T00:00:00"
        assert future[-1]["timestamp"] == "2018-01-01T23:00:00"

        r_rec = client.get("/recommendations", params={"building_id": building_id})
        assert r_rec.status_code == 200
        recs = r_rec.json()
        assert isinstance(recs, list)
        for rec in recs:
            assert set(rec.keys()) == {"title", "reason", "saving_kwh", "saving_inr"}
            assert rec["saving_kwh"] >= 0.0
            assert rec["saving_inr"] >= 0.0
            # Regression guard: historical Dec 2017 test peaks must never trigger future peak rule
            assert rec["title"] != "Shift Non-Essential Loads During Predicted Peak Demand"
            assert "18.63%" not in rec["reason"]
            # Regression guard: BDG2 DST fallback spike (2017-11-05 02:00) must not be billed as waste
            assert "2017-11-05 02:00" not in rec["reason"]
            assert "not measured or guaranteed savings" in rec["reason"].lower() or rec["saving_kwh"] == 0.0

    # Casandra should not receive an unusual-spike savings claim for the DST fallback hour
    cas_recs = client.get("/recommendations", params={"building_id": "Hog_education_Casandra"}).json()
    assert all(rec["title"] != "Investigate Unusual Consumption Spikes" for rec in cas_recs)

    # Verify total estimated savings for Casandra are strictly bounded below 2-year night+weekend consumption
    clean_df = pd.read_csv("data/clean.csv")
    cas_total_kwh = float(clean_df[clean_df["building_id"] == "Hog_education_Casandra"]["kwh"].sum())
    assert sum(rec["saving_kwh"] for rec in cas_recs) < cas_total_kwh


def test_docs_openapi_and_cors_headers() -> None:
    assert client.get("/docs").status_code == 200
    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    assert {"/", "/buildings", "/forecast", "/metrics", "/recommendations"}.issubset(paths)

    cors_resp = client.get("/buildings", headers={"Origin": "http://localhost:8501"})
    assert cors_resp.status_code == 200
    assert cors_resp.headers.get("access-control-allow-origin") in {"http://localhost:8501", "*"}


def test_rejects_unverified_corrupted_missing_or_inconsistent_outputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clean_path = tmp_path / "clean.csv"
    forecast_path = tmp_path / "forecast.csv"
    metrics_path = tmp_path / "metrics.json"
    source_path = tmp_path / "source.json"

    clean_path.write_text(
        "timestamp,building_id,kwh,temp_c\n2017-12-31T23:00:00,B1,100.0,15.0\n",
        encoding="utf-8",
    )
    forecast_path.write_text(
        "timestamp,building_id,actual_kwh,predicted_kwh\n2018-01-01T00:00:00,B1,,105.0\n",
        encoding="utf-8",
    )
    metrics_path.write_text(json.dumps({"mape": 9.0, "baseline_mape": 12.0}), encoding="utf-8")

    def _write_source(**overrides: object) -> None:
        payload = {
            "mode": "real",
            "training_status": "completed",
            "metrics_verified": True,
            "building_ids": ["B1"],
            "forecast_origin": "2017-12-31T23:00:00",
            "run_id": "run-1",
            "output_sha256": {
                "clean.csv": hashlib.sha256(clean_path.read_bytes()).hexdigest(),
                "forecast.csv": hashlib.sha256(forecast_path.read_bytes()).hexdigest(),
                "metrics.json": hashlib.sha256(metrics_path.read_bytes()).hexdigest(),
            },
        }
        payload.update(overrides)
        source_path.write_text(json.dumps(payload), encoding="utf-8")

    monkeypatch.setattr(api_main, "CLEAN_CSV_PATH", clean_path)
    monkeypatch.setattr(api_main, "FORECAST_CSV_PATH", forecast_path)
    monkeypatch.setattr(api_main, "METRICS_JSON_PATH", metrics_path)
    monkeypatch.setattr(api_main, "SOURCE_JSON_PATH", source_path)
    monkeypatch.setattr(recommend_config, "CLEAN_CSV_PATH", clean_path)
    monkeypatch.setattr(recommend_config, "FORECAST_CSV_PATH", forecast_path)

    # 1. Unverified source -> 503 across all data endpoints
    _write_source(metrics_verified=False, training_status="failed")
    for path, params in [
        ("/buildings", None),
        ("/metrics", None),
        ("/forecast", {"building_id": "B1"}),
        ("/recommendations", {"building_id": "B1"}),
    ]:
        resp = client.get(path, params=params)
        assert resp.status_code == 503, (path, resp.text)

    # 2. Checksum mismatch -> 500
    _write_source()
    forecast_path.write_text(
        "timestamp,building_id,actual_kwh,predicted_kwh\n2018-01-01T00:00:00,B1,,999.0\n",
        encoding="utf-8",
    )
    assert client.get("/forecast", params={"building_id": "B1"}).status_code == 500

    # 3. Missing forecast.csv while source.json exists -> 500 (never silently sample)
    forecast_path.unlink()
    assert client.get("/forecast", params={"building_id": "B1"}).status_code == 500

    # 4. Non-finite predicted_kwh -> 500
    forecast_path.write_text(
        "timestamp,building_id,actual_kwh,predicted_kwh\n2018-01-01T00:00:00,B1,,inf\n",
        encoding="utf-8",
    )
    _write_source()
    assert client.get("/forecast", params={"building_id": "B1"}).status_code == 500


def test_recommendation_peak_rule_filters_to_future_horizon_and_handles_clean_gaps(
    tmp_path: Path,
) -> None:
    clean_csv = tmp_path / "clean.csv"
    forecast_csv = tmp_path / "forecast.csv"
    source_json = tmp_path / "source.json"

    pd.DataFrame(
        [
            {"timestamp": "2017-12-30T10:00:00", "building_id": "B1", "kwh": 20.0, "temp_c": 10.0},
            {"timestamp": "2017-12-30T11:00:00", "building_id": "B1", "kwh": None, "temp_c": None},
            {"timestamp": "2017-12-31T10:00:00", "building_id": "B1", "kwh": 20.0, "temp_c": 11.0},
        ]
    ).to_csv(clean_csv, index=False)

    # Past test row has extreme prediction (90.0), future row is normal (22.0) -> must NOT fire peak rule
    pd.DataFrame(
        [
            {"timestamp": "2017-12-31T14:00:00", "building_id": "B1", "actual_kwh": 20.0, "predicted_kwh": 90.0},
            {"timestamp": "2018-01-01T14:00:00", "building_id": "B1", "actual_kwh": None, "predicted_kwh": 22.0},
        ]
    ).to_csv(forecast_csv, index=False)
    source_json.write_text(json.dumps({"forecast_origin": "2017-12-31T23:00:00"}), encoding="utf-8")

    recs = generate_recommendations("B1", clean_csv, forecast_csv)
    assert all("Peak" not in r["title"] for r in recs)


def test_missing_source_json_blocks_silent_sample_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clean_path = tmp_path / "clean.csv"
    clean_path.write_text(
        "timestamp,building_id,kwh,temp_c\n2017-12-31T23:00:00,B1,100.0,15.0\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(api_main, "CLEAN_CSV_PATH", clean_path)
    monkeypatch.setattr(api_main, "SOURCE_JSON_PATH", tmp_path / "missing_source.json")
    monkeypatch.setattr(api_main, "FORECAST_CSV_PATH", tmp_path / "missing_forecast.csv")
    monkeypatch.setattr(api_main, "METRICS_JSON_PATH", tmp_path / "missing_metrics.json")

    assert client.get("/buildings").status_code == 500
    assert client.get("/forecast", params={"building_id": "B1"}).status_code == 500


def test_spike_exclusion_prevents_double_counting_and_dst_artifact_excluded(
    tmp_path: Path,
) -> None:
    # Build 7 days of hourly rows with high night load AND one DST fallback spike + one genuine spike
    times = pd.date_range("2017-11-01T00:00:00", periods=7 * 24, freq="h")
    rows = []
    for ts in times:
        kwh = 100.0
        if ts == pd.Timestamp("2017-11-05T02:00:00"):
            kwh = 200.0  # US DST fallback artifact (1st Sun of Nov 02:00 ~2x adjacent 100.0)
        elif ts == pd.Timestamp("2017-11-03T02:00:00"):
            kwh = 500.0  # Genuine non-DST night spike
        rows.append({"timestamp": ts.isoformat(), "building_id": "B1", "kwh": kwh, "temp_c": 20.0})

    clean_csv = tmp_path / "clean.csv"
    pd.DataFrame(rows).to_csv(clean_csv, index=False)
    recs = generate_recommendations("B1", clean_csv, tmp_path / "missing_forecast.csv")

    spike_rec = next(r for r in recs if r["title"] == "Investigate Unusual Consumption Spikes")
    assert "2017-11-03 02:00" in spike_rec["reason"]
    assert "2017-11-05 02:00" not in spike_rec["reason"]
    # Night-time and weekend savings remain bounded and exclude the genuine spike timestamp
    total_kwh = sum(r["kwh"] for r in rows)
    assert sum(r["saving_kwh"] for r in recs) < total_kwh


def test_missing_forecast_origin_in_source_json_is_rejected(tmp_path: Path) -> None:
    clean_csv = tmp_path / "clean.csv"
    forecast_csv = tmp_path / "forecast.csv"
    source_json = tmp_path / "source.json"
    clean_csv.write_text("timestamp,building_id,kwh,temp_c\n2017-12-31T23:00:00,B1,20.0,10.0\n", encoding="utf-8")
    forecast_csv.write_text("timestamp,building_id,actual_kwh,predicted_kwh\n2018-01-01T00:00:00,B1,,25.0\n", encoding="utf-8")
    source_json.write_text(json.dumps({"mode": "real"}), encoding="utf-8")

    with pytest.raises(Exception, match="forecast_origin"):
        generate_recommendations("B1", clean_csv, forecast_csv)


def test_sample_mode_removed_when_data_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api_main, "SOURCE_JSON_PATH", tmp_path / "missing_source.json")
    monkeypatch.setattr(api_main, "FORECAST_CSV_PATH", tmp_path / "missing_forecast.csv")
    monkeypatch.setattr(api_main, "CLEAN_CSV_PATH", tmp_path / "missing_clean.csv")
    monkeypatch.setattr(recommend_config, "CLEAN_CSV_PATH", tmp_path / "missing_clean.csv")
    monkeypatch.setattr(recommend_config, "FORECAST_CSV_PATH", tmp_path / "missing_forecast.csv")
    monkeypatch.setattr(api_main, "METRICS_JSON_PATH", tmp_path / "missing_metrics.json")

    assert client.get("/buildings").status_code == 500
    assert client.get("/forecast", params={"building_id": "B1"}).status_code == 500
    assert client.get("/recommendations", params={"building_id": "B1"}).status_code == 500


def test_cors_blocks_wildcard_and_allows_local_dashboard() -> None:
    allowed = client.get("/buildings", headers={"Origin": "http://localhost:8501"})
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:8501"

    disallowed = client.get("/buildings", headers={"Origin": "https://untrusted.example"})
    assert disallowed.status_code == 200
    assert disallowed.headers.get("access-control-allow-origin") is None


def test_summary_endpoint_and_rules_module_and_forecast_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from recommend.rules import generate_recommendations as rules_generate

    assert rules_generate is generate_recommendations

    r_all = client.get("/summary")
    assert r_all.status_code == 200
    summaries = r_all.json()
    assert [s["building_id"] for s in summaries] == EXPECTED_BUILDINGS
    for item in summaries:
        assert item["forecast_date"] == "2018-01-01"
        assert item["data_source"] == "real"
        assert item["daily_predicted_kwh"] > 0.0
        assert item["peak_hourly_kwh"] >= item["average_hourly_kwh"] > 0.0
        assert item["peak_timestamp"].startswith("2018-01-01T")

    r_one = client.get("/summary", params={"building_id": "Hog_education_Casandra"})
    assert r_one.status_code == 200
    assert len(r_one.json()) == 1
    assert r_one.json()[0]["peak_timestamp"] == "2018-01-01T14:00:00"

    assert client.get("/summary", params={"building_id": "UNKNOWN"}).status_code == 404
    assert client.get("/summary", params={"building_id": "BAD;ID"}).status_code == 400
    assert client.get("/forecast", params={"building_id": "BAD;ID"}).status_code == 400

    # Bad timestamp in forecast.csv -> 500
    bad_fc = tmp_path / "forecast.csv"
    bad_fc.write_text(
        "timestamp,building_id,actual_kwh,predicted_kwh\nnot-a-date,B1,,10.0\n",
        encoding="utf-8",
    )
    src = tmp_path / "source.json"
    src.write_text(
        json.dumps(
            {
                "mode": "real",
                "training_status": "completed",
                "metrics_verified": True,
                "forecast_origin": "2017-12-31T23:00:00",
                "output_sha256": {"forecast.csv": hashlib.sha256(bad_fc.read_bytes()).hexdigest()},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(api_main, "FORECAST_CSV_PATH", bad_fc)
    monkeypatch.setattr(api_main, "SOURCE_JSON_PATH", src)
    assert client.get("/forecast", params={"building_id": "B1"}).status_code == 500


def test_crlf_source_checksum_accepts_lf_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Simulate Linux git checkout (LF) matching a Windows-recorded CRLF output_sha256
    crlf_bytes = b"timestamp,building_id,actual_kwh,predicted_kwh\r\n2018-01-01T00:00:00,B1,,10.0\r\n"
    lf_bytes = crlf_bytes.replace(b"\r\n", b"\n")
    fc = tmp_path / "forecast.csv"
    fc.write_bytes(lf_bytes)
    src = tmp_path / "source.json"
    src.write_text(
        json.dumps(
            {
                "mode": "real",
                "training_status": "completed",
                "metrics_verified": True,
                "forecast_origin": "2017-12-31T23:00:00",
                "output_sha256": {"forecast.csv": hashlib.sha256(crlf_bytes).hexdigest()},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(api_main, "FORECAST_CSV_PATH", fc)
    monkeypatch.setattr(api_main, "SOURCE_JSON_PATH", src)
    resp = client.get("/forecast", params={"building_id": "B1"})
    assert resp.status_code == 200


def test_dashboard_data_access_against_live_uvicorn_server(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket
    import subprocess
    import sys
    import time
    import tempfile

    dashboard_dir = str((Path(__file__).resolve().parents[1] / "dashboard").resolve())
    if dashboard_dir not in sys.path:
        sys.path.insert(0, dashboard_dir)
    import data_access as da  # noqa: E402

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    server_log = tempfile.TemporaryFile(mode="w+t", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", str(port)],
        stdout=server_log,
        stderr=server_log,
        text=True,
    )
    try:
        base_url = f"http://127.0.0.1:{port}"
        for _ in range(40):
            try:
                import requests

                if requests.get(f"{base_url}/", timeout=1.0).status_code == 200:
                    break
            except Exception:
                time.sleep(0.25)
        else:
            proc.terminate()
            proc.wait(timeout=5)
            server_log.seek(0)
            raise RuntimeError(f"Live uvicorn test server failed to start: {server_log.read()}")

        monkeypatch.setattr(da, "API_BASE_URL", base_url)
        bld = da.get_buildings()
        assert bld.buildings == EXPECTED_BUILDINGS
        assert bld.data_source == "real"

        met = da.get_metrics()
        assert met.verified is True
        assert met.data_mode == "real"
        assert met.training_status == "completed"
        assert met.mape == pytest.approx(9.67279481420204)
        assert met.baseline_mape == pytest.approx(11.88684802549154)

        fc = da.get_forecast("Hog_education_Casandra")
        assert fc.data_source == "real"
        assert len(fc.df) == 744

        recs = da.get_recommendations("Hog_education_Casandra")
        assert recs.data_source == "real"
        assert len(recs.recommendations) == 2
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        server_log.close()
