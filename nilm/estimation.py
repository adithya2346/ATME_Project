"""Phase B4: Physical energy-conserving NILM inference, state detection, and recommendation engine."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd

from nilm.datasets import UCI_SUBMETERS
from nilm.models import (
    EVAL_REPORT_PATH,
    WINDOW_SIZE,
    load_deployed_cnn,
    predict_frame_with_cnn,
)
from nilm.preprocessing import (
    ON_THRESHOLDS_W,
    TARGET_CIRCUITS,
    InsufficientResolutionError,
    normalize_high_freq_series,
)


class DomainApplicabilityError(ValueError):
    """Raised when a NILM model trained on one domain is requested for an incompatible domain."""


def _laundry_limitation_text() -> str:
    try:
        import json

        if EVAL_REPORT_PATH.exists():
            rep = json.loads(EVAL_REPORT_PATH.read_text(encoding="utf-8"))
            laundry = rep.get("test_metrics", {}).get("seq2point_cnn", {}).get("per_circuit", {}).get("laundry_submeter", {})
            rec = laundry.get("recall")
            f1 = laundry.get("f1")
            if rec is not None and f1 is not None:
                return (
                    f"Laundry circuit recall is low (test recall={float(rec):.4f}, F1={float(f1):.4f}); "
                    "treat as coarse circuit estimate."
                )
    except Exception:
        pass
    return "Laundry circuit recall is low on residential evaluation; treat as coarse circuit estimate."


def check_nilm_eligibility(
    building_domain: str,
    sampling_interval_seconds: int,
    confirmed_appliance_types: list[str] | None = None,
) -> dict[str, Any]:
    """Check strictly whether NILM disaggregation is scientifically valid for a building."""
    domain = (building_domain or "unknown").strip().lower()
    reasons: list[str] = []
    if sampling_interval_seconds > 60:
        reasons.append(
            f"INSUFFICIENT_RESOLUTION: Building telemetry interval is {sampling_interval_seconds}s "
            f"(hourly or coarse); NILM requires <=60s (1-minute or faster) data."
        )
    if domain != "residential":
        reasons.append(
            f"DOMAIN_INCOMPATIBLE: Deployed NILM model is trained exclusively on 1-minute residential "
            f"circuit data (UCI ID 235) and cannot safely disaggregate '{domain}' loads."
        )

    eligible = len(reasons) == 0
    return {
        "eligible": eligible,
        "status_code": "ELIGIBLE" if eligible else ("INSUFFICIENT_RESOLUTION" if sampling_interval_seconds > 60 else "DOMAIN_INCOMPATIBLE"),
        "capability_label": "Residential Circuit-Level Estimation (UCI ID 235)",
        "is_individual_appliance_model": False,
        "building_domain": domain,
        "sampling_interval_seconds": int(sampling_interval_seconds),
        "supported_domains": ["residential"],
        "max_sampling_interval_seconds": 60,
        "supported_circuit_types": list(TARGET_CIRCUITS),
        "confirmed_appliance_types": confirmed_appliance_types or [],
        "reasons": reasons,
        "applicability_limitations": [
            "Trained on 1 household's 3 grouped circuit submeters (UCI ID 235), NOT individual plug sensors.",
            _laundry_limitation_text(),
            "Cross-house UK-DALE, REDD, and REFIT generalization is NOT verified.",
        ],
        "provenance_disclosure": (
            "Circuit predictions are NILM model estimates (Residential Circuit-Level Estimation, is_measured=false) "
            "derived from aggregate 1-min active power, NOT direct sub-meter measurements. "
            "Unattributed load is reported explicitly as unallocated_residual."
        ),
    }


def run_nilm_disaggregation(
    readings_df: pd.DataFrame,
    building_domain: str,
    sampling_interval_seconds: int = 60,
    unit: str = "W",
    value_col: str = "value",
    timestamp_col: str = "timestamp_utc",
    confirmed_appliances: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run CPU-safe CausalSeq2PointCNN disaggregation with strict resolution, domain, and conservation enforcement."""
    eligibility = check_nilm_eligibility(building_domain, sampling_interval_seconds)
    if eligibility["status_code"] == "INSUFFICIENT_RESOLUTION":
        raise InsufficientResolutionError(eligibility["reasons"][0])
    if not eligibility["eligible"]:
        raise DomainApplicabilityError(eligibility["reasons"][0])

    norm = normalize_high_freq_series(
        readings_df,
        timestamp_col=timestamp_col,
        value_col=value_col,
        unit=unit,
        expected_interval_seconds=sampling_interval_seconds,
    )
    if norm.empty:
        raise ValueError("No valid high-frequency readings available for NILM inference.")

    valid_norm = norm[norm["is_valid"]].reset_index(drop=True)
    if len(valid_norm) == 0:
        raise ValueError("All supplied NILM readings are missing or non-finite.")

    model, checkpoint = load_deployed_cnn()
    model_name = str(checkpoint.get("model_name") or "nilm_cnn_lstm_multitask_v2")
    pred_w, pred_idx = predict_frame_with_cnn(
        model,
        valid_norm,
        scaler_mean=float(checkpoint["scaler_mean"]),
        scaler_std=float(checkpoint["scaler_std"]),
    )

    eval_slice = valid_norm.iloc[pred_idx].reset_index(drop=True)
    agg_w = eval_slice["aggregate_w"].to_numpy(dtype=np.float64)
    interval_hours = float(sampling_interval_seconds) / 3600.0

    # Map confirmed appliances to circuit keys; unconfirmed circuits still produce model circuit estimates
    # while being explicitly tagged unconfirmed_circuit vs confirmed_appliance.
    confirmed_by_type: dict[str, dict[str, Any]] = {}
    for item in (confirmed_appliances or []):
        tcode = str(item.get("appliance_type_code", "")).strip()
        if tcode in TARGET_CIRCUITS:
            confirmed_by_type[tcode] = item

    records: list[dict[str, Any]] = []
    circuit_totals_kwh: dict[str, float] = {c: 0.0 for c in TARGET_CIRCUITS}
    residual_total_kwh = 0.0
    total_agg_kwh = 0.0

    for row_idx in range(len(eval_slice)):
        ts_iso = pd.Timestamp(eval_slice["timestamp_utc"].iloc[row_idx]).isoformat()
        total_w_i = float(agg_w[row_idx])
        total_agg_kwh += (total_w_i * interval_hours) / 1000.0
        circ_vals = pred_w[row_idx]
        circ_sum_w = float(np.sum(circ_vals))
        residual_w = max(0.0, total_w_i - circ_sum_w)
        residual_total_kwh += (residual_w * interval_hours) / 1000.0

        for c_idx, c_code in enumerate(TARGET_CIRCUITS):
            est_w = float(circ_vals[c_idx])
            est_kwh = (est_w * interval_hours) / 1000.0
            circuit_totals_kwh[c_code] += est_kwh
            is_on = est_w >= ON_THRESHOLDS_W[c_code]
            records.append(
                {
                    "timestamp_utc": ts_iso,
                    "appliance_type_code": c_code,
                    "display_name": confirmed_by_type[c_code]["name"] if c_code in confirmed_by_type else UCI_SUBMETERS[c_code]["display_name"],
                    "appliance_id": confirmed_by_type[c_code].get("id") if c_code in confirmed_by_type else None,
                    "user_confirmed": c_code in confirmed_by_type,
                    "estimated_power_w": round(est_w, 3),
                    "estimated_energy_kwh": round(est_kwh, 6),
                    "operating_state": "ON" if is_on else "OFF",
                    "aggregate_power_w": round(total_w_i, 3),
                    "unallocated_residual_w": round(residual_w, 3),
                    "is_measured": False,
                    "estimation_method": model_name,
                }
            )

    events = _extract_operating_events(records)
    summary_by_circuit = []
    for c_code in TARGET_CIRCUITS:
        c_recs = [r for r in records if r["appliance_type_code"] == c_code]
        on_count = sum(1 for r in c_recs if r["operating_state"] == "ON")
        powers = [r["estimated_power_w"] for r in c_recs]
        kwh_sum = circuit_totals_kwh[c_code]
        summary_by_circuit.append(
            {
                "appliance_type_code": c_code,
                "display_name": confirmed_by_type[c_code]["name"] if c_code in confirmed_by_type else UCI_SUBMETERS[c_code]["display_name"],
                "appliance_id": confirmed_by_type[c_code].get("id") if c_code in confirmed_by_type else None,
                "user_confirmed": c_code in confirmed_by_type,
                "estimated_energy_kwh": round(kwh_sum, 4),
                "share_of_aggregate": round(kwh_sum / max(total_agg_kwh, 1e-6), 4),
                "mean_power_w": round(float(np.mean(powers)), 2) if powers else 0.0,
                "peak_power_w": round(float(np.max(powers)), 2) if powers else 0.0,
                "active_intervals": int(on_count),
                "total_intervals": int(len(c_recs)),
                "is_measured": False,
            }
        )

    recommendations = generate_appliance_recommendations(
        records=records,
        total_agg_kwh=total_agg_kwh,
        circuit_totals_kwh=circuit_totals_kwh,
        residual_total_kwh=residual_total_kwh,
    )

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "capability_label": "Residential Circuit-Level Estimation (UCI ID 235)",
        "is_individual_appliance_model": False,
        "model_name": model_name,
        "model_version": str(checkpoint.get("version", "2.0.0")),
        "sampling_interval_seconds": int(sampling_interval_seconds),
        "points_analyzed": int(len(eval_slice)),
        "data_quality_status": "insufficient_warmup" if len(valid_norm) < WINDOW_SIZE else "ok",
        "insufficient_warmup_context": bool(len(valid_norm) < WINDOW_SIZE),
        "supported_circuit_classes": list(TARGET_CIRCUITS),
        "applicability_limitations": eligibility["applicability_limitations"],
        "aggregate_energy_kwh": round(total_agg_kwh, 4),
        "disaggregated_energy_kwh": round(sum(circuit_totals_kwh.values()), 4),
        "unallocated_residual_kwh": round(residual_total_kwh, 4),
        "residual_share": round(residual_total_kwh / max(total_agg_kwh, 1e-6), 4),
        "energy_conservation_verified": bool(sum(circuit_totals_kwh.values()) <= total_agg_kwh + 1e-3),
        "is_measured": False,
        "provenance_disclosure": eligibility["provenance_disclosure"],
        "summary_by_circuit": summary_by_circuit,
        "events": events,
        "recommendations": recommendations,
        "predictions": records,
    }


def _extract_operating_events(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse contiguous ON intervals into interpretable appliance run cycles."""
    by_circuit: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        by_circuit.setdefault(rec["appliance_type_code"], []).append(rec)

    events: list[dict[str, Any]] = []
    for c_code, rows in by_circuit.items():
        active_run: list[dict[str, Any]] = []
        for row in rows:
            if row["operating_state"] == "ON":
                active_run.append(row)
            elif active_run:
                events.append(_build_event(c_code, active_run))
                active_run = []
        if active_run:
            events.append(_build_event(c_code, active_run))
    return sorted(events, key=lambda e: e["start_utc"])


def _build_event(c_code: str, run: list[dict[str, Any]]) -> dict[str, Any]:
    powers = [r["estimated_power_w"] for r in run]
    return {
        "appliance_type_code": c_code,
        "display_name": run[0]["display_name"],
        "start_utc": run[0]["timestamp_utc"],
        "end_utc": run[-1]["timestamp_utc"],
        "duration_intervals": len(run),
        "peak_power_w": round(float(max(powers)), 2),
        "estimated_energy_kwh": round(float(sum(r["estimated_energy_kwh"] for r in run)), 5),
        "is_measured": False,
    }


def generate_appliance_recommendations(
    records: list[dict[str, Any]],
    total_agg_kwh: float,
    circuit_totals_kwh: dict[str, float],
    residual_total_kwh: float,
    tariff_inr_per_kwh: float = 8.0,
) -> list[dict[str, Any]]:
    """Generate evidence-backed appliance optimization actions marked explicitly as NILM estimates."""
    recs: list[dict[str, Any]] = []
    if total_agg_kwh <= 0.0:
        return recs

    hvac_kwh = circuit_totals_kwh.get("hvac_water_heater", 0.0)
    if hvac_kwh > 0.25 * total_agg_kwh:
        est_save = round(hvac_kwh * 0.10, 4)
        recs.append(
            {
                "rule_code": "NILM_HVAC_WATER_HEATER_SHARE",
                "appliance_type_code": "hvac_water_heater",
                "title": "Schedule water heater & AC circuit off during peak tariff windows",
                "reason": (
                    f"NILM estimates {hvac_kwh:.3f} kWh ({hvac_kwh / total_agg_kwh:.1%} of aggregate) "
                    f"on the water-heater/AC circuit over the analyzed window."
                ),
                "estimated_saving_kwh": est_save,
                "estimated_saving_inr": round(est_save * tariff_inr_per_kwh, 2),
                "is_estimated_from_nilm": True,
                "assumption": "Illustrative 10% thermostat/timer setpoint optimization; ₹8/kWh illustrative flat tariff.",
            }
        )

    kitchen_recs = [r for r in records if r["appliance_type_code"] == "kitchen_submeter" and r["operating_state"] == "ON"]
    if len(kitchen_recs) >= 5:
        peak_hours = [r for r in kitchen_recs if pd.Timestamp(r["timestamp_utc"]).hour in {17, 18, 19, 20}]
        if len(peak_hours) >= 3:
            recs.append(
                {
                    "rule_code": "NILM_KITCHEN_EVENING_SHIFT",
                    "appliance_type_code": "kitchen_submeter",
                    "title": "Shift dishwasher/heavy kitchen runs outside 17:00-21:00 evening peak",
                    "reason": (
                        f"NILM detected {len(peak_hours)} active kitchen-circuit intervals during evening peak hours."
                    ),
                    "estimated_saving_kwh": 0.0,
                    "estimated_saving_inr": 0.0,
                    "is_estimated_from_nilm": True,
                    "assumption": "Under a flat tariff, load shifting reduces peak demand without inventing kWh or bill savings.",
                }
            )

    res_share = residual_total_kwh / max(total_agg_kwh, 1e-6)
    if res_share > 0.45:
        recs.append(
            {
                "rule_code": "NILM_HIGH_UNALLOCATED_RESIDUAL",
                "appliance_type_code": "unallocated_residual",
                "title": "Audit unmonitored base-load appliances in unallocated residual",
                "reason": (
                    f"{residual_total_kwh:.3f} kWh ({res_share:.1%} of aggregate) falls outside the 3 trained circuits."
                ),
                "estimated_saving_kwh": 0.0,
                "estimated_saving_inr": 0.0,
                "is_estimated_from_nilm": True,
                "assumption": "Unattributed load requires smart-plug audit before claiming specific kWh savings.",
            }
        )
    return recs
