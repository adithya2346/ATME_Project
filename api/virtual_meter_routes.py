"""REST & WebSocket API routes for the Virtual Smart Meter Simulator."""

from __future__ import annotations

import json
import logging
from typing import Any, Literal

import anyio
from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, ConfigDict, Field

from universal.virtual_meter import analyze_virtual_meter_readings, get_virtual_meter_store

logger = logging.getLogger(__name__)

virtual_meter_router = APIRouter(prefix="/api/v1/virtual-meter", tags=["virtual-smart-meter"])


class ApplianceTelemetry(BaseModel):
    model_config = ConfigDict(extra="allow")

    appliance_id: str | None = Field(default=None, min_length=1, max_length=64)
    id: str | None = Field(default=None, min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)
    status: Literal["ON", "OFF"]
    power_w: float = Field(..., ge=0.0)


class VirtualMeterReadingPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    timestamp: str = Field(..., min_length=10, max_length=64)
    meter_id: str = Field(default="VIRTUAL_METER_001", min_length=1, max_length=64)
    source: Literal["virtual_smart_meter"] = "virtual_smart_meter"
    voltage: float = Field(..., gt=0.0, le=500.0)
    current: float = Field(..., ge=0.0, le=500.0)
    frequency: float = Field(..., gt=0.0, le=100.0)
    total_power_w: float = Field(..., ge=0.0, le=100000.0)
    energy_kwh: float = Field(..., ge=0.0)
    maximum_capacity_w: float = Field(..., gt=0.0, le=100000.0)
    overload: bool
    appliances: list[ApplianceTelemetry] = Field(default_factory=list)


class AnalyzeMeterRequest(BaseModel):
    readings: list[VirtualMeterReadingPayload] | None = None
    building_category: str = Field(default="Residential")


@virtual_meter_router.get("/health")
def virtual_meter_health() -> dict[str, Any]:
    store = get_virtual_meter_store()
    recent = store.list_readings(limit=1)
    return {
        "status": "connected",
        "source": "virtual_smart_meter",
        "stored_readings": len(store.list_readings(limit=3600)),
        "latest_timestamp": recent[-1]["timestamp"] if recent else None,
        "websocket_supported": True,
    }


@virtual_meter_router.post("/readings")
def ingest_virtual_meter_reading(payload: VirtualMeterReadingPayload) -> dict[str, Any]:
    store = get_virtual_meter_store()
    saved = store.append(payload.model_dump())
    excess_w = max(0.0, float(saved["total_power_w"]) - float(saved["maximum_capacity_w"]))
    return {
        "accepted": True,
        "source": "virtual_smart_meter",
        "meter_id": saved["meter_id"],
        "timestamp": saved["timestamp"],
        "overload": bool(saved["overload"]),
        "excess_power_w": round(excess_w, 2),
        "stored_count": len(store.list_readings(limit=3600)),
    }


@virtual_meter_router.get("/readings")
def list_virtual_meter_readings(limit: int = Query(default=300, ge=1, le=3600)) -> dict[str, Any]:
    store = get_virtual_meter_store()
    rows = store.list_readings(limit=limit)
    return {
        "source": "virtual_smart_meter",
        "count": len(rows),
        "readings": rows,
    }


@virtual_meter_router.delete("/readings")
def reset_virtual_meter_readings() -> dict[str, Any]:
    store = get_virtual_meter_store()
    cleared = store.clear()
    return {"cleared": cleared, "source": "virtual_smart_meter"}


@virtual_meter_router.post("/analyze")
async def analyze_virtual_meter(request: AnalyzeMeterRequest | None = None) -> dict[str, Any]:
    store = get_virtual_meter_store()
    if request and request.readings:
        for item in request.readings:
            store.append(item.model_dump())
        readings = [r.model_dump() for r in request.readings]
        # Combine with stored history so hourly/1-min models have full context
        stored = store.list_readings(limit=3600)
        if len(stored) >= len(readings):
            readings = stored
    else:
        readings = store.list_readings(limit=3600)

    if not readings:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No virtual smart meter readings available. Start the simulation or transmit readings first.",
        )

    cat = request.building_category if request else "Residential"
    try:
        return await anyio.to_thread.run_sync(
            lambda: analyze_virtual_meter_readings(readings, building_category=cat)
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Virtual smart meter AI analysis failed")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


@virtual_meter_router.websocket("/ws")
async def virtual_meter_websocket(websocket: WebSocket) -> None:
    await websocket.accept()
    store = get_virtual_meter_store()
    await websocket.send_json({"type": "connected", "source": "virtual_smart_meter"})
    try:
        while True:
            raw_text = await websocket.receive_text()
            try:
                msg = json.loads(raw_text)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "detail": "Invalid JSON payload."})
                continue

            if isinstance(msg, dict) and msg.get("action") == "analyze":
                readings = store.list_readings(limit=3600)
                if not readings:
                    await websocket.send_json({"type": "error", "detail": "No readings to analyze."})
                    continue
                result = await anyio.to_thread.run_sync(
                    lambda: analyze_virtual_meter_readings(readings)
                )
                await websocket.send_json({"type": "analysis", "data": result})
                continue

            try:
                payload = VirtualMeterReadingPayload.model_validate(msg)
            except Exception as exc:
                await websocket.send_json({"type": "error", "detail": f"Validation error: {exc}"})
                continue

            saved = store.append(payload.model_dump())
            excess_w = max(0.0, float(saved["total_power_w"]) - float(saved["maximum_capacity_w"]))

            # Forward incoming simulator readings to the three existing AI models on the backend
            # without blocking the WebSocket ACK or executing AI in the frontend.
            readings = store.list_readings(limit=3600)
            if len(readings) == 1 or len(readings) % 5 == 0:
                try:
                    await anyio.to_thread.run_sync(lambda: analyze_virtual_meter_readings(readings))
                except Exception as exc:
                    logger.debug("Background virtual meter AI forwarding skipped: %s", exc)

            await websocket.send_json(
                {
                    "type": "ack",
                    "timestamp": saved["timestamp"],
                    "overload": bool(saved["overload"]),
                    "excess_power_w": round(excess_w, 2),
                    "stored_count": len(readings),
                }
            )
    except WebSocketDisconnect:
        return
