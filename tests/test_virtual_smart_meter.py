"""Tests for Virtual Smart Meter Simulator REST, WebSocket, and 3-Model AI Integration."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


def _sample_reading(ts: str, total_w: float, max_cap: float = 4000.0, ac_on: bool = True) -> dict:
    voltage = 230.0
    apps = [
        {"appliance_id": "AC001", "name": "Air Conditioner", "status": "ON" if ac_on else "OFF", "power_w": 2000.0 if ac_on else 0.0},
        {"appliance_id": "FR001", "name": "Refrigerator", "status": "ON", "power_w": 250.0},
        {"appliance_id": "MW001", "name": "Microwave", "status": "ON" if total_w > 3000 else "OFF", "power_w": 1200.0 if total_w > 3000 else 0.0},
    ]
    return {
        "timestamp": ts,
        "meter_id": "VIRTUAL_METER_001",
        "source": "virtual_smart_meter",
        "voltage": voltage,
        "current": round(total_w / voltage, 2),
        "frequency": 50.0,
        "total_power_w": total_w,
        "energy_kwh": round(total_w / 3600.0 / 1000.0, 6),
        "maximum_capacity_w": max_cap,
        "overload": total_w > max_cap,
        "appliances": apps,
    }


def test_virtual_meter_rest_ingest_overload_and_reset() -> None:
    client.delete("/api/v1/virtual-meter/readings")
    h = client.get("/api/v1/virtual-meter/health")
    assert h.status_code == 200
    assert h.json()["source"] == "virtual_smart_meter"
    assert h.json()["websocket_supported"] is True

    r_ok = client.post(
        "/api/v1/virtual-meter/readings",
        json=_sample_reading("2026-12-18T10:00:00Z", 2250.0, max_cap=4000.0),
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["overload"] is False
    assert r_ok.json()["excess_power_w"] == 0.0

    r_ov = client.post(
        "/api/v1/virtual-meter/readings",
        json=_sample_reading("2026-12-18T10:00:01Z", 4375.0, max_cap=4000.0),
    )
    assert r_ov.status_code == 200
    assert r_ov.json()["overload"] is True
    assert r_ov.json()["excess_power_w"] == 375.0

    listed = client.get("/api/v1/virtual-meter/readings?limit=10")
    assert listed.status_code == 200
    assert listed.json()["count"] == 2
    assert all(row["source"] == "virtual_smart_meter" for row in listed.json()["readings"])


def test_virtual_meter_websocket_stream_and_three_ai_models() -> None:
    client.delete("/api/v1/virtual-meter/readings")
    base_ts = datetime(2026, 12, 18, 10, 0, 0, tzinfo=timezone.utc)

    with client.websocket_connect("/api/v1/virtual-meter/ws") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "connected"

        # Send 15 baseline readings + 1 spike reading over WebSocket
        for i in range(15):
            ts = (base_ts + timedelta(seconds=i * 4)).strftime("%Y-%m-%dT%H:%M:%SZ")
            ws.send_json(_sample_reading(ts, 420.0, max_cap=4000.0, ac_on=False))
            ack = ws.receive_json()
            assert ack["type"] == "ack"
            assert ack["overload"] is False

        spike_ts = (base_ts + timedelta(seconds=64)).strftime("%Y-%m-%dT%H:%M:%SZ")
        ws.send_json(_sample_reading(spike_ts, 3450.0, max_cap=4000.0, ac_on=True))
        ack_spike = ws.receive_json()
        assert ack_spike["type"] == "ack"

    # Run all 3 existing AI models via POST /analyze
    res = client.post("/api/v1/virtual-meter/analyze", json={"building_category": "Residential"})
    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "virtual_smart_meter"

    # 1. Forecasting (XGBoost / cold-start)
    assert len(body["forecasting"]["points"]) == 24
    assert body["forecasting"]["trend"] in {"rising", "falling", "steady"}

    # 2. NILM (CNN-LSTM) vs simulator ground-truth comparison
    assert body["nilm"]["points_analyzed"] >= 1
    assert len(body["nilm"]["comparison"]) == 3
    for c in body["nilm"]["comparison"]:
        assert c["is_measured"] is False
        assert c["ai_predicted_state"] in {"ON", "OFF"}
        assert c["simulator_actual_state"] in {"ON", "OFF"}

    # 3. Anomaly Detection (separate from overload: 3450W < 4000W capacity, yet anomalous spike!)
    assert body["anomaly_detection"]["anomaly_detected"] is True
    assert body["anomaly_detection"]["anomaly_score"] > 0.5
