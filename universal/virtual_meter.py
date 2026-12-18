"""Backend storage and AI analysis integration for the Virtual Smart Meter Simulator.

Strictly isolates simulated readings (`source='virtual_smart_meter'`) from real-world
datasets and routes incoming telemetry to the three existing AI models:
1. XGBoost Forecasting (`UniversalForecaster`, model_family='xgboost')
2. NILM Disaggregation (`run_nilm_disaggregation`, zero ground-truth leakage)
3. Anomaly Detection (`detect_anomalies` + IsolationForest score)
"""

from __future__ import annotations

import json
import math
import threading
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

from nilm.estimation import run_nilm_disaggregation
from universal.anomaly import detect_anomalies
from universal.datasets import REPO_ROOT
from universal.forecasting import UniversalForecaster

VIRTUAL_METER_LOG_PATH = REPO_ROOT / "runtime" / "virtual_smart_meter_readings.jsonl"
MAX_MEMORY_READINGS = 3600  # 1 hour at 1-second resolution
MIN_LIVE_WINDOW_READINGS = 10  # Minimum trailing window required for sequential live step runs

_FORECASTER_LOCK = threading.Lock()
_CACHED_FORECASTER: UniversalForecaster | None = None


def get_cached_forecaster() -> UniversalForecaster:
    """Return a thread-safe cached UniversalForecaster instance reused across requests."""
    global _CACHED_FORECASTER
    if _CACHED_FORECASTER is None:
        with _FORECASTER_LOCK:
            if _CACHED_FORECASTER is None:
                _CACHED_FORECASTER = UniversalForecaster()
    return _CACHED_FORECASTER


class VirtualMeterStore:
    """Thread-safe bounded store isolating `source='virtual_smart_meter'` telemetry."""

    def __init__(self, log_path: Path = VIRTUAL_METER_LOG_PATH, max_items: int = MAX_MEMORY_READINGS) -> None:
        self._lock = threading.Lock()
        self._log_path = log_path
        self._readings: deque[dict[str, Any]] = deque(maxlen=max_items)
        self._load_existing()

    def _load_existing(self) -> None:
        if not self._log_path.exists():
            return
        try:
            lines = self._log_path.read_text(encoding="utf-8").splitlines()[-self._readings.maxlen :]  # type: ignore[operator]
            for line in lines:
                line = line.strip()
                if line:
                    self._readings.append(json.loads(line))
        except Exception:
            # Corrupt or partial tail line should not prevent startup
            pass

    def append(self, reading: dict[str, Any]) -> dict[str, Any]:
        record = {**reading, "source": "virtual_smart_meter"}
        with self._lock:
            self._readings.append(record)
            try:
                self._log_path.parent.mkdir(parents=True, exist_ok=True)
                with self._log_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(record) + "\n")
            except OSError:
                pass
        return record

    def list_readings(self, limit: int = 300) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._readings)
        return items[-max(1, min(limit, MAX_MEMORY_READINGS)) :]

    def clear(self) -> int:
        with self._lock:
            count = len(self._readings)
            self._readings.clear()
            if self._log_path.exists():
                try:
                    self._log_path.unlink()
                except OSError:
                    pass
        return count


_DEFAULT_STORE = VirtualMeterStore()


def get_virtual_meter_store() -> VirtualMeterStore:
    return _DEFAULT_STORE


def _map_appliance_to_circuit(name: str) -> str:
    """Group ground-truth simulator appliances into UCI NILM circuit categories for post-inference comparison."""
    n = name.lower()
    if any(k in n for k in ("microwave", "oven", "dishwasher", "purifier")):
        return "kitchen_submeter"
    if any(k in n for k in ("washing", "refrigerator", "fridge", "iron", "light", "fan", "tv", "television", "computer", "laptop")):
        return "laundry_submeter"
    if any(k in n for k in ("air conditioner", "ac", "water heater", "water pump")):
        return "hvac_water_heater"
    return "other"


def _prepare_virtual_meter_dataframe(readings: list[dict[str, Any]]) -> pd.DataFrame:
    """Validate and sort incoming `virtual_smart_meter` telemetry into a UTC DataFrame."""
    if not readings:
        raise ValueError("No virtual smart meter readings available for AI analysis.")

    df = pd.DataFrame(readings).copy()
    df["ts"] = pd.to_datetime(df["timestamp"], utc=True, errors="coerce")
    df = df.dropna(subset=["ts"]).sort_values("ts").reset_index(drop=True)
    if df.empty:
        raise ValueError("No valid timestamps in virtual smart meter readings.")
    return df


def run_virtual_meter_forecasting(
    df: pd.DataFrame,
    *,
    building_category: str = "Residential",
) -> dict[str, Any]:
    """Run Model 1 (XGBoost / cold-start diurnal prior) on prepared virtual meter telemetry."""
    latest = df.iloc[-1]
    latest_power_w = float(latest["total_power_w"])

    work = df.copy()
    work["hour_utc"] = work["ts"].dt.floor("h")
    hourly = (
        work.groupby("hour_utc", as_index=False)
        .agg(mean_power_w=("total_power_w", "mean"), count=("total_power_w", "count"))
        .sort_values("hour_utc")
    )
    hourly["energy_kwh"] = (hourly["mean_power_w"] / 1000.0).clip(lower=0.0)
    hourly["timestamp_utc"] = hourly["hour_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    fc = get_cached_forecaster()
    next_24_targets = [
        (hourly["hour_utc"].iloc[-1] + timedelta(hours=h + 1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for h in range(24)
    ]

    if len(hourly) >= 24:
        # Fill any missing hourly gaps with causal forward-fill to satisfy contiguous hourly contract
        full_idx = pd.date_range(hourly["hour_utc"].iloc[0], hourly["hour_utc"].iloc[-1], freq="h", tz="UTC")
        grid = pd.DataFrame({"hour_utc": full_idx}).merge(hourly[["hour_utc", "energy_kwh"]], on="hour_utc", how="left")
        grid["energy_kwh"] = grid["energy_kwh"].ffill().fillna(float(hourly["energy_kwh"].median()))
        grid["timestamp_utc"] = grid["hour_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        grid["building_id"] = str(latest.get("meter_id", "VIRTUAL_METER_001"))
        fc_df = fc.predict_next_24h(
            grid[["building_id", "timestamp_utc", "energy_kwh"]],
            target_timestamps_utc=next_24_targets,
            building_category=building_category,
            model_family="xgboost",
        )
        fc_mode = "universal_xgboost_24h"
    else:
        # <24h of live simulation: use lag-free cold-start prior + anchor to observed mean kW
        cs_df = fc.predict_cold_start_24h(
            target_timestamps_utc=next_24_targets,
            building_category=building_category,
            recent_median_kwh=float(hourly["energy_kwh"].median()),
        )
        obs_mean_kwh = max(0.05, float(hourly["energy_kwh"].mean()))
        cs_mean = max(0.05, float(cs_df["predicted_kwh"].mean()))
        # Blend cold-start diurnal shape with observed simulator scale
        cs_df["predicted_kwh"] = np.maximum(0.0, cs_df["predicted_kwh"] * (0.5 + 0.5 * (obs_mean_kwh / cs_mean)))
        fc_df = cs_df
        fc_mode = "cold_start_diurnal_prior"

    pred_vals = fc_df["predicted_kwh"].to_numpy(dtype=float)
    current_kwh_rate = latest_power_w / 1000.0
    next_hour_kwh = float(pred_vals[0]) if len(pred_vals) else current_kwh_rate
    mean_pred_kwh = float(np.mean(pred_vals)) if len(pred_vals) else current_kwh_rate
    if mean_pred_kwh > current_kwh_rate * 1.08:
        trend = "rising"
    elif mean_pred_kwh < current_kwh_rate * 0.92:
        trend = "falling"
    else:
        trend = "steady"

    return {
        "model_name": fc_mode,
        "history_hours_observed": int(len(hourly)),
        "current_power_kw": round(current_kwh_rate, 4),
        "predicted_next_hour_kwh": round(next_hour_kwh, 4),
        "predicted_24h_total_kwh": round(float(np.sum(pred_vals)), 3),
        "trend": trend,
        "points": [
            {
                "timestamp_utc": str(row["timestamp_utc"]),
                "predicted_kwh": round(float(row["predicted_kwh"]), 4),
                "method": str(row["method"]),
            }
            for _, row in fc_df.iterrows()
        ],
    }


def run_virtual_meter_nilm(
    df: pd.DataFrame,
    *,
    building_category: str = "Residential",
) -> dict[str, Any]:
    """Run Model 2 (NILM Disaggregation) on aggregate virtual meter power with zero simulator label leakage."""
    latest = df.iloc[-1]
    latest_power_w = float(latest["total_power_w"])

    work = df.copy()
    work["min_utc"] = work["ts"].dt.floor("min")
    min_agg = (
        work.groupby("min_utc", as_index=False)
        .agg(value=("total_power_w", "mean"))
        .sort_values("min_utc")
    )
    min_agg["timestamp_utc"] = min_agg["min_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    # Resample onto contiguous 1-min grid if sparse gaps exist
    if len(min_agg) >= 2:
        m_grid = pd.DataFrame(
            {"min_utc": pd.date_range(min_agg["min_utc"].iloc[0], min_agg["min_utc"].iloc[-1], freq="min", tz="UTC")}
        ).merge(min_agg[["min_utc", "value"]], on="min_utc", how="left")
        m_grid["value"] = m_grid["value"].ffill().fillna(latest_power_w)
        m_grid["timestamp_utc"] = m_grid["min_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        nilm_input = m_grid[["timestamp_utc", "value"]]
    else:
        nilm_input = min_agg[["timestamp_utc", "value"]]

    nilm_out = run_nilm_disaggregation(
        nilm_input,
        building_domain=building_category,
        sampling_interval_seconds=60,
        unit="W",
    )

    # Post-inference comparison with simulator ground-truth (kept strictly separate from model input)
    latest_apps = latest.get("appliances") or []
    gt_by_circuit: dict[str, dict[str, Any]] = {
        "kitchen_submeter": {"actual_power_w": 0.0, "active_appliances": []},
        "laundry_submeter": {"actual_power_w": 0.0, "active_appliances": []},
        "hvac_water_heater": {"actual_power_w": 0.0, "active_appliances": []},
    }
    for app in latest_apps:
        if str(app.get("status", "")).upper() == "ON":
            circ = _map_appliance_to_circuit(str(app.get("name", "")))
            if circ in gt_by_circuit:
                gt_by_circuit[circ]["actual_power_w"] += float(app.get("power_w", 0.0))
                gt_by_circuit[circ]["active_appliances"].append(str(app.get("name", "")))

    nilm_preds = nilm_out.get("predictions", [])
    latest_nilm_ts = nilm_preds[-1]["timestamp_utc"] if nilm_preds else None
    latest_nilm_recs = [r for r in nilm_preds if r["timestamp_utc"] == latest_nilm_ts]
    nilm_comparison = []
    for rec in latest_nilm_recs:
        code = rec["appliance_type_code"]
        gt = gt_by_circuit.get(code, {"actual_power_w": 0.0, "active_appliances": []})
        nilm_comparison.append(
            {
                "circuit_code": code,
                "display_name": rec["display_name"],
                "ai_predicted_power_w": round(float(rec["estimated_power_w"]), 2),
                "ai_predicted_state": rec["operating_state"],
                "simulator_actual_power_w": round(float(gt["actual_power_w"]), 2),
                "simulator_actual_state": "ON" if gt["actual_power_w"] > 0.0 else "OFF",
                "active_simulator_appliances": gt["active_appliances"],
                "is_measured": False,
            }
        )

    return {
        "model_name": nilm_out["model_name"],
        "model_version": nilm_out["model_version"],
        "points_analyzed": nilm_out["points_analyzed"],
        "aggregate_energy_kwh": nilm_out["aggregate_energy_kwh"],
        "disaggregated_energy_kwh": nilm_out["disaggregated_energy_kwh"],
        "unallocated_residual_kwh": nilm_out["unallocated_residual_kwh"],
        "comparison": nilm_comparison,
    }


def run_virtual_meter_anomaly(df: pd.DataFrame) -> dict[str, Any]:
    """Run Model 3 (Anomaly Detection) independently of deterministic static capacity overload."""
    latest = df.iloc[-1]
    latest_power_w = float(latest["total_power_w"])
    latest_ts = df["ts"].iloc[-1]

    series_df = pd.DataFrame(
        {
            "timestamp_utc": df["ts"].dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "energy_kwh": (df["total_power_w"].astype(float) / 1000.0).clip(lower=0.0),
        }
    )
    ml_alerts = detect_anomalies(
        series_df,
        building_id=str(latest.get("meter_id", "VIRTUAL_METER_001")),
        meter_id=str(latest.get("meter_id", "VIRTUAL_METER_001")),
        max_alerts=25,
    )
    # Exclude interval_continuity_check on 1-second sub-hourly stream (detect_anomalies checks 1h diffs)
    ml_alerts = [a for a in ml_alerts if a["detection_method"] != "interval_continuity_check"]

    # Compute continuous statistical anomaly score for the latest reading relative to trailing baseline
    powers = df["total_power_w"].astype(float).to_numpy()
    if len(powers) >= MIN_LIVE_WINDOW_READINGS:
        med = float(np.median(powers[:-1]))
        mad = max(float(np.median(np.abs(powers[:-1] - med))), 25.0)
        robust_z = max(0.0, 0.6745 * (latest_power_w - med) / mad)
        # Map robust z-score smoothly into [0, 1] anomaly score
        anomaly_score = round(float(1.0 - math.exp(-robust_z / 3.5)), 4)
    else:
        robust_z = 0.0
        anomaly_score = 0.0

    is_ml_anomaly = len(ml_alerts) > 0 or robust_z >= 3.5
    possible_cause = "Normal operating variance within historical simulator baseline."
    if is_ml_anomaly:
        if ml_alerts:
            possible_cause = str(ml_alerts[-1]["supporting_explanation"])
        else:
            possible_cause = (
                f"Sudden load deviation ({latest_power_w:.0f} W vs trailing median {float(np.median(powers[:-1])):.0f} W, "
                f"robust Z={robust_z:.2f}) detected independently of static capacity limits."
            )

    return {
        "status": "anomaly_detected" if is_ml_anomaly else "normal",
        "anomaly_detected": bool(is_ml_anomaly),
        "anomaly_score": anomaly_score,
        "timestamp": latest_ts.isoformat().replace("+00:00", "Z"),
        "possible_cause": possible_cause,
        "alerts_count": len(ml_alerts),
        "recent_alerts": ml_alerts[-5:],
    }


def analyze_virtual_meter_step(
    readings: list[dict[str, Any]],
    *,
    step: Literal["forecasting", "nilm", "anomaly"],
    building_category: str = "Residential",
    min_window: int = MIN_LIVE_WINDOW_READINGS,
) -> dict[str, Any]:
    """Run a single stage of the sequential live AI pipeline with minimum window validation."""
    df = _prepare_virtual_meter_dataframe(readings)
    if len(df) < min_window:
        raise ValueError(
            f"Minimum window of {min_window} live readings required before running {step} "
            f"(received {len(df)})."
        )

    if step == "forecasting":
        step_result = run_virtual_meter_forecasting(df, building_category=building_category)
    elif step == "nilm":
        step_result = run_virtual_meter_nilm(df, building_category=building_category)
    elif step == "anomaly":
        step_result = run_virtual_meter_anomaly(df)
    else:
        raise ValueError(f"Unsupported pipeline step: {step}")

    return {
        "step": step,
        "source": "virtual_smart_meter",
        "readings_count": int(len(df)),
        "window_start_utc": df["ts"].iloc[0].isoformat().replace("+00:00", "Z"),
        "window_end_utc": df["ts"].iloc[-1].isoformat().replace("+00:00", "Z"),
        "completed_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "result": step_result,
    }


def analyze_virtual_meter_readings(
    readings: list[dict[str, Any]],
    *,
    building_category: str = "Residential",
) -> dict[str, Any]:
    """Run all three existing AI models on incoming `virtual_smart_meter` readings."""
    df = _prepare_virtual_meter_dataframe(readings)
    forecast_section = run_virtual_meter_forecasting(df, building_category=building_category)
    nilm_section = run_virtual_meter_nilm(df, building_category=building_category)
    anomaly_section = run_virtual_meter_anomaly(df)

    return {
        "analyzed_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source": "virtual_smart_meter",
        "readings_count": int(len(df)),
        "forecasting": forecast_section,
        "nilm": nilm_section,
        "anomaly_detection": anomaly_section,
    }
