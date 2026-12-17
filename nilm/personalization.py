"""Phase B5: Personalized appliance inventory management and calibration helpers."""

from __future__ import annotations

from typing import Any

import numpy as np

from nilm.datasets import UCI_SUBMETERS
from nilm.preprocessing import ON_THRESHOLDS_W, TARGET_CIRCUITS


def validate_appliance_registration(
    appliance_type_code: str,
    building_domain: str,
    rated_power_w: float | None = None,
) -> dict[str, Any]:
    """Validate user-confirmed appliance registration without leaking across incompatible domains."""
    code = appliance_type_code.strip().lower()
    domain = building_domain.strip().lower()

    if rated_power_w is not None and (not np.isfinite(rated_power_w) or rated_power_w <= 0.0):
        raise ValueError("rated_power_w must be a positive finite number.")

    is_known_model_circuit = code in UCI_SUBMETERS
    if domain != "residential" and is_known_model_circuit:
        raise ValueError(
            f"Appliance circuit type '{code}' is tied to residential NILM priors and cannot be attached to '{domain}' buildings as a NILM-estimated device."
        )

    default_meta = UCI_SUBMETERS.get(code, {})
    return {
        "appliance_type_code": code,
        "category": default_meta.get("category", "custom"),
        "default_display_name": default_meta.get("display_name", code.replace("_", " ").title()),
        "nilm_supported": is_known_model_circuit and domain == "residential",
        "on_threshold_w": float(ON_THRESHOLDS_W.get(code, 100.0)),
    }


def evaluate_circuit_calibration_gate(
    baseline_pred_w: np.ndarray,
    calibrated_pred_w: np.ndarray,
    measured_submeter_w: np.ndarray,
) -> dict[str, Any]:
    """Promotion gate: promote building-specific calibration ONLY if holdout MAE improves strictly."""
    if len(measured_submeter_w) < 30:
        return {
            "promoted": False,
            "reason": "Need at least 30 synchronized ground-truth submeter points for holdout validation.",
        }
    base_mae = float(np.mean(np.abs(baseline_pred_w - measured_submeter_w)))
    cal_mae = float(np.mean(np.abs(calibrated_pred_w - measured_submeter_w)))
    promoted = cal_mae < (base_mae * 0.99)
    return {
        "promoted": bool(promoted),
        "baseline_mae_w": round(base_mae, 4),
        "calibrated_mae_w": round(cal_mae, 4),
        "reason": "Promoted calibrated circuit factor" if promoted else "Retained base model; calibration did not improve holdout MAE.",
    }


def supported_appliance_catalog() -> list[dict[str, Any]]:
    """Return canonical supported circuit/appliance type metadata."""
    return [
        {
            "code": code,
            "display_name": meta["display_name"],
            "category": meta["category"],
            "on_threshold_watts": meta["on_threshold_watts"],
            "applicable_domains": meta["applicable_domains"],
            "supported_by_deployed_nilm": code in TARGET_CIRCUITS,
        }
        for code, meta in UCI_SUBMETERS.items()
    ]
