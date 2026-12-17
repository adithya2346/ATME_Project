"""System health, freshness states, and rolling forecasting accuracy metrics."""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import datetime
from typing import Any

from realtime.config import RealtimeConfig
from realtime.inference import ModelRegistry, get_model_registry
from realtime.storage import RealtimeStorage
from realtime.time_utils import format_local, format_utc, parse_utc_iso, resolve_timezone, utc_now

REPLAY_EVAL_START_LOCAL = "2017-12-02"


def compute_system_status(
    storage: RealtimeStorage,
    config: RealtimeConfig,
    *,
    mode: str = "live",
    now_fn: Callable[[], datetime] = utc_now,
    registry: ModelRegistry | None = None,
) -> dict[str, Any]:
    """Evaluate database health, model availability, and per-building data freshness."""
    reg = registry or get_model_registry()
    system_utc = now_fn()
    system_utc_str = format_utc(system_utc)

    db_ok = storage.health_check()
    model_loaded = reg.model_loaded("deployment")
    eval_loaded = reg.model_loaded("evaluation")

    if not db_ok:
        return {
            "mode": mode,
            "system_time_utc": system_utc_str,
            "simulated_time_utc": None,
            "scheduler_enabled": config.scheduler_enabled,
            "model_loaded": model_loaded,
            "evaluation_model_loaded": eval_loaded,
            "database_ok": False,
            "overall_health": "DATABASE_UNAVAILABLE",
            "buildings": [],
        }

    replay_state = storage.get_replay_state() if mode == "replay" else None
    sim_time_str = replay_state["simulated_time_utc"] if replay_state else None
    reference_utc = parse_utc_iso(sim_time_str) if (mode == "replay" and sim_time_str) else system_utc

    required_model_ok = eval_loaded if mode == "replay" else model_loaded
    building_items: list[dict[str, Any]] = []
    states_seen: list[str] = []

    for b in storage.list_buildings(enabled_only=True):
        bid = str(b["building_id"])
        tz_name = str(b["timezone"])
        tz = resolve_timezone(tz_name, mode=mode)
        model_applicable = bool(b["model_applicable"])
        latest_reading = storage.get_latest_reading(building_id=bid, mode=mode)
        history_hours = storage.count_readings(building_id=bid, mode=mode)
        latest_fc = storage.get_latest_forecast(building_id=bid, mode=mode)

        latest_utc_str: str | None = latest_reading["timestamp_utc"] if latest_reading else None
        latest_local_str: str | None = None
        freshness_minutes: float | None = None
        if latest_reading is not None:
            latest_dt = parse_utc_iso(latest_reading["timestamp_utc"])
            latest_local_str = format_local(latest_dt, tz)
            freshness_minutes = round(max(0.0, (reference_utc - latest_dt).total_seconds() / 60.0), 2)

        latest_fc_origin_local: str | None = latest_fc[0]["forecast_origin_local"] if latest_fc else None
        latest_target_date: str | None = latest_fc[0]["target_date_local"] if latest_fc else None

        degraded_reason: str | None = None
        if not required_model_ok:
            health_state = "MODEL_UNAVAILABLE"
            degraded_reason = "Required LightGBM model artifact failed to load."
        elif not model_applicable:
            if history_hours >= config.min_history_hours:
                health_state = "READY"
                degraded_reason = "universal model, not building-specific"
            elif history_hours >= 24:
                health_state = "DEGRADED"
                degraded_reason = f"universal model, not building-specific ({history_hours}h < {config.min_history_hours}h)."
            elif history_hours >= 2:
                health_state = "DEGRADED"
                degraded_reason = f"universal model, not building-specific; limited history ({history_hours}h < 24h)."
            else:
                health_state = "AWAITING_DATA"
                degraded_reason = "universal model, not building-specific; waiting for >=2h hourly readings."
        elif latest_reading is None:
            health_state = "AWAITING_DATA"
            degraded_reason = (
                "Replay session has not streamed readings yet."
                if mode == "replay"
                else "No real-time meter readings ingested yet."
            )
        elif freshness_minutes is not None and freshness_minutes > config.stale_threshold_minutes:
            health_state = "STALE"
            degraded_reason = (
                f"Latest reading is {freshness_minutes:.1f} min old "
                f"(threshold: {config.stale_threshold_minutes} min)."
            )
        elif history_hours < config.min_history_hours:
            health_state = "INSUFFICIENT_HISTORY"
            degraded_reason = (
                f"Only {history_hours}h ingested (< {config.min_history_hours}h full lag warm-up)."
            )
        elif latest_fc is not None and latest_fc[0]["degraded"]:
            health_state = "DEGRADED"
            degraded_reason = latest_fc[0]["notes"] or "Latest forecast marked degraded."
        else:
            health_state = "READY"

        states_seen.append(health_state)
        building_items.append(
            {
                "building_id": bid,
                "display_name": b["display_name"],
                "timezone": tz_name,
                "model_building_code": b["model_building_code"],
                "model_applicable": model_applicable,
                "health_state": health_state,
                "latest_reading_utc": latest_utc_str,
                "latest_reading_local": latest_local_str,
                "freshness_minutes": freshness_minutes,
                "history_hours": history_hours,
                "latest_forecast_origin_local": latest_fc_origin_local,
                "latest_target_date_local": latest_target_date,
                "data_source": latest_reading["source"] if latest_reading else None,
                "degraded_reason": degraded_reason,
            }
        )

    if not building_items:
        overall_health = "AWAITING_DATA"
    elif "MODEL_UNAVAILABLE" in states_seen:
        overall_health = "MODEL_UNAVAILABLE"
    elif all(s == "AWAITING_DATA" for s in states_seen):
        overall_health = "AWAITING_DATA"
    elif "STALE" in states_seen:
        overall_health = "STALE"
    elif "DEGRADED" in states_seen:
        overall_health = "DEGRADED"
    elif "INSUFFICIENT_HISTORY" in states_seen:
        overall_health = "INSUFFICIENT_HISTORY"
    elif "READY" in states_seen:
        overall_health = "READY"
    else:
        overall_health = "AWAITING_DATA"

    return {
        "mode": mode,
        "system_time_utc": system_utc_str,
        "simulated_time_utc": sim_time_str,
        "scheduler_enabled": config.scheduler_enabled,
        "model_loaded": model_loaded,
        "evaluation_model_loaded": eval_loaded,
        "database_ok": True,
        "overall_health": overall_health,
        "buildings": building_items,
    }


def _score_errors(errors: list[tuple[float, float]]) -> tuple[float, float, float | None, int]:
    """Compute (MAE, RMSE, MAPE_pct_or_None, positive_mape_count) over (actual, pred) pairs."""
    n = len(errors)
    abs_err = [abs(a - p) for a, p in errors]
    sq_err = [(a - p) ** 2 for a, p in errors]
    mae = sum(abs_err) / n
    rmse = math.sqrt(sum(sq_err) / n)
    pos = [abs(a - p) / a * 100.0 for a, p in errors if a > 0.0]
    mape = (sum(pos) / len(pos)) if pos else None
    return mae, rmse, mape, len(pos)


def compute_rolling_metrics(
    storage: RealtimeStorage,
    *,
    mode: str,
    building_id: str | None = None,
) -> dict[str, Any]:
    """Compute rolling MAE, RMSE, MAPE, and baseline comparison over matched forecast/actual pairs."""
    raw_points = storage.list_evaluated_forecast_points(mode=mode, building_id=building_id)
    if not raw_points:
        return {
            "mode": mode,
            "building_id": building_id,
            "evaluated_points": 0,
            "mape_points": 0,
            "mae": None,
            "rmse": None,
            "mape": None,
            "baseline_mae": None,
            "baseline_rmse": None,
            "baseline_mape": None,
            "relative_mape_reduction_pct": None,
            "coverage_pct": 0.0,
            "window_start_utc": None,
            "window_end_utc": None,
            "model_artifact": None,
            "is_out_of_sample": True,
            "note": "No forecasted hours with matching observed actual readings available yet.",
        }

    # Preserve strict cutoff honesty in replay: evaluation_model.txt was trained through 2017-12-01 23:00 CST
    # (2017-12-02 05:00 UTC), so strictly out-of-sample December 2017 targets start at 2017-12-02 06:00 UTC.
    points = raw_points
    is_out_of_sample = True
    if mode == "replay":
        oos_points = [p for p in raw_points if p["target_timestamp_utc"] >= "2017-12-02T06:00:00Z"]
        if oos_points:
            points = oos_points
        else:
            is_out_of_sample = False

    pairs = [(float(p["actual_kwh"]), float(p["predicted_kwh"])) for p in points]
    mae, rmse, mape, mape_cnt = _score_errors(pairs)

    baseline_pairs = [
        (float(p["actual_kwh"]), float(p["baseline_kwh"]))
        for p in points
        if p["baseline_kwh"] is not None and math.isfinite(float(p["baseline_kwh"]))
    ]
    b_mae = b_rmse = b_mape = rel_red = None
    if baseline_pairs:
        b_mae, b_rmse, b_mape, _ = _score_errors(baseline_pairs)
        if mape is not None and b_mape is not None and b_mape > 0.0:
            rel_red = round(((b_mape - mape) / b_mape) * 100.0, 2)

    artifacts = sorted({str(p["model_artifact"]) for p in points})
    artifact_label = ", ".join(artifacts)
    coverage = round(100.0 * len(baseline_pairs) / len(pairs), 2) if pairs else 0.0

    note = (
        "Strictly out-of-sample evaluation using evaluation_model.txt (trained through 2017-12-01)."
        if mode == "replay" and is_out_of_sample
        else (
            "Includes 2017-12-01 warm-up boundary; out-of-sample evaluation starts 2017-12-02."
            if mode == "replay"
            else "Rolling live forecast evaluation against subsequently ingested actual meter readings."
        )
    )

    return {
        "mode": mode,
        "building_id": building_id,
        "evaluated_points": len(pairs),
        "mape_points": mape_cnt,
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "mape": None if mape is None else round(mape, 4),
        "baseline_mae": None if b_mae is None else round(b_mae, 4),
        "baseline_rmse": None if b_rmse is None else round(b_rmse, 4),
        "baseline_mape": None if b_mape is None else round(b_mape, 4),
        "relative_mape_reduction_pct": rel_red,
        "coverage_pct": coverage,
        "window_start_utc": points[0]["target_timestamp_utc"],
        "window_end_utc": points[-1]["target_timestamp_utc"],
        "model_artifact": artifact_label,
        "is_out_of_sample": is_out_of_sample,
        "note": note,
    }
