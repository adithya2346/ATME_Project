"""Explainable energy optimization recommendation engine for ENERGIX AI.

This module is independent of FastAPI and reads Member 1's CSV outputs
(``data/clean.csv`` and ``data/forecast.csv``) in read-only mode.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pandas as pd

from recommend import config
from recommend.savings import calculate_co2_reduction_kg, estimate_savings

REQUIRED_CLEAN_COLUMNS: set[str] = {"timestamp", "building_id", "kwh", "temp_c"}
REQUIRED_FORECAST_COLUMNS: set[str] = {
    "timestamp",
    "building_id",
    "actual_kwh",
    "predicted_kwh",
}


class RecommendationDataError(ValueError):
    """Raised when an input CSV exists but is malformed or fails validation."""


def _build_recommendation(
    title: str,
    reason: str,
    excess_kwh: float,
    capture_factor: float,
    tariff_inr_per_kwh: float,
    is_load_shift_only: bool = False,
) -> dict[str, Any]:
    """Construct a recommendation dictionary matching the shared contract."""
    kwh, inr = estimate_savings(
        excess_kwh=excess_kwh,
        capture_factor=capture_factor,
        tariff_inr_per_kwh=tariff_inr_per_kwh,
        is_load_shift_only=is_load_shift_only,
    )
    return {
        "title": title,
        "reason": reason,
        "saving_kwh": kwh,
        "saving_inr": inr,
    }


def _load_csv_validated(
    csv_path: Path,
    required_columns: set[str],
    numeric_columns: tuple[str, ...],
    nullable_numeric_columns: tuple[str, ...] = (),
) -> pd.DataFrame | None:
    """Load and validate a CSV file. Returns None if the file does not exist."""
    if not csv_path.exists():
        return None

    try:
        df = pd.read_csv(csv_path)
    except pd.errors.EmptyDataError as exc:
        raise RecommendationDataError(f"CSV file '{csv_path}' is empty.") from exc
    except (OSError, pd.errors.ParserError, UnicodeDecodeError) as exc:
        raise RecommendationDataError(f"Failed to parse CSV '{csv_path}': {exc}") from exc

    missing = sorted(required_columns - set(df.columns))
    if missing:
        raise RecommendationDataError(
            f"CSV '{csv_path}' is missing required columns: {', '.join(missing)}"
        )

    if df.empty:
        return df

    df = df.copy()
    df["building_id"] = df["building_id"].astype(str).str.strip()
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    if df["timestamp"].isna().any():
        raise RecommendationDataError(f"CSV '{csv_path}' contains invalid timestamp values.")

    for col in numeric_columns:
        try:
            series = pd.to_numeric(df[col], errors="raise")
        except (ValueError, TypeError) as exc:
            raise RecommendationDataError(
                f"CSV '{csv_path}' contains non-numeric values in '{col}'."
            ) from exc
        if series.isna().any() or not series.map(math.isfinite).all():
            raise RecommendationDataError(
                f"CSV '{csv_path}' contains missing or non-finite values in '{col}'."
            )
        df[col] = series.astype(float)

    for col in nullable_numeric_columns:
        try:
            series = pd.to_numeric(df[col], errors="raise")
        except (ValueError, TypeError) as exc:
            raise RecommendationDataError(
                f"CSV '{csv_path}' contains non-numeric values in '{col}'."
            ) from exc
        non_null = series.dropna()
        if not non_null.empty and not non_null.map(math.isfinite).all():
            raise RecommendationDataError(
                f"CSV '{csv_path}' contains non-finite values in '{col}'."
            )
        df[col] = series.astype(float)

    return df


def _is_dst_fallback_artifact(ordered_df: pd.DataFrame, pos: int) -> bool:
    """Detect US DST fallback hour aggregation artifact (1st Sunday of Nov at 02:00 ~2x neighbors)."""
    ts = ordered_df.loc[pos, "timestamp"]
    if not (ts.month == 11 and ts.day <= 7 and ts.dayofweek == 6 and ts.hour == 2):
        return False
    if pos <= 0 or pos >= len(ordered_df) - 1:
        return False
    prev_ts = ordered_df.loc[pos - 1, "timestamp"]
    next_ts = ordered_df.loc[pos + 1, "timestamp"]
    if (ts - prev_ts) != pd.Timedelta(hours=1) or (next_ts - ts) != pd.Timedelta(hours=1):
        return False
    prev_val = float(ordered_df.loc[pos - 1, "kwh"])
    next_val = float(ordered_df.loc[pos + 1, "kwh"])
    cur_val = float(ordered_df.loc[pos, "kwh"])
    neighbor_avg = 0.5 * (prev_val + next_val)
    return neighbor_avg > 0.0 and cur_val >= 1.6 * neighbor_avg


def _rule_night_time_waste(
    clean_df: pd.DataFrame,
    tariff: float,
    excluded_timestamps: set[pd.Timestamp] | None = None,
) -> dict[str, Any] | None:
    """Rule 1: Detect elevated night-time base load compared to daytime baseline."""
    if clean_df.empty:
        return None

    hours = clean_df["timestamp"].dt.hour
    is_night = (hours >= config.NIGHT_HOURS_START) | (hours <= config.NIGHT_HOURS_END)
    night_df = clean_df[is_night]
    if excluded_timestamps:
        night_df = night_df[~night_df["timestamp"].isin(excluded_timestamps)]
    day_df = clean_df[~is_night]

    if night_df.empty:
        return None

    baseline_kwh = float(day_df["kwh"].median()) if not day_df.empty else float(clean_df["kwh"].median())
    if baseline_kwh <= 0.0:
        return None

    night_avg_kwh = float(night_df["kwh"].mean())
    threshold_kwh = baseline_kwh * config.NIGHT_BASELINE_RATIO_THRESHOLD
    if night_avg_kwh <= threshold_kwh:
        return None

    target_night_kwh = baseline_kwh * config.NIGHT_TARGET_RATIO
    excess_per_record = max(0.0, night_avg_kwh - target_night_kwh)
    excess_total_kwh = min(excess_per_record * len(night_df), float(night_df["kwh"].sum()))

    start_str = clean_df["timestamp"].min().strftime("%Y-%m-%d")
    end_str = clean_df["timestamp"].max().strftime("%Y-%m-%d")
    days_span = max(
        1.0,
        (clean_df["timestamp"].max() - clean_df["timestamp"].min()).total_seconds() / 86400.0 + (1.0 / 24.0),
    )
    est_total_kwh = excess_total_kwh * config.NIGHT_SAVING_CAPTURE_FACTOR
    est_daily_kwh = est_total_kwh / days_span
    est_monthly_kwh = est_daily_kwh * 30.0
    est_co2_kg = calculate_co2_reduction_kg(est_total_kwh)

    reason = (
        f"Average night-time consumption ({night_avg_kwh:.2f} kWh during "
        f"{config.NIGHT_HOURS_START:02d}:00-{config.NIGHT_HOURS_END:02d}:59) exceeds "
        f"{config.NIGHT_BASELINE_RATIO_THRESHOLD:.0%} of the daytime median baseline "
        f"({baseline_kwh:.2f} kWh) over {days_span:.0f} historical days ({start_str} to {end_str}). "
        f"Hypothetical illustrative estimate ({config.NIGHT_SAVING_CAPTURE_FACTOR:.0%} capture, "
        f"INR {tariff:.2f}/kWh, {config.CO2_EMISSION_FACTOR_KG_PER_KWH:.2f} kg CO2/kWh): "
        f"~{est_daily_kwh:.1f} kWh/day, ~{est_monthly_kwh:.1f} kWh/month, "
        f"~{est_co2_kg:.1f} kg CO2 avoided over historical period (not measured or guaranteed savings). "
        "Check HVAC setbacks, lighting schedules, and idle equipment."
    )
    return _build_recommendation(
        title="Reduce Night-Time Base Load",
        reason=reason,
        excess_kwh=excess_total_kwh,
        capture_factor=config.NIGHT_SAVING_CAPTURE_FACTOR,
        tariff_inr_per_kwh=tariff,
    )


def _rule_predicted_peak_demand(
    forecast_df: pd.DataFrame,
    clean_df: pd.DataFrame,
    tariff: float,
    forecast_origin: pd.Timestamp | None = None,
) -> dict[str, Any] | None:
    """Rule 2: Identify high predicted demand periods in the future forecast horizon."""
    if forecast_df.empty:
        return None

    if forecast_origin is not None:
        future_df = forecast_df[forecast_df["timestamp"] > forecast_origin]
    elif "actual_kwh" in forecast_df.columns:
        future_df = forecast_df[forecast_df["actual_kwh"].isna()]
    else:
        future_df = forecast_df

    if future_df.empty:
        return None

    if not clean_df.empty and float(clean_df["kwh"].median()) > 0.0:
        baseline_kwh = float(clean_df["kwh"].median())
        peak_threshold = baseline_kwh * config.PEAK_DEMAND_RATIO_THRESHOLD
    else:
        peak_threshold = config.DEFAULT_PEAK_KWH_THRESHOLD

    peak_rows = future_df[future_df["predicted_kwh"] > peak_threshold]
    if peak_rows.empty:
        return None

    excess_total = float((peak_rows["predicted_kwh"] - peak_threshold).sum())

    max_peak = float(peak_rows["predicted_kwh"].max())
    peak_times = [ts.strftime("%Y-%m-%d %H:%M") for ts in peak_rows["timestamp"].head(3)]
    times_preview = ", ".join(peak_times)
    if len(peak_rows) > 3:
        times_preview += f" (+{len(peak_rows) - 3} more)"

    reason = (
        f"Forecast predicts {len(peak_rows)} high-demand period(s) exceeding "
        f"{peak_threshold:.2f} kWh (up to {max_peak:.2f} kWh around {times_preview}). "
        "Shift non-essential loads such as water pumping, EV charging, or batch equipment "
        "to off-peak hours where operationally appropriate; load shifting reduces peak demand "
        "without assuming guaranteed net kWh reduction."
    )
    return _build_recommendation(
        title="Shift Non-Essential Loads During Predicted Peak Demand",
        reason=reason,
        excess_kwh=excess_total,
        capture_factor=config.PEAK_LOAD_SHIFT_SAVING_FACTOR,
        tariff_inr_per_kwh=tariff,
        is_load_shift_only=True,
    )


def _rule_weekend_waste(
    clean_df: pd.DataFrame,
    tariff: float,
    excluded_timestamps: set[pd.Timestamp] | None = None,
) -> dict[str, Any] | None:
    """Rule 3: Compare weekend vs. weekday consumption to detect off-day waste."""
    if clean_df.empty:
        return None

    is_weekend = clean_df["timestamp"].dt.day_of_week >= 5
    weekend_df = clean_df[is_weekend]
    weekday_df = clean_df[~is_weekend]

    if weekend_df.empty or weekday_df.empty:
        return None

    weekday_avg = float(weekday_df["kwh"].mean())
    if weekday_avg <= 0.0:
        return None

    weekend_avg = float(weekend_df["kwh"].mean())
    if weekend_avg <= weekday_avg * config.WEEKEND_TO_WEEKDAY_RATIO_THRESHOLD:
        return None

    target_weekend_kwh = weekday_avg * config.WEEKEND_TARGET_RATIO
    excess_per_record = max(0.0, weekend_avg - target_weekend_kwh)
    # Exclude night hours and any detected spike timestamps to avoid double-counting.
    weekend_hours = weekend_df["timestamp"].dt.hour
    weekend_day_df = weekend_df[
        ~((weekend_hours >= config.NIGHT_HOURS_START) | (weekend_hours <= config.NIGHT_HOURS_END))
    ]
    if excluded_timestamps:
        weekend_day_df = weekend_day_df[~weekend_day_df["timestamp"].isin(excluded_timestamps)]
    weekend_day_count = len(weekend_day_df)
    if weekend_day_count == 0:
        return None
    excess_total_kwh = min(excess_per_record * weekend_day_count, float(weekend_day_df["kwh"].sum()))

    start_str = clean_df["timestamp"].min().strftime("%Y-%m-%d")
    end_str = clean_df["timestamp"].max().strftime("%Y-%m-%d")
    days_span = max(
        1.0,
        (clean_df["timestamp"].max() - clean_df["timestamp"].min()).total_seconds() / 86400.0 + (1.0 / 24.0),
    )
    est_total_kwh = excess_total_kwh * config.WEEKEND_SAVING_CAPTURE_FACTOR
    est_daily_kwh = est_total_kwh / days_span
    est_monthly_kwh = est_daily_kwh * 30.0
    est_co2_kg = calculate_co2_reduction_kg(est_total_kwh)
    ratio_pct = (weekend_avg / weekday_avg) * 100.0
    reason = (
        f"Weekend average consumption ({weekend_avg:.2f} kWh) is {ratio_pct:.1f}% of "
        f"weekday average ({weekday_avg:.2f} kWh), exceeding the "
        f"{config.WEEKEND_TO_WEEKDAY_RATIO_THRESHOLD:.0%} threshold over {days_span:.0f} historical days "
        f"({start_str} to {end_str}). Hypothetical illustrative estimate "
        f"({config.WEEKEND_SAVING_CAPTURE_FACTOR:.0%} capture, INR {tariff:.2f}/kWh, "
        f"{config.CO2_EMISSION_FACTOR_KG_PER_KWH:.2f} kg CO2/kWh, excluding night hours): "
        f"~{est_daily_kwh:.1f} kWh/day, ~{est_monthly_kwh:.1f} kWh/month, "
        f"~{est_co2_kg:.1f} kg CO2 avoided over historical period (not measured or guaranteed savings). "
        "Review weekend HVAC and plug-load schedules."
    )
    return _build_recommendation(
        title="Curb Elevated Weekend Energy Consumption",
        reason=reason,
        excess_kwh=excess_total_kwh,
        capture_factor=config.WEEKEND_SAVING_CAPTURE_FACTOR,
        tariff_inr_per_kwh=tariff,
    )


def _rule_unusual_spikes(
    clean_df: pd.DataFrame,
    tariff: float,
) -> tuple[dict[str, Any] | None, set[pd.Timestamp]]:
    """Rule 4: Detect isolated statistical consumption spikes via rolling median and MAD."""
    if len(clean_df) < config.ANOMALY_MIN_HISTORY_POINTS:
        return None, set()

    ordered = clean_df.sort_values("timestamp").reset_index(drop=True)
    kwh = ordered["kwh"]

    overall_median = float(kwh.median())
    mad = float((kwh - overall_median).abs().median())
    rolling_med = kwh.rolling(
        window=config.ANOMALY_ROLLING_WINDOW,
        center=True,
        min_periods=1,
    ).median()

    if mad > 0.0:
        mod_z = 0.6745 * (kwh - overall_median) / mad
        is_stat_spike = mod_z > config.ANOMALY_MAD_ZSCORE_THRESHOLD
    else:
        is_stat_spike = kwh > (overall_median * config.ANOMALY_ROLLING_RATIO_THRESHOLD)

    is_local_spike = kwh > (rolling_med * config.ANOMALY_ROLLING_RATIO_THRESHOLD)
    spike_indices = [
        idx for idx in ordered.index[is_stat_spike & is_local_spike]
        if not _is_dst_fallback_artifact(ordered, int(idx))
    ]
    spikes_df = ordered.loc[spike_indices]

    if spikes_df.empty:
        return None, set()

    excess_total = min(
        float((spikes_df["kwh"] - overall_median).clip(lower=0.0).sum()),
        float(spikes_df["kwh"].sum()),
    )

    max_idx = spikes_df["kwh"].idxmax()
    max_spike_kwh = float(spikes_df.loc[max_idx, "kwh"])
    max_spike_ts = spikes_df.loc[max_idx, "timestamp"].strftime("%Y-%m-%d %H:%M")

    est_total_kwh = excess_total * config.ANOMALY_SAVING_CAPTURE_FACTOR
    est_co2_kg = calculate_co2_reduction_kg(est_total_kwh)

    reason = (
        f"Detected {len(spikes_df)} isolated consumption spike(s) significantly above the "
        f"historical median ({overall_median:.2f} kWh), peaking at {max_spike_kwh:.2f} kWh on "
        f"{max_spike_ts}. Hypothetical illustrative estimate ({config.ANOMALY_SAVING_CAPTURE_FACTOR:.0%} "
        f"avoidable excess, INR {tariff:.2f}/kWh, {config.CO2_EMISSION_FACTOR_KG_PER_KWH:.2f} kg CO2/kWh): "
        f"~{est_co2_kg:.1f} kg CO2 avoided across detected event(s) (not measured or guaranteed savings). "
        "Inspect for equipment faults, simultaneous startups, or sensor anomalies."
    )
    spike_timestamps = set(spikes_df["timestamp"])
    return (
        _build_recommendation(
            title="Investigate Unusual Consumption Spikes",
            reason=reason,
            excess_kwh=excess_total,
            capture_factor=config.ANOMALY_SAVING_CAPTURE_FACTOR,
            tariff_inr_per_kwh=tariff,
        ),
        spike_timestamps,
    )


def _resolve_forecast_origin(
    clean_path: Path,
    forecast_path: Path,
    forecast_origin: pd.Timestamp | None,
) -> pd.Timestamp | None:
    """Resolve forecast_origin from sibling source.json if not explicitly supplied."""
    if forecast_origin is not None:
        return forecast_origin
    for candidate_dir in (forecast_path.parent, clean_path.parent):
        source_path = candidate_dir / "source.json"
        if source_path.exists():
            try:
                payload = json.loads(source_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise RecommendationDataError(f"Invalid source metadata '{source_path}': {exc}") from exc
            if not isinstance(payload, dict):
                raise RecommendationDataError(f"Source metadata '{source_path}' must be a JSON object.")
            raw_origin = payload.get("forecast_origin")
            if not raw_origin:
                raise RecommendationDataError(f"Source metadata '{source_path}' is missing 'forecast_origin'.")
            ts = pd.to_datetime(raw_origin, errors="coerce")
            if pd.isna(ts):
                raise RecommendationDataError(f"Source metadata '{source_path}' has invalid 'forecast_origin'.")
            return pd.Timestamp(ts)
    return None


def generate_recommendations(
    building_id: str,
    clean_csv_path: Path | None = None,
    forecast_csv_path: Path | None = None,
    tariff_inr_per_kwh: float = config.ELECTRICITY_TARIFF_INR_PER_KWH,
    forecast_origin: pd.Timestamp | None = None,
) -> list[dict[str, Any]]:
    """Generate explainable energy-saving recommendations for a building.

    Args:
        building_id: Target building identifier (e.g., ``"B1"``).
        clean_csv_path: Optional override path for ``data/clean.csv``.
        forecast_csv_path: Optional override path for ``data/forecast.csv``.
        tariff_inr_per_kwh: Electricity tariff in INR/kWh used to estimate savings.

    Returns:
        Deduplicated list of recommendation dicts with ``title``, ``reason``,
        ``saving_kwh``, and ``saving_inr``. Returns ``[]`` if no data exists or
        no recommendation is justified.

    Raises:
        RecommendationDataError: If an existing CSV is malformed, missing required
            columns, or contains invalid numeric/timestamp values.
    """
    normalized_id = building_id.strip()
    if not normalized_id:
        return []

    clean_path = clean_csv_path if clean_csv_path is not None else config.CLEAN_CSV_PATH
    forecast_path = forecast_csv_path if forecast_csv_path is not None else config.FORECAST_CSV_PATH

    clean_all = _load_csv_validated(
        clean_path,
        REQUIRED_CLEAN_COLUMNS,
        numeric_columns=(),
        nullable_numeric_columns=("kwh", "temp_c"),
    )
    forecast_all = _load_csv_validated(
        forecast_path,
        REQUIRED_FORECAST_COLUMNS,
        numeric_columns=("predicted_kwh",),
        nullable_numeric_columns=("actual_kwh",),
    )

    clean_bld = (
        clean_all[(clean_all["building_id"] == normalized_id) & clean_all["kwh"].notna()].copy()
        if clean_all is not None and not clean_all.empty
        else pd.DataFrame(columns=list(REQUIRED_CLEAN_COLUMNS))
    )
    forecast_bld = (
        forecast_all[forecast_all["building_id"] == normalized_id].copy()
        if forecast_all is not None and not forecast_all.empty
        else pd.DataFrame(columns=list(REQUIRED_FORECAST_COLUMNS))
    )

    if clean_bld.empty and forecast_bld.empty:
        return []

    resolved_origin = _resolve_forecast_origin(clean_path, forecast_path, forecast_origin)
    spike_rec, spike_timestamps = _rule_unusual_spikes(clean_bld, tariff_inr_per_kwh)
    candidates: list[dict[str, Any] | None] = [
        _rule_night_time_waste(clean_bld, tariff_inr_per_kwh, excluded_timestamps=spike_timestamps),
        _rule_predicted_peak_demand(forecast_bld, clean_bld, tariff_inr_per_kwh, resolved_origin),
        _rule_weekend_waste(clean_bld, tariff_inr_per_kwh, excluded_timestamps=spike_timestamps),
        spike_rec,
    ]

    recommendations: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    for rec in candidates:
        if rec is None:
            continue
        title_key = str(rec["title"]).strip().lower()
        if title_key in seen_titles:
            continue
        seen_titles.add(title_key)
        recommendations.append(rec)

    return recommendations
