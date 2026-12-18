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
        ts_val = str(record.get("timestamp") or "")
        meter_id = str(record.get("meter_id") or "")
        with self._lock:
            if self._readings:
                last = self._readings[-1]
                if str(last.get("timestamp") or "") == ts_val and str(last.get("meter_id") or "") == meter_id:
                    return last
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
    tariff_inr_per_kwh: float = 8.0,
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
        confidence_level = "normal" if len(hourly) >= 192 else "degraded"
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
        confidence_level = "low"

    pred_vals = fc_df["predicted_kwh"].to_numpy(dtype=float)
    current_kwh_rate = latest_power_w / 1000.0
    next_hour_kwh = float(pred_vals[0]) if len(pred_vals) else current_kwh_rate
    mean_pred_kwh = float(np.mean(pred_vals)) if len(pred_vals) else current_kwh_rate
    obs_base = max(current_kwh_rate, 1e-6)
    delta_pct = ((mean_pred_kwh - obs_base) / obs_base) * 100.0 if current_kwh_rate > 1e-6 else 0.0
    if mean_pred_kwh > current_kwh_rate * 1.08:
        trend = "rising"
    elif mean_pred_kwh < current_kwh_rate * 0.92:
        trend = "falling"
    else:
        trend = "steady"

    rate = max(0.0, float(tariff_inr_per_kwh))
    next_24h_total = round(float(np.sum(pred_vals)), 3)
    expected_monthly_kwh = round(next_24h_total * 30.0, 2)
    points = [
        {
            "timestamp_utc": str(row["timestamp_utc"]),
            "predicted_kwh": round(float(row["predicted_kwh"]), 4),
            "method": str(row["method"]),
        }
        for _, row in fc_df.iterrows()
    ]
    hourly_forecast = [
        {
            "timestamp_utc": pt["timestamp_utc"],
            "predicted_kwh": pt["predicted_kwh"],
            "baseline_week_kwh": None,
            "method": pt["method"],
        }
        for pt in points
    ]
    peak_pt = max(points, key=lambda p: p["predicted_kwh"]) if points else {
        "timestamp_utc": str(latest["timestamp"]),
        "predicted_kwh": round(current_kwh_rate, 4),
    }
    day1_date = peak_pt["timestamp_utc"][:10]
    daily_forecast = [
        {
            "date": day1_date,
            "predicted_kwh": round(next_24h_total, 2),
            "estimated_bill_inr": round(next_24h_total * rate, 2),
            "is_recursive_projection": False,
        }
    ]
    observed_series = [
        {
            "timestamp_utc": str(r["timestamp"]),
            "actual_kwh": round(float(r["total_power_w"]) / 1000.0, 4),
            "predicted_kwh": None,
        }
        for _, r in df.tail(60).iterrows()
    ]
    forecast_series = [
        {
            "timestamp_utc": pt["timestamp_utc"],
            "actual_kwh": None,
            "predicted_kwh": pt["predicted_kwh"],
        }
        for pt in points
    ]

    return {
        "model_name": fc_mode,
        "model_used": fc_mode,
        "method_used": fc_mode,
        "confidence_level": confidence_level,
        "history_hours_observed": int(len(hourly)),
        "history_hours_used": int(len(hourly)),
        "seven_day_supported": False,
        "seven_day_note": (
            f"Live window spans {len(hourly)}h; displaying verified 24h forecast only "
            "(7-day recursive roll requires >=168h contiguous hourly history)."
        ),
        "current_power_kw": round(current_kwh_rate, 4),
        "predicted_next_hour_kwh": round(next_hour_kwh, 4),
        "predicted_24h_total_kwh": next_24h_total,
        "next_24h_total_kwh": next_24h_total,
        "next_7d_total_kwh": None,
        "expected_24h_bill_inr": round(next_24h_total * rate, 2),
        "expected_monthly_kwh": expected_monthly_kwh,
        "expected_monthly_bill_inr": round(expected_monthly_kwh * rate, 2),
        "trend": trend,
        "trend_delta_pct": round(delta_pct, 2),
        "peak_period": {
            "timestamp_utc": peak_pt["timestamp_utc"],
            "predicted_kwh": peak_pt["predicted_kwh"],
        },
        "points": points,
        "hourly_forecast": hourly_forecast,
        "daily_forecast": daily_forecast,
        "historical_vs_forecast": observed_series + forecast_series,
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

    agg_kwh = max(float(nilm_out["aggregate_energy_kwh"]), 1e-6)
    res_kwh = float(nilm_out["unallocated_residual_kwh"])
    circuits_with_residual = list(nilm_out.get("summary_by_circuit", [])) + [
        {
            "appliance_type_code": "unallocated_residual",
            "display_name": "Unallocated Residual (Other / Unmetered Load)",
            "appliance_id": None,
            "user_confirmed": False,
            "estimated_energy_kwh": round(res_kwh, 4),
            "share_of_aggregate": round(res_kwh / agg_kwh, 4),
            "mean_power_w": 0.0,
            "peak_power_w": 0.0,
            "active_intervals": 0,
            "total_intervals": int(nilm_out["points_analyzed"]),
            "is_measured": False,
        }
    ]

    return {
        "eligible": True,
        "status_code": "ELIGIBLE",
        "capability_label": nilm_out.get("capability_label", "Residential Circuit-Level Estimation (UCI ID 235)"),
        "is_measured": False,
        "model_name": nilm_out["model_name"],
        "model_version": nilm_out["model_version"],
        "points_analyzed": nilm_out["points_analyzed"],
        "provenance_disclosure": nilm_out.get(
            "provenance_disclosure",
            "Circuit predictions are NILM model estimates (is_measured=false) derived from aggregate power only.",
        ),
        "aggregate_energy_kwh": nilm_out["aggregate_energy_kwh"],
        "disaggregated_energy_kwh": nilm_out["disaggregated_energy_kwh"],
        "unallocated_residual_kwh": nilm_out["unallocated_residual_kwh"],
        "summary_by_circuit": circuits_with_residual,
        "events": nilm_out.get("events", [])[:12],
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


def run_virtual_meter_recommendations(
    df: pd.DataFrame,
    forecast_section: dict[str, Any],
    nilm_section: dict[str, Any],
    anomaly_section: dict[str, Any],
    *,
    building_category: str = "Residential",
    tariff_inr_per_kwh: float = 8.0,
    monthly_budget_inr: float = 4500.0,
    occupants: int = 4,
    area_sqft: float = 1400.0,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build Section 1 recommendations and Section 2 final summary from real live meter model outputs."""
    from universal.optimization import TariffConfig, generate_domain_recommendations

    rate = max(0.0, float(tariff_inr_per_kwh))
    budget = max(0.0, float(monthly_budget_inr))
    occ = max(1, int(occupants))
    area = max(1.0, float(area_sqft))

    latest = df.iloc[-1]
    latest_power_w = float(latest["total_power_w"])
    max_cap_w = max(float(latest.get("maximum_capacity_w") or 4000.0), 1.0)
    span_hours = max(1.0 / 3600.0, (df["ts"].max() - df["ts"].min()).total_seconds() / 3600.0)
    observed_window_kwh = round(
        float(np.mean(df["total_power_w"].astype(float))) / 1000.0 * span_hours,
        4,
    )

    exp_24h_kwh = float(forecast_section.get("predicted_24h_total_kwh", 0.0))
    exp_monthly_kwh = max(float(forecast_section.get("expected_monthly_kwh", exp_24h_kwh * 30.0)), 1e-6)
    exp_monthly_bill = float(forecast_section.get("expected_monthly_bill_inr", round(exp_monthly_kwh * rate, 2)))
    over_budget = budget > 0.0 and exp_monthly_bill > budget

    recommendations: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    # 1. Domain forecast peak/standby recommendations using hourly projection
    hourly_fc = forecast_section.get("hourly_forecast") or forecast_section.get("points") or []
    if hourly_fc:
        hist_hourly = pd.DataFrame(
            {
                "timestamp_utc": df["ts"].dt.floor("h").dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "energy_kwh": (df["total_power_w"].astype(float) / 1000.0).clip(lower=0.0),
            }
        ).groupby("timestamp_utc", as_index=False)["energy_kwh"].mean()
        fc_df = pd.DataFrame(hourly_fc)[["timestamp_utc", "predicted_kwh"]]
        domain_out = generate_domain_recommendations(
            hist_hourly,
            building_id=str(latest.get("meter_id", "VIRTUAL_METER_001")),
            building_category=building_category,
            tariff=TariffConfig(tariff_type="flat", currency="INR", flat_rate_per_kwh=rate),
            forecast_df=fc_df,
        )
        for rec in domain_out.get("recommendations", []):
            daily_kwh = float(rec.get("estimated_daily_saving_kwh", 0.0))
            monthly_kwh = round(min(daily_kwh * 30.0, exp_monthly_kwh * 0.45), 2)
            monthly_inr = round(monthly_kwh * rate, 2)
            red_pct = round((monthly_kwh / exp_monthly_kwh) * 100.0, 2) if monthly_kwh > 0 else 0.0
            prio = (
                "High"
                if (over_budget and monthly_inr > 0.0) or red_pct >= 8.0
                else ("Medium" if monthly_inr > 0.0 or red_pct >= 2.0 else "Low")
            )
            recommendations.append(
                {
                    "title": rec["title"],
                    "source": "domain_optimization_model",
                    "priority": prio,
                    "reason": rec["reason"],
                    "suggested_change": rec["reason"],
                    "recommended_schedule": (
                        f"Avoid concurrent high-wattage loads around predicted peak "
                        f"{forecast_section.get('peak_period', {}).get('timestamp_utc', 'evening peak')}."
                    ),
                    "estimated_monthly_saving_kwh": monthly_kwh,
                    "estimated_monthly_saving_inr": monthly_inr,
                    "consumption_reduction_pct": red_pct,
                }
            )

    # 2. Active high-draw appliance / circuit optimization from real simulator telemetry + NILM share
    active_apps = [
        app for app in (latest.get("appliances") or [])
        if str(app.get("status", "")).upper() == "ON" and float(app.get("power_w", 0.0)) > 0.0
    ]
    active_apps.sort(key=lambda a: float(a.get("power_w", 0.0)), reverse=True)
    for app in active_apps:
        app_w = float(app.get("power_w", 0.0))
        share = (app_w / max(latest_power_w, 1.0)) * 100.0
        if share >= 25.0:
            code = str(app.get("appliance_id") or app.get("name") or "appliance")
            name = str(app.get("name") or code)
            warnings.append(
                {
                    "appliance_type_code": code,
                    "display_name": name,
                    "share_pct": round(share, 1),
                    "estimated_energy_kwh": round((app_w / 1000.0) * span_hours, 4),
                    "peak_power_w": round(app_w, 1),
                    "severity": "High" if share >= 35.0 or latest_power_w > max_cap_w else "Medium",
                    "message": f"{name} currently draws {app_w:.0f} W ({share:.1f}% of live {latest_power_w:.0f} W meter load).",
                }
            )
            # Assume shifting/trimming 1 hour/day of heavy duty cycle when >= 300 W
            if app_w >= 300.0:
                monthly_save = round(min((app_w / 1000.0) * 1.0 * 30.0, exp_monthly_kwh * 0.25), 2)
                monthly_inr = round(monthly_save * rate, 2)
                red_pct = round((monthly_save / exp_monthly_kwh) * 100.0, 2)
                recommendations.append(
                    {
                        "title": f"Optimize {name} Duty Cycle",
                        "source": "live_smart_meter_telemetry",
                        "priority": "High" if (latest_power_w > max_cap_w or over_budget or share >= 40.0) else "Medium",
                        "reason": (
                            f"{name} is drawing {app_w:.0f} W ({share:.1f}% of current live load). "
                            "Reducing active runtime by 1.0 h/day lowers monthly projection directly."
                        ),
                        "suggested_change": f"Trim {name} runtime by 60 min/day or stagger outside peak periods.",
                        "recommended_schedule": "Stagger heavy cycles (1 h/day reduction; avoid overlap > capacity).",
                        "estimated_monthly_saving_kwh": monthly_save,
                        "estimated_monthly_saving_inr": monthly_inr,
                        "consumption_reduction_pct": red_pct,
                    }
                )

    if anomaly_section.get("anomaly_detected"):
        recommendations.append(
            {
                "title": "Investigate Live Load Spike Anomaly",
                "source": "anomaly_detection_model",
                "priority": "High",
                "reason": str(anomaly_section.get("possible_cause") or "Abnormal load spike detected."),
                "suggested_change": "Verify newly switched appliances against expected rated wattage.",
                "recommended_schedule": "Immediate inspection while anomalous draw persists.",
                "estimated_monthly_saving_kwh": 0.0,
                "estimated_monthly_saving_inr": 0.0,
                "consumption_reduction_pct": 0.0,
            }
        )

    prio_rank = {"High": 0, "Medium": 1, "Low": 2}
    recommendations.sort(key=lambda r: (prio_rank.get(r["priority"], 3), -r["estimated_monthly_saving_kwh"]))

    total_kwh_sav = round(min(sum(r["estimated_monthly_saving_kwh"] for r in recommendations), exp_monthly_kwh * 0.60), 2)
    total_inr_sav = round(total_kwh_sav * rate, 2)
    total_red_pct = round((total_kwh_sav / exp_monthly_kwh) * 100.0, 2) if total_kwh_sav > 0 else 0.0
    budget_variance = round(exp_monthly_bill - budget, 2) if budget > 0 else 0.0
    budget_status = "over_budget" if over_budget else ("within_budget" if budget > 0 else "no_budget_set")

    if active_apps:
        top_app = active_apps[0]
        top_share = (float(top_app["power_w"]) / max(latest_power_w, 1.0)) * 100.0
        highest_driver = f"{top_app['name']} ({float(top_app['power_w']):.0f} W · {top_share:.1f}%)"
    else:
        highest_driver = f"Peak forecast load {forecast_section.get('peak_period', {}).get('predicted_kwh', 0.0):.2f} kWh"

    rec_payload = {
        "recommendations": recommendations,
        "high_consumption_warnings": warnings,
        "potential_monthly_saving_kwh": total_kwh_sav,
        "potential_monthly_saving_inr": total_inr_sav,
        "potential_reduction_pct": total_red_pct,
        "budget_status": budget_status,
        "budget_variance_inr": budget_variance,
        "per_occupant_daily_kwh": round(exp_24h_kwh / occ, 2),
        "per_sqft_monthly_kwh": round(exp_monthly_kwh / area, 3),
        "highest_consuming_segment": highest_driver,
        "disclaimer": (
            "Savings figures are hypothetical estimates computed from your live Virtual Smart Meter telemetry, "
            "cold-start/XGBoost forecasts, and active appliance load under your configured flat tariff — not measured utility guarantees."
        ),
    }

    summary_payload = {
        "total_historical_kwh": observed_window_kwh,
        "analysis_span_days": round(max(span_hours / 24.0, 0.01), 2),
        "next_24h_forecast_kwh": exp_24h_kwh,
        "next_7d_forecast_kwh": None,
        "highest_consuming_segment": highest_driver,
        "estimated_monthly_bill_inr": exp_monthly_bill,
        "monthly_budget_inr": budget,
        "budget_status": budget_status,
        "budget_variance_inr": budget_variance,
        "potential_monthly_saving_kwh": total_kwh_sav,
        "potential_monthly_saving_inr": total_inr_sav,
        "potential_reduction_pct": total_red_pct,
        "efficiency_insights": [
            f"Live meter load is {latest_power_w:.0f} W ({latest_power_w / 1000.0:.2f} kW) across {len(df)} buffered readings.",
            f"Projected daily consumption is {exp_24h_kwh:.2f} kWh ({exp_24h_kwh / occ:.2f} kWh/occupant/day); trend is {forecast_section.get('trend', 'steady')}.",
            (
                f"Estimated monthly bill (₹{exp_monthly_bill:,.2f}) exceeds your ₹{budget:,.2f} budget by ₹{budget_variance:,.2f}."
                if budget_status == "over_budget"
                else f"Estimated monthly bill at ₹{rate:.2f}/kWh is ₹{exp_monthly_bill:,.2f}."
            ),
        ],
    }
    return rec_payload, summary_payload


def analyze_virtual_meter_step(
    readings: list[dict[str, Any]],
    *,
    step: Literal["forecasting", "nilm", "anomaly"],
    building_category: str = "Residential",
    min_window: int = MIN_LIVE_WINDOW_READINGS,
    tariff_inr_per_kwh: float = 8.0,
    monthly_budget_inr: float = 4500.0,
    occupants: int = 4,
    area_sqft: float = 1400.0,
) -> dict[str, Any]:
    """Run a single stage of the sequential live AI pipeline with minimum window validation."""
    df = _prepare_virtual_meter_dataframe(readings)
    if len(df) < min_window:
        raise ValueError(
            f"Minimum window of {min_window} live readings required before running {step} "
            f"(received {len(df)})."
        )

    if step == "forecasting":
        step_result = run_virtual_meter_forecasting(
            df,
            building_category=building_category,
            tariff_inr_per_kwh=tariff_inr_per_kwh,
        )
    elif step == "nilm":
        step_result = run_virtual_meter_nilm(df, building_category=building_category)
    elif step == "anomaly":
        step_result = run_virtual_meter_anomaly(df)
        fc_ctx = run_virtual_meter_forecasting(
            df,
            building_category=building_category,
            tariff_inr_per_kwh=tariff_inr_per_kwh,
        )
        nilm_ctx = run_virtual_meter_nilm(df, building_category=building_category)
        rec_payload, summary_payload = run_virtual_meter_recommendations(
            df,
            fc_ctx,
            nilm_ctx,
            step_result,
            building_category=building_category,
            tariff_inr_per_kwh=tariff_inr_per_kwh,
            monthly_budget_inr=monthly_budget_inr,
            occupants=occupants,
            area_sqft=area_sqft,
        )
        step_result["recommendation_result"] = rec_payload
        step_result["summary"] = summary_payload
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
    tariff_inr_per_kwh: float = 8.0,
    monthly_budget_inr: float = 4500.0,
    occupants: int = 4,
    area_sqft: float = 1400.0,
) -> dict[str, Any]:
    """Run all three existing AI models + recommendations on incoming `virtual_smart_meter` readings."""
    df = _prepare_virtual_meter_dataframe(readings)
    forecast_section = run_virtual_meter_forecasting(
        df,
        building_category=building_category,
        tariff_inr_per_kwh=tariff_inr_per_kwh,
    )
    nilm_section = run_virtual_meter_nilm(df, building_category=building_category)
    anomaly_section = run_virtual_meter_anomaly(df)
    rec_payload, summary_payload = run_virtual_meter_recommendations(
        df,
        forecast_section,
        nilm_section,
        anomaly_section,
        building_category=building_category,
        tariff_inr_per_kwh=tariff_inr_per_kwh,
        monthly_budget_inr=monthly_budget_inr,
        occupants=occupants,
        area_sqft=area_sqft,
    )

    return {
        "analyzed_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source": "virtual_smart_meter",
        "readings_count": int(len(df)),
        "forecasting": forecast_section,
        "nilm": nilm_section,
        "anomaly_detection": anomaly_section,
        "recommendation_result": rec_payload,
        "summary": summary_payload,
    }
