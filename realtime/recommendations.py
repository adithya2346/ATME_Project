"""Dynamic recommendation engine reusing verified rules from recommend/engine.py."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pandas as pd

from realtime.config import RealtimeConfig
from realtime.storage import RealtimeStorage
from realtime.time_utils import format_utc, parse_utc_iso, resolve_timezone
from recommend import config as recommend_config
from recommend.engine import (
    _rule_night_time_waste,
    _rule_predicted_peak_demand,
    _rule_unusual_spikes,
    _rule_weekend_waste,
)
from recommend.savings import calculate_co2_reduction_kg


def compute_dynamic_recommendations(
    storage: RealtimeStorage,
    *,
    building_id: str,
    mode: str,
    config: RealtimeConfig,
    window_days: int = 30,
) -> dict[str, Any]:
    """Compute energy optimization recommendations from persisted mode readings + latest forecast."""
    building = storage.get_building(building_id)
    if building is None or not building["enabled"]:
        raise KeyError(f"Building '{building_id}' is not registered or is disabled.")

    tz_name = str(building["timezone"])
    tz = resolve_timezone(tz_name, mode=mode)
    tariff = float(config.tariff_inr_per_kwh)
    carbon_factor = float(config.carbon_factor)

    latest_reading = storage.get_latest_reading(building_id=building_id, mode=mode)
    since_str: str | None = None
    if latest_reading is not None:
        end_dt = parse_utc_iso(latest_reading["timestamp_utc"])
        since_str = format_utc(end_dt - timedelta(days=window_days))

    readings = storage.get_readings_as_of(
        building_id=building_id,
        mode=mode,
        since_utc=since_str,
    )
    latest_fc = storage.get_latest_forecast(building_id=building_id, mode=mode)

    if readings:
        clean_rows = []
        for r in readings:
            ts_local = parse_utc_iso(r["timestamp_utc"]).astimezone(tz).replace(tzinfo=None)
            clean_rows.append(
                {
                    "timestamp": pd.Timestamp(ts_local),
                    "building_id": building_id,
                    "kwh": float(r["kwh"]),
                }
            )
        clean_df = pd.DataFrame(clean_rows)
        window_start = clean_df["timestamp"].min().isoformat(timespec="seconds")
        window_end = clean_df["timestamp"].max().isoformat(timespec="seconds")
        days_span = max(
            1.0,
            (clean_df["timestamp"].max() - clean_df["timestamp"].min()).total_seconds() / 86400.0 + (1.0 / 24.0),
        )
    else:
        clean_df = pd.DataFrame(columns=["timestamp", "building_id", "kwh"])
        window_start = None
        window_end = None
        days_span = 1.0

    origin_local_ts: pd.Timestamp | None = None
    forecast_origin_str: str | None = None
    if latest_fc is not None:
        run_meta, pts = latest_fc
        forecast_origin_str = str(run_meta["forecast_origin_local"])
        origin_local_ts = pd.Timestamp(parse_utc_iso(run_meta["forecast_origin_utc"]).astimezone(tz).replace(tzinfo=None))
        fc_rows = []
        for p in pts:
            ts_local = parse_utc_iso(p["target_timestamp_utc"]).astimezone(tz).replace(tzinfo=None)
            fc_rows.append(
                {
                    "timestamp": pd.Timestamp(ts_local),
                    "building_id": building_id,
                    "actual_kwh": None if p["actual_kwh"] is None else float(p["actual_kwh"]),
                    "predicted_kwh": float(p["predicted_kwh"]),
                }
            )
        forecast_df = pd.DataFrame(fc_rows)
    else:
        forecast_df = pd.DataFrame(columns=["timestamp", "building_id", "actual_kwh", "predicted_kwh"])

    recs_out: list[dict[str, Any]] = []
    if not clean_df.empty or not forecast_df.empty:
        spike_rec, spike_timestamps = _rule_unusual_spikes(clean_df, tariff)
        candidates = [
            _rule_night_time_waste(clean_df, tariff, excluded_timestamps=spike_timestamps),
            _rule_predicted_peak_demand(forecast_df, clean_df, tariff, origin_local_ts),
            _rule_weekend_waste(clean_df, tariff, excluded_timestamps=spike_timestamps),
            spike_rec,
        ]

        seen_titles: set[str] = set()
        for rec in candidates:
            if rec is None:
                continue
            key = str(rec["title"]).strip().lower()
            if key in seen_titles:
                continue
            seen_titles.add(key)

            saving_kwh = float(rec["saving_kwh"])
            saving_inr = float(rec["saving_inr"])
            co2_kg = calculate_co2_reduction_kg(saving_kwh, emission_factor_kg_per_kwh=carbon_factor)
            is_peak_shift = "peak" in key
            recs_out.append(
                {
                    "title": str(rec["title"]),
                    "reason": str(rec["reason"]),
                    "saving_kwh": saving_kwh,
                    "saving_inr": saving_inr,
                    "daily_saving_kwh": None if is_peak_shift else round(saving_kwh / days_span, 2),
                    "daily_saving_inr": None if is_peak_shift else round(saving_inr / days_span, 2),
                    "estimated_co2_kg": co2_kg,
                }
            )

    return {
        "mode": mode,
        "building_id": building_id,
        "analysis_window_start": window_start,
        "analysis_window_end": window_end,
        "forecast_origin": forecast_origin_str,
        "tariff_inr_per_kwh": tariff,
        "carbon_factor_kg_per_kwh": carbon_factor,
        "assumptions_note": (
            f"Illustrative estimates computed over observed {mode} window "
            f"(tariff ₹{tariff:.2f}/kWh, grid factor {carbon_factor:.2f} kg CO₂/kWh). "
            "Flat-tariff load shifting reports 0.0 kWh and ₹0.00 cost savings; "
            "estimates are not measured or guaranteed energy savings."
        ),
        "recommendations": recs_out,
    }
