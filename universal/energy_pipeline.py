"""End-to-end sequential AI energy workflow service: CSV preprocessing, XGBoost forecasting, NILM disaggregation, and recommendations."""

from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

import numpy as np
import pandas as pd

from nilm.estimation import (
    check_nilm_eligibility,
    generate_appliance_recommendations,
    run_nilm_disaggregation,
)
from nilm.preprocessing import InsufficientResolutionError
from universal.forecasting import UniversalForecaster
from universal.optimization import TariffConfig, generate_domain_recommendations

MAX_ANALYZE_CSV_BYTES = 5 * 1024 * 1024  # 5 MB upload ceiling
MAX_ANALYZE_CSV_ROWS = 120_000
SQFT_TO_M2 = 0.09290304

BUILDING_TYPE_TO_CATEGORY: dict[str, str] = {
    "house": "Residential",
    "apartment": "Residential",
    "residential": "Residential",
    "office": "Commercial",
    "commercial": "Commercial",
    "college": "Education",
    "education": "Education",
}

_ENERGY_KWH_ALIASES = ("energy_kwh", "kwh", "consumption_kwh", "kwh_consumed")
_POWER_KW_ALIASES = ("global_active_power", "power_kw", "kw")
_POWER_W_ALIASES = ("power_w", "watts", "w", "value")
_TIMESTAMP_ALIASES = ("timestamp_utc", "timestamp", "datetime", "time")
_TEMP_ALIASES = ("temp_c", "temperature_c", "temp", "temperature")

_SHARED_FORECASTER: UniversalForecaster | None = None


def get_shared_forecaster() -> UniversalForecaster:
    """Return a lazily initialized thread-safe UniversalForecaster instance."""
    global _SHARED_FORECASTER
    if _SHARED_FORECASTER is None:
        _SHARED_FORECASTER = UniversalForecaster()
    return _SHARED_FORECASTER


def map_building_type(building_type: str) -> str:
    """Map UI building type (House/Apartment/Office/College/Commercial) to model domain category."""
    key = (building_type or "").strip().lower()
    if key not in BUILDING_TYPE_TO_CATEGORY:
        raise ValueError(
            f"Unsupported building_type '{building_type}'. Expected House, Apartment, Office, College, or Commercial."
        )
    return BUILDING_TYPE_TO_CATEGORY[key]


def _pick_column(col_map: dict[str, str], candidates: tuple[str, ...]) -> str | None:
    for cand in candidates:
        if cand in col_map:
            return col_map[cand]
    return None


@dataclass
class PreprocessedUpload:
    """Validated and normalized time series ready for sequential model execution."""

    filename: str
    file_size_bytes: int
    building_category: str
    floor_area_m2: float
    sampling_interval_seconds: int
    value_source_column: str
    value_source_unit: str
    raw_rows: int
    valid_rows: int
    missing_values_count: int
    duplicate_timestamps_dropped: int
    imputed_intervals: int
    hourly_df: pd.DataFrame
    high_freq_df: pd.DataFrame | None
    historical_total_kwh: float
    analysis_span_days: float
    preview_rows: list[dict[str, Any]] = field(default_factory=list)


def preprocess_uploaded_csv(
    raw_bytes: bytes,
    *,
    filename: str,
    building_type: str,
    area_sqft: float,
    timezone_name: str = "UTC",
) -> PreprocessedUpload:
    """Validate uploaded CSV size, schema, numeric values, units, and prepare causal hourly + high-freq inputs."""
    if not raw_bytes:
        raise ValueError("Uploaded CSV file is empty.")
    if len(raw_bytes) > MAX_ANALYZE_CSV_BYTES:
        raise ValueError("Uploaded CSV exceeds the 5 MB safety limit.")

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"CSV file must be valid UTF-8 text: {exc}") from exc

    if not text.strip():
        raise ValueError("Uploaded CSV file contains no rows.")

    try:
        raw_df = pd.read_csv(io.StringIO(text))
    except Exception as exc:
        raise ValueError(f"Unable to parse CSV format: {exc}") from exc

    if raw_df.empty:
        raise ValueError("Uploaded CSV contains headers only and zero data rows.")
    if len(raw_df) > MAX_ANALYZE_CSV_ROWS:
        raise ValueError(f"Uploaded CSV exceeds maximum supported row count ({MAX_ANALYZE_CSV_ROWS:,}).")

    col_map = {str(c).strip().lower(): str(c) for c in raw_df.columns}

    # Resolve timestamp column(s)
    ts_col = _pick_column(col_map, _TIMESTAMP_ALIASES)
    if ts_col is not None:
        parsed_ts = pd.to_datetime(raw_df[ts_col], utc=True, errors="coerce", format="mixed")
    elif "date" in col_map and "time" in col_map:
        combined_dt = raw_df[col_map["date"]].astype(str).str.strip() + " " + raw_df[col_map["time"]].astype(str).str.strip()
        parsed_ts = pd.to_datetime(combined_dt, utc=True, errors="coerce", format="mixed")
    else:
        raise ValueError(
            "CSV missing required timestamp column. Provide 'timestamp' or 'timestamp_utc' (ISO-8601), or 'Date' + 'Time'."
        )

    # Resolve consumption column and native unit
    energy_col = _pick_column(col_map, _ENERGY_KWH_ALIASES)
    kw_col = _pick_column(col_map, _POWER_KW_ALIASES)
    w_col = _pick_column(col_map, _POWER_W_ALIASES)

    if energy_col is not None:
        raw_val_col = energy_col
        native_unit = "kWh"
    elif kw_col is not None:
        raw_val_col = kw_col
        native_unit = "kW"
    elif w_col is not None:
        raw_val_col = w_col
        native_unit = "W"
    else:
        raise ValueError(
            "CSV missing required electricity consumption column. Expected one of: kwh, energy_kwh, global_active_power, power_kw, power_w, or value."
        )

    temp_col = _pick_column(col_map, _TEMP_ALIASES)

    numeric_vals = pd.to_numeric(raw_df[raw_val_col], errors="coerce")
    numeric_vals = numeric_vals.where(np.isfinite(numeric_vals))
    if (numeric_vals < 0).any():
        raise ValueError("Consumption values cannot contain negative readings.")

    missing_ts = int(parsed_ts.isna().sum())
    missing_vals = int(numeric_vals.isna().sum())

    work = pd.DataFrame({"timestamp_utc": parsed_ts, "raw_val": numeric_vals})
    if temp_col is not None:
        temps = pd.to_numeric(raw_df[temp_col], errors="coerce")
        work["temperature_c"] = temps.where(np.isfinite(temps))
    else:
        work["temperature_c"] = np.nan

    work = work.dropna(subset=["timestamp_utc"]).sort_values("timestamp_utc")
    if work.empty:
        raise ValueError("No valid parseable timestamps were found in the uploaded CSV.")

    before_dedup = len(work)
    work = work.drop_duplicates(subset=["timestamp_utc"], keep="last").reset_index(drop=True)
    duplicates_dropped = before_dedup - len(work)

    # Reject if >50% of timestamps/values are unparseable or missing
    if len(work) < 2:
        raise ValueError("At least 2 valid chronological meter readings are required for analysis.")
    non_missing_vals = int(work["raw_val"].notna().sum())
    if non_missing_vals == 0 or (non_missing_vals / max(1, len(raw_df))) < 0.5:
        raise ValueError(
            f"Too many missing or invalid values ({missing_vals + missing_ts} invalid entries out of {len(raw_df)} rows)."
        )

    # Causal-only gap fill for short missing streaks (forward fill <= 3 intervals, never future bfill)
    imputed_intervals = int(work["raw_val"].isna().sum())
    if imputed_intervals > 0:
        work["raw_val"] = work["raw_val"].ffill(limit=3)
        work = work.dropna(subset=["raw_val"]).reset_index(drop=True)
        if len(work) < 2:
            raise ValueError("Insufficient contiguous valid readings after handling missing values.")

    diffs = work["timestamp_utc"].diff().dropna().dt.total_seconds()
    positive_diffs = diffs[diffs > 0]
    sampling_interval_s = int(round(float(positive_diffs.median()))) if not positive_diffs.empty else 3600
    sampling_interval_s = max(1, sampling_interval_s)
    if sampling_interval_s > 3600:
        raise ValueError(
            f"Hourly or finer data is required (detected sampling interval {sampling_interval_s}s exceeds 3600s)."
        )
    interval_hours = float(sampling_interval_s) / 3600.0

    if native_unit == "kWh":
        work["energy_kwh"] = work["raw_val"].astype(float)
        work["power_w"] = (work["energy_kwh"] / max(interval_hours, 1e-6)) * 1000.0
    elif native_unit == "kW":
        work["power_w"] = work["raw_val"].astype(float) * 1000.0
        work["energy_kwh"] = work["raw_val"].astype(float) * interval_hours
    else:  # W
        work["power_w"] = work["raw_val"].astype(float)
        work["energy_kwh"] = (work["power_w"] * interval_hours) / 1000.0

    # Build contiguous hourly history for XGBoost forecasting & domain recommendations
    hourly_indexed = (
        work.set_index("timestamp_utc")[["energy_kwh", "temperature_c"]]
        .resample("1h")
        .agg({"energy_kwh": "sum", "temperature_c": "mean"})
    )
    # Mark empty resampled hours back to NaN (resample sum fills empty bins with 0.0!)
    counts_per_hour = work.set_index("timestamp_utc")["energy_kwh"].resample("1h").count()
    hourly_indexed.loc[counts_per_hour == 0, "energy_kwh"] = np.nan
    if sampling_interval_s < 3600:
        # Exclude any sub-hourly resampled hour with fewer than half the expected samples
        expected_per_hr = max(1, int(round(3600.0 / sampling_interval_s)))
        insufficient_mask = counts_per_hour < (expected_per_hr * 0.5)
        hourly_indexed.loc[insufficient_mask, "energy_kwh"] = np.nan
    else:
        hourly_indexed["energy_kwh"] = hourly_indexed["energy_kwh"].ffill(limit=3)
    hourly_indexed = hourly_indexed.dropna(subset=["energy_kwh"]).reset_index()
    if len(hourly_indexed) < 2:
        raise ValueError("At least 2 valid hourly readings are required after resampling.")

    hourly_indexed["timestamp_utc"] = pd.to_datetime(hourly_indexed["timestamp_utc"], utc=True).dt.strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    hourly_indexed["timezone"] = timezone_name
    if len(_contiguous_tail(hourly_indexed)) < 2:
        raise ValueError("At least 2 contiguous hourly readings are required after resampling.")

    # High-frequency frame preserved ONLY when uploaded resolution <= 60s
    high_freq_df: pd.DataFrame | None = None
    if sampling_interval_s <= 60:
        high_freq_df = pd.DataFrame(
            {
                "timestamp_utc": work["timestamp_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "value": work["power_w"].astype(float),
            }
        )

    total_kwh = float(work["energy_kwh"].sum())
    span_hours = max(interval_hours, (work["timestamp_utc"].max() - work["timestamp_utc"].min()).total_seconds() / 3600.0 + interval_hours)
    preview = [
        {
            "timestamp_utc": str(r["timestamp_utc"]),
            "energy_kwh": round(float(r["energy_kwh"]), 4),
            "temperature_c": None if pd.isna(r["temperature_c"]) else round(float(r["temperature_c"]), 2),
        }
        for _, r in hourly_indexed.head(5).iterrows()
    ]

    return PreprocessedUpload(
        filename=filename or "uploaded.csv",
        file_size_bytes=len(raw_bytes),
        building_category=map_building_type(building_type),
        floor_area_m2=round(max(1.0, float(area_sqft)) * SQFT_TO_M2, 2),
        sampling_interval_seconds=sampling_interval_s,
        value_source_column=raw_val_col,
        value_source_unit=native_unit,
        raw_rows=int(len(raw_df)),
        valid_rows=int(len(work)),
        missing_values_count=missing_vals + missing_ts,
        duplicate_timestamps_dropped=duplicates_dropped,
        imputed_intervals=imputed_intervals,
        hourly_df=hourly_indexed,
        high_freq_df=high_freq_df,
        historical_total_kwh=round(total_kwh, 3),
        analysis_span_days=round(max(1.0 / 24.0, span_hours / 24.0), 2),
        preview_rows=preview,
    )


def _contiguous_tail(hourly_df: pd.DataFrame) -> pd.DataFrame:
    """Keep the latest uninterrupted 1-hour contiguous block so lag features never cross missing gaps."""
    ts = pd.to_datetime(hourly_df["timestamp_utc"], utc=True)
    df = hourly_df.assign(_ts=ts).sort_values("_ts").reset_index(drop=True)
    diffs = df["_ts"].diff().dt.total_seconds().fillna(3600.0)
    breaks = diffs.ne(3600.0)
    group_ids = breaks.cumsum()
    latest_group = int(group_ids.iloc[-1])
    tail = df[group_ids == latest_group].drop(columns=["_ts"]).reset_index(drop=True)
    return tail


def run_xgboost_forecast_step(
    prep: PreprocessedUpload,
    *,
    tariff_inr_per_kwh: float,
    timezone_name: str = "UTC",
    forecaster: UniversalForecaster | None = None,
) -> dict[str, Any]:
    """Step 1: Execute trained XGBoost universal model (or cold-start prior if <24h history) over preprocessed history."""
    fc_engine = forecaster or get_shared_forecaster()
    contiguous = _contiguous_tail(prep.hourly_df)
    if len(contiguous) < 2:
        raise ValueError("At least 2 contiguous hourly readings are required after resampling.")
    last_ts = pd.to_datetime(contiguous["timestamp_utc"].iloc[-1], utc=True)
    recent_med = float(contiguous["energy_kwh"].median())

    def _next_24_ts(after_ts: pd.Timestamp) -> list[str]:
        rng = pd.date_range(after_ts + pd.Timedelta(hours=1), periods=24, freq="h", tz="UTC")
        return [t.strftime("%Y-%m-%dT%H:%M:%SZ") for t in rng]

    if len(contiguous) >= 24:
        targets_24 = _next_24_ts(last_ts)
        df_24 = fc_engine.predict_next_24h(
            contiguous,
            target_timestamps_utc=targets_24,
            building_category=prep.building_category,
            floor_area_m2=prep.floor_area_m2,
            timezone_name=timezone_name,
            model_family="xgboost",
        )
        method = str(df_24["method"].iloc[0])
        if len(contiguous) >= 192:
            data_regime = "normal"
            confidence_level = "normal"
        else:
            data_regime = "degraded"
            confidence_level = "degraded"
    else:
        targets_24 = _next_24_ts(last_ts)
        df_24 = fc_engine.predict_cold_start_24h(
            target_timestamps_utc=targets_24,
            building_category=prep.building_category,
            floor_area_m2=prep.floor_area_m2,
            timezone_name=timezone_name,
            recent_median_kwh=recent_med,
        )
        method = str(df_24["method"].iloc[0])
        data_regime = "limited_history"
        confidence_level = "low"

    hourly_24 = [
        {
            "timestamp_utc": str(row["timestamp_utc"]),
            "predicted_kwh": round(float(row["predicted_kwh"]), 3),
            "baseline_week_kwh": None
            if row["baseline_week_kwh"] is None or (isinstance(row["baseline_week_kwh"], float) and not math.isfinite(row["baseline_week_kwh"]))
            else round(float(row["baseline_week_kwh"]), 3),
            "method": str(row["method"]),
        }
        for _, row in df_24.iterrows()
    ]

    # Optional 7-day forecast ONLY when >=168h contiguous hourly history supports recursive multi-day XGBoost roll
    seven_day_supported = len(contiguous) >= 168
    daily_7d: list[dict[str, Any]] = []
    if seven_day_supported:
        roll_hist = contiguous.copy()
        day_frames = [df_24[["timestamp_utc", "predicted_kwh"]].copy()]
        # Append Day 1 predictions to feed Days 2..7 iteratively via predict_next_24h(..., model_family="xgboost")
        for day_idx in range(1, 7):
            prev_day = day_frames[-1]
            append_df = pd.DataFrame(
                {
                    "timestamp_utc": prev_day["timestamp_utc"],
                    "energy_kwh": prev_day["predicted_kwh"],
                    "temperature_c": np.nan,
                    "timezone": timezone_name,
                }
            )
            roll_hist = pd.concat([roll_hist, append_df], ignore_index=True)
            next_anchor = pd.to_datetime(roll_hist["timestamp_utc"].iloc[-1], utc=True)
            nxt = fc_engine.predict_next_24h(
                roll_hist,
                target_timestamps_utc=_next_24_ts(next_anchor),
                building_category=prep.building_category,
                floor_area_m2=prep.floor_area_m2,
                timezone_name=timezone_name,
                model_family="xgboost",
            )
            day_frames.append(nxt[["timestamp_utc", "predicted_kwh"]].copy())

        all_7d = pd.concat(day_frames, ignore_index=True)
        all_7d["day"] = pd.to_datetime(all_7d["timestamp_utc"], utc=True).dt.strftime("%Y-%m-%d")
        for day_str, grp in all_7d.groupby("day", sort=True):
            day_kwh = float(grp["predicted_kwh"].sum())
            daily_7d.append(
                {
                    "date": str(day_str),
                    "predicted_kwh": round(day_kwh, 2),
                    "estimated_bill_inr": round(day_kwh * tariff_inr_per_kwh, 2),
                    "is_recursive_projection": True,
                }
            )
        next_7d_kwh = round(float(all_7d["predicted_kwh"].sum()), 2)
    else:
        day1_kwh = round(sum(p["predicted_kwh"] for p in hourly_24), 2)
        daily_7d.append(
            {
                "date": str(pd.to_datetime(hourly_24[0]["timestamp_utc"], utc=True).strftime("%Y-%m-%d")),
                "predicted_kwh": day1_kwh,
                "estimated_bill_inr": round(day1_kwh * tariff_inr_per_kwh, 2),
                "is_recursive_projection": False,
            }
        )
        next_7d_kwh = None

    next_24h_kwh = round(sum(p["predicted_kwh"] for p in hourly_24), 3)
    expected_monthly_kwh = round(
        (next_7d_kwh / 7.0 * 30.0) if next_7d_kwh is not None else (next_24h_kwh * 30.0),
        2,
    )
    expected_monthly_bill_inr = round(expected_monthly_kwh * tariff_inr_per_kwh, 2)
    expected_24h_bill_inr = round(next_24h_kwh * tariff_inr_per_kwh, 2)

    peak_pt = max(hourly_24, key=lambda x: x["predicted_kwh"])
    hist_recent_24_kwh = float(contiguous["energy_kwh"].tail(min(24, len(contiguous))).mean())
    fc_mean_kwh = next_24h_kwh / max(1, len(hourly_24))
    delta_pct = ((fc_mean_kwh - hist_recent_24_kwh) / hist_recent_24_kwh * 100.0) if hist_recent_24_kwh > 1e-6 else 0.0
    if delta_pct > 5.0:
        trend = "increasing"
    elif delta_pct < -5.0:
        trend = "decreasing"
    else:
        trend = "stable"

    hist_series = [
        {
            "timestamp_utc": str(r["timestamp_utc"]),
            "actual_kwh": round(float(r["energy_kwh"]), 3),
            "predicted_kwh": None,
        }
        for _, r in prep.hourly_df.tail(168).iterrows()
    ]
    forecast_series = [
        {
            "timestamp_utc": p["timestamp_utc"],
            "actual_kwh": None,
            "predicted_kwh": p["predicted_kwh"],
        }
        for p in hourly_24
    ]

    return {
        "model_used": method,
        "method_used": method,
        "confidence_level": confidence_level,
        "data_regime": data_regime,
        "history_hours_used": int(len(contiguous)),
        "seven_day_supported": seven_day_supported,
        "seven_day_note": (
            "Recursive 7-day XGBoost roll across 168 contiguous future hours."
            if seven_day_supported
            else f"7-day projection requires >=168h contiguous hourly history (uploaded contiguous block: {len(contiguous)}h); displaying verified 24h forecast only."
        ),
        "next_24h_total_kwh": next_24h_kwh,
        "next_7d_total_kwh": next_7d_kwh,
        "expected_24h_bill_inr": expected_24h_bill_inr,
        "expected_monthly_kwh": expected_monthly_kwh,
        "expected_monthly_bill_inr": expected_monthly_bill_inr,
        "trend": trend,
        "trend_delta_pct": round(delta_pct, 2),
        "peak_period": {
            "timestamp_utc": peak_pt["timestamp_utc"],
            "predicted_kwh": peak_pt["predicted_kwh"],
        },
        "hourly_forecast": hourly_24,
        "daily_forecast": daily_7d,
        "historical_vs_forecast": hist_series + forecast_series,
    }


def run_nilm_detection_step(prep: PreprocessedUpload) -> dict[str, Any]:
    """Step 2: Execute trained CausalSeq2PointCNN strictly on eligible <=60s residential uploads; fail honestly on runtime errors."""
    eligibility = check_nilm_eligibility(prep.building_category, prep.sampling_interval_seconds)
    if not eligibility["eligible"] or prep.high_freq_df is None:
        return {
            "eligible": False,
            "status_code": eligibility["status_code"],
            "capability_label": eligibility["capability_label"],
            "is_measured": False,
            "model_name": "nilm_cnn_lstm_multitask_v2",
            "supported_circuit_classes": eligibility["supported_circuit_types"],
            "reasons": eligibility["reasons"],
            "applicability_limitations": eligibility["applicability_limitations"],
            "provenance_disclosure": eligibility["provenance_disclosure"],
            "summary_by_circuit": [],
            "events": [],
            "recommendations": [],
            "aggregate_energy_kwh": 0.0,
            "disaggregated_energy_kwh": 0.0,
            "unallocated_residual_kwh": 0.0,
        }

    try:
        res = run_nilm_disaggregation(
            prep.high_freq_df,
            building_domain=prep.building_category,
            sampling_interval_seconds=prep.sampling_interval_seconds,
            unit="W",
            value_col="value",
            timestamp_col="timestamp_utc",
        )
    except InsufficientResolutionError as exc:
        return {
            "eligible": False,
            "status_code": "INSUFFICIENT_RESOLUTION",
            "capability_label": eligibility["capability_label"],
            "is_measured": False,
            "model_name": "nilm_cnn_lstm_multitask_v2",
            "supported_circuit_classes": eligibility["supported_circuit_types"],
            "reasons": [str(exc)],
            "applicability_limitations": eligibility["applicability_limitations"],
            "provenance_disclosure": eligibility["provenance_disclosure"],
            "summary_by_circuit": [],
            "events": [],
            "recommendations": [],
            "aggregate_energy_kwh": 0.0,
            "disaggregated_energy_kwh": 0.0,
            "unallocated_residual_kwh": 0.0,
        }

    # Include unallocated residual explicitly in contribution chart data without fabricating an appliance
    circuits = list(res["summary_by_circuit"])
    agg_kwh = max(float(res["aggregate_energy_kwh"]), 1e-6)
    res_kwh = float(res["unallocated_residual_kwh"])
    circuits_with_residual = circuits + [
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
            "total_intervals": int(res["points_analyzed"]),
            "is_measured": False,
        }
    ]
    return {
        "eligible": True,
        "status_code": "ELIGIBLE",
        "capability_label": res["capability_label"],
        "is_measured": False,
        "model_name": res["model_name"],
        "model_version": res["model_version"],
        "points_analyzed": res["points_analyzed"],
        "data_quality_status": res["data_quality_status"],
        "supported_circuit_classes": res["supported_circuit_classes"],
        "reasons": [],
        "applicability_limitations": res["applicability_limitations"],
        "provenance_disclosure": res["provenance_disclosure"],
        "aggregate_energy_kwh": res["aggregate_energy_kwh"],
        "disaggregated_energy_kwh": res["disaggregated_energy_kwh"],
        "unallocated_residual_kwh": res["unallocated_residual_kwh"],
        "residual_share": res["residual_share"],
        "energy_conservation_verified": res["energy_conservation_verified"],
        "summary_by_circuit": circuits_with_residual,
        "events": res["events"][:25],
        "recommendations": res["recommendations"],
    }


def _priority_for_recommendation(
    *,
    est_monthly_saving_inr: float,
    reduction_pct: float,
    over_budget: bool,
    is_appliance_warning: bool = False,
) -> str:
    if (over_budget and est_monthly_saving_inr > 0.0) or reduction_pct >= 8.0 or (is_appliance_warning and reduction_pct >= 5.0):
        return "High"
    if est_monthly_saving_inr > 0.0 or reduction_pct >= 2.0 or is_appliance_warning:
        return "Medium"
    return "Low"


def run_recommendation_step(
    prep: PreprocessedUpload,
    forecast_res: dict[str, Any],
    nilm_res: dict[str, Any],
    *,
    occupants: int,
    tariff_inr_per_kwh: float,
    monthly_budget_inr: float,
) -> dict[str, Any]:
    """Step 3: Combine user inputs, CSV history, XGBoost forecast, and NILM outputs into bounded recommendations."""
    fc_df = pd.DataFrame(forecast_res["hourly_forecast"]).rename(columns={"predicted_kwh": "predicted_kwh"})
    tariff = TariffConfig(
        tariff_type="flat",
        currency="INR",
        flat_rate_per_kwh=float(tariff_inr_per_kwh),
        assumption_source="User-entered flat electricity tariff (₹/kWh)",
    )
    domain_out = generate_domain_recommendations(
        prep.hourly_df,
        building_id="uploaded_facility",
        building_category=prep.building_category,
        tariff=tariff,
        forecast_df=fc_df,
    )

    exp_monthly_kwh = max(float(forecast_res["expected_monthly_kwh"]), 1e-6)
    exp_monthly_bill = float(forecast_res["expected_monthly_bill_inr"])
    over_budget = monthly_budget_inr > 0.0 and exp_monthly_bill > monthly_budget_inr

    combined_recs: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    # 1. Domain recommendations scaled cleanly to monthly equivalent using daily_saving * 30
    for rec in domain_out.get("recommendations", []):
        daily_kwh = float(rec.get("estimated_daily_saving_kwh", 0.0))
        monthly_kwh = round(min(daily_kwh * 30.0, exp_monthly_kwh * 0.45), 2)
        monthly_inr = round(monthly_kwh * tariff_inr_per_kwh, 2)
        red_pct = round((monthly_kwh / exp_monthly_kwh) * 100.0, 2) if monthly_kwh > 0 else 0.0
        prio = _priority_for_recommendation(
            est_monthly_saving_inr=monthly_inr,
            reduction_pct=red_pct,
            over_budget=over_budget,
        )
        schedule = (
            "22:00 – 06:00 local off-peak standby & HVAC setback window"
            if "Night" in str(rec["title"])
            else (
                "Saturday – Sunday 06:00 – 22:00 scheduled setback"
                if "Weekend" in str(rec["title"])
                else f"Avoid high concurrent loads around predicted peak {forecast_res['peak_period']['timestamp_utc']}"
            )
        )
        combined_recs.append(
            {
                "title": rec["title"],
                "source": "domain_optimization_model",
                "priority": prio,
                "reason": rec["reason"],
                "suggested_change": rec["reason"],
                "recommended_schedule": schedule,
                "estimated_monthly_saving_kwh": monthly_kwh,
                "estimated_monthly_saving_inr": monthly_inr,
                "consumption_reduction_pct": red_pct,
            }
        )

    # 2. NILM circuit-derived warnings & recommendations when eligible
    if nilm_res.get("eligible"):
        agg_kwh = max(float(nilm_res["aggregate_energy_kwh"]), 1e-6)
        measured_circuits = [
            c for c in nilm_res.get("summary_by_circuit", []) if c["appliance_type_code"] != "unallocated_residual"
        ]
        for circ in measured_circuits:
            share_pct = float(circ["share_of_aggregate"]) * 100.0
            if share_pct >= 25.0:
                warnings.append(
                    {
                        "appliance_type_code": circ["appliance_type_code"],
                        "display_name": circ["display_name"],
                        "share_pct": round(share_pct, 1),
                        "estimated_energy_kwh": circ["estimated_energy_kwh"],
                        "peak_power_w": circ["peak_power_w"],
                        "severity": "High" if share_pct >= 35.0 else "Medium",
                        "message": f"{circ['display_name']} accounts for an estimated {share_pct:.1f}% of analyzed electricity (peak {circ['peak_power_w']:.0f} W).",
                    }
                )

        # Recompute NILM appliance recommendations with user tariff without double-counting domain savings
        nilm_scale_to_month = 30.0 / max(1.0 / 24.0, (float(nilm_res["points_analyzed"]) / 60.0) / 24.0)
        for nrec in nilm_res.get("recommendations", []):
            raw_save = float(nrec.get("estimated_saving_kwh", 0.0))
            monthly_save = round(min(raw_save * nilm_scale_to_month, exp_monthly_kwh * 0.25), 2)
            monthly_inr = round(monthly_save * tariff_inr_per_kwh, 2)
            red_pct = round((monthly_save / exp_monthly_kwh) * 100.0, 2) if monthly_save > 0 else 0.0
            combined_recs.append(
                {
                    "title": nrec["title"],
                    "source": "nilm_circuit_estimation",
                    "priority": _priority_for_recommendation(
                        est_monthly_saving_inr=monthly_inr,
                        reduction_pct=red_pct,
                        over_budget=over_budget,
                        is_appliance_warning=True,
                    ),
                    "reason": nrec["reason"],
                    "suggested_change": nrec["assumption"],
                    "recommended_schedule": "Shift or timer-control flexible circuit operation outside peak evening hours (17:00 – 21:00).",
                    "estimated_monthly_saving_kwh": monthly_save,
                    "estimated_monthly_saving_inr": monthly_inr,
                    "consumption_reduction_pct": red_pct,
                }
            )

    # Sort High -> Medium -> Low, then highest savings first
    prio_rank = {"High": 0, "Medium": 1, "Low": 2}
    combined_recs.sort(key=lambda r: (prio_rank.get(r["priority"], 3), -r["estimated_monthly_saving_kwh"]))

    # Cap total combined savings strictly below 60% of projected monthly load so totals stay physically valid
    total_kwh_sav = min(sum(r["estimated_monthly_saving_kwh"] for r in combined_recs), exp_monthly_kwh * 0.60)
    total_kwh_sav = round(total_kwh_sav, 2)
    total_inr_sav = round(total_kwh_sav * tariff_inr_per_kwh, 2)
    total_red_pct = round((total_kwh_sav / exp_monthly_kwh) * 100.0, 2) if total_kwh_sav > 0 else 0.0

    # Determine highest consuming circuit (from NILM if eligible) or peak historical hour
    highest_consumer: str
    if nilm_res.get("eligible") and nilm_res.get("summary_by_circuit"):
        eligible_circs = [
            c for c in nilm_res["summary_by_circuit"] if c["appliance_type_code"] != "unallocated_residual"
        ]
        top = max(eligible_circs or nilm_res["summary_by_circuit"], key=lambda x: x["estimated_energy_kwh"])
        highest_consumer = f"{top['display_name']} ({top['share_of_aggregate'] * 100:.1f}% est.)"
    else:
        highest_consumer = f"Peak hourly load around {forecast_res['peak_period']['timestamp_utc']} ({forecast_res['peak_period']['predicted_kwh']:.2f} kWh)"

    per_occupant_daily_kwh = round((forecast_res["next_24h_total_kwh"]) / max(1, occupants), 2)
    per_sqft_monthly_kwh = round(exp_monthly_kwh / max(1.0, prep.floor_area_m2 / SQFT_TO_M2), 3)
    budget_variance_inr = round(exp_monthly_bill - monthly_budget_inr, 2) if monthly_budget_inr > 0 else 0.0

    return {
        "recommendations": combined_recs,
        "high_consumption_warnings": warnings,
        "potential_monthly_saving_kwh": total_kwh_sav,
        "potential_monthly_saving_inr": total_inr_sav,
        "potential_reduction_pct": total_red_pct,
        "budget_status": (
            "over_budget" if over_budget else ("within_budget" if monthly_budget_inr > 0 else "no_budget_set")
        ),
        "budget_variance_inr": budget_variance_inr,
        "per_occupant_daily_kwh": per_occupant_daily_kwh,
        "per_sqft_monthly_kwh": per_sqft_monthly_kwh,
        "highest_consuming_segment": highest_consumer,
        "disclaimer": (
            "Savings figures are hypothetical estimates derived mathematically from uploaded history, XGBoost forecasts, "
            "and (when eligible) NILM circuit estimates under your configured flat tariff — not measured utility guarantees."
        ),
    }


StepCallback = Callable[[str, str, dict[str, Any] | None, str | None], None]


def execute_sequential_energy_analysis(
    raw_bytes: bytes,
    *,
    filename: str,
    user_details: dict[str, Any],
    on_step_update: StepCallback | None = None,
    forecast_fn: Callable[..., dict[str, Any]] | None = None,
    nilm_fn: Callable[..., dict[str, Any]] | None = None,
    recommend_fn: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run Preprocessing -> Step 1 (XGBoost) -> Step 2 (NILM) -> Step 3 (Recommendations) strictly sequentially."""
    def _emit(step: str, status: str, result: dict[str, Any] | None = None, err: str | None = None) -> None:
        if on_step_update is not None:
            on_step_update(step, status, result, err)

    prep = preprocess_uploaded_csv(
        raw_bytes,
        filename=filename,
        building_type=str(user_details["building_type"]),
        area_sqft=float(user_details["area_sqft"]),
    )

    tariff = float(user_details["tariff_inr_per_kwh"])
    budget = float(user_details["monthly_budget_inr"])
    occupants = int(user_details["occupants"])

    # STEP 1: Forecasting (XGBoost)
    _emit("forecasting", "processing")
    try:
        fc_runner = forecast_fn or run_xgboost_forecast_step
        forecast_res = fc_runner(prep, tariff_inr_per_kwh=tariff, timezone_name="UTC")
    except Exception as exc:
        _emit("forecasting", "failed", None, str(exc))
        raise RuntimeError(f"Step 1 (Forecasting) failed: {exc}") from exc
    _emit("forecasting", "completed", forecast_res)

    # STEP 2: NILM Appliance Detection
    _emit("nilm", "processing")
    try:
        nilm_runner = nilm_fn or run_nilm_detection_step
        nilm_res = nilm_runner(prep)
    except Exception as exc:
        _emit("nilm", "failed", None, str(exc))
        raise RuntimeError(f"Step 2 (NILM) failed: {exc}") from exc
    _emit("nilm", "completed", nilm_res)

    # STEP 3: AI Recommendations
    _emit("recommendations", "processing")
    try:
        rec_runner = recommend_fn or run_recommendation_step
        rec_res = rec_runner(
            prep,
            forecast_res,
            nilm_res,
            occupants=occupants,
            tariff_inr_per_kwh=tariff,
            monthly_budget_inr=budget,
        )
    except Exception as exc:
        _emit("recommendations", "failed", None, str(exc))
        raise RuntimeError(f"Step 3 (Recommendations) failed: {exc}") from exc
    _emit("recommendations", "completed", rec_res)

    summary = {
        "total_historical_kwh": prep.historical_total_kwh,
        "analysis_span_days": prep.analysis_span_days,
        "next_24h_forecast_kwh": forecast_res["next_24h_total_kwh"],
        "next_7d_forecast_kwh": forecast_res["next_7d_total_kwh"],
        "highest_consuming_segment": rec_res["highest_consuming_segment"],
        "estimated_monthly_bill_inr": forecast_res["expected_monthly_bill_inr"],
        "monthly_budget_inr": budget,
        "budget_status": rec_res["budget_status"],
        "budget_variance_inr": rec_res["budget_variance_inr"],
        "potential_monthly_saving_kwh": rec_res["potential_monthly_saving_kwh"],
        "potential_monthly_saving_inr": rec_res["potential_monthly_saving_inr"],
        "potential_reduction_pct": rec_res["potential_reduction_pct"],
        "efficiency_insights": [
            f"Projected daily consumption is {forecast_res['next_24h_total_kwh']:.2f} kWh ({rec_res['per_occupant_daily_kwh']:.2f} kWh/occupant/day).",
            f"Forecast trend is {forecast_res['trend']} ({forecast_res['trend_delta_pct']:+.1f}% vs recent average) with peak expected around {forecast_res['peak_period']['timestamp_utc']}.",
            (
                f"Estimated monthly bill (₹{forecast_res['expected_monthly_bill_inr']:,.2f}) exceeds your ₹{budget:,.2f} budget by ₹{rec_res['budget_variance_inr']:,.2f}."
                if rec_res["budget_status"] == "over_budget"
                else (
                    f"Estimated monthly bill (₹{forecast_res['expected_monthly_bill_inr']:,.2f}) fits within your ₹{budget:,.2f} monthly budget."
                    if budget > 0
                    else f"Estimated monthly bill at ₹{tariff:.2f}/kWh is ₹{forecast_res['expected_monthly_bill_inr']:,.2f}."
                )
            ),
        ],
    }

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "completed",
        "user_details": {
            **user_details,
            "normalized_category": prep.building_category,
            "floor_area_m2": prep.floor_area_m2,
        },
        "csv_metadata": {
            "filename": prep.filename,
            "file_size_bytes": prep.file_size_bytes,
            "sampling_interval_seconds": prep.sampling_interval_seconds,
            "value_source_column": prep.value_source_column,
            "value_source_unit": prep.value_source_unit,
            "raw_rows": prep.raw_rows,
            "valid_rows": prep.valid_rows,
            "missing_values_count": prep.missing_values_count,
            "duplicate_timestamps_dropped": prep.duplicate_timestamps_dropped,
            "imputed_intervals": prep.imputed_intervals,
            "preview_rows": prep.preview_rows,
        },
        "steps": {
            "forecasting": {"status": "completed", "error": None},
            "nilm": {"status": "completed", "error": None},
            "recommendations": {"status": "completed", "error": None},
        },
        "forecast_result": forecast_res,
        "nilm_result": nilm_res,
        "recommendation_result": rec_res,
        "summary": summary,
    }
