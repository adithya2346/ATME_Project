"""Re-evaluate the existing deployed NILM weights without retraining or overwriting weights."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from nilm.models import (
    BASELINE_ARTIFACT_PATH,
    CNN_WEIGHTS_PATH,
    EVAL_REPORT_PATH,
    MANIFEST_PATH,
    SUBMETER_COLS,
    StratifiedEmpiricalBaseline,
    compute_nilm_metrics,
    load_deployed_cnn,
    predict_frame_with_cnn,
)
from nilm.preprocessing import chronological_nilm_split, load_uci_nilm_frame


def evaluate_deployed_nilm(output_path: Path = EVAL_REPORT_PATH) -> dict[str, Any]:
    """Load shipped seq2point_cnn.pt without retraining and evaluate on chronological val/test splits."""
    frame = load_uci_nilm_frame()
    split = chronological_nilm_split(frame)
    model, ckpt = load_deployed_cnn()
    baseline = StratifiedEmpiricalBaseline.from_dict(
        json.loads(BASELINE_ARTIFACT_PATH.read_text(encoding="utf-8"))
    )

    scaler_mean = float(ckpt["scaler_mean"])
    scaler_std = float(ckpt["scaler_std"])

    t_cnn0 = time.perf_counter()
    cnn_test_pred, raw_test_pred, test_indices = predict_frame_with_cnn(
        model,
        split.test_df,
        scaler_mean=scaler_mean,
        scaler_std=scaler_std,
        return_raw=True,
    )
    cnn_elapsed_ms = (time.perf_counter() - t_cnn0) * 1000.0
    test_slice = split.test_df.iloc[test_indices]

    t_base0 = time.perf_counter()
    base_test_pred = baseline.predict(test_slice)
    base_elapsed_ms = (time.perf_counter() - t_base0) * 1000.0

    y_test_true = test_slice[SUBMETER_COLS].to_numpy(dtype=np.float64)
    test_agg = test_slice["aggregate_w"].to_numpy(dtype=np.float64)
    test_valid = test_slice["is_valid"].to_numpy(dtype=bool)

    cnn_test_metrics = compute_nilm_metrics(y_test_true, cnn_test_pred, test_agg, test_valid)
    raw_test_metrics = compute_nilm_metrics(y_test_true, raw_test_pred, test_agg, test_valid)
    base_test_metrics = compute_nilm_metrics(y_test_true, base_test_pred, test_agg, test_valid)

    cnn_val_pred, val_indices = predict_frame_with_cnn(
        model,
        split.val_df,
        scaler_mean=scaler_mean,
        scaler_std=scaler_std,
    )
    val_slice = split.val_df.iloc[val_indices]
    cnn_val_metrics = compute_nilm_metrics(
        val_slice[SUBMETER_COLS].to_numpy(dtype=np.float64),
        cnn_val_pred,
        val_slice["aggregate_w"].to_numpy(dtype=np.float64),
        val_slice["is_valid"].to_numpy(dtype=bool),
    )
    base_val_metrics = compute_nilm_metrics(
        val_slice[SUBMETER_COLS].to_numpy(dtype=np.float64),
        baseline.predict(val_slice),
        val_slice["aggregate_w"].to_numpy(dtype=np.float64),
        val_slice["is_valid"].to_numpy(dtype=bool),
    )

    artifact_sha = hashlib.sha256(CNN_WEIGHTS_PATH.read_bytes()).hexdigest()
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")) if MANIFEST_PATH.exists() else {}

    report: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_id": "uci_household_power_nilm",
        "sampling_interval_seconds": 60,
        "window_size_minutes": int(ckpt["window_size"]),
        "in_channels": int(ckpt.get("in_channels", 8)),
        "causal_lookahead_minutes": 0,
        "retrained": False,
        "selected_model_name": str(ckpt.get("model_name") or manifest.get("active_model") or "nilm_cnn_lstm_multitask_v2"),
        "architecture": str(ckpt.get("architecture", "CausalSeq2PointCNNLSTM")),
        "model_version": str(ckpt.get("version", "2.0.0")),
        "artifact_path": str(CNN_WEIGHTS_PATH.relative_to(Path(__file__).resolve().parent.parent)).replace("\\", "/"),
        "artifact_sha256": artifact_sha,
        "split_summary": split.quality_summary,
        "validation_metrics": {
            "seq2point_cnn": cnn_val_metrics,
            "empirical_baseline": base_val_metrics,
        },
        "test_metrics": {
            "seq2point_cnn": cnn_test_metrics,
            "seq2point_cnn_raw_pre_conservation": raw_test_metrics,
            "empirical_baseline": base_test_metrics,
        },
        "per_circuit_test_recall": {
            c: m["recall"] for c, m in cnn_test_metrics["per_circuit"].items()
        },
        "capability_label": "Residential Circuit-Level Estimation (UCI ID 235)",
        "is_individual_appliance_model": False,
        "laundry_submeter_diagnostics": {
            "on_threshold_w": 100.0,
            "recall": cnn_test_metrics["per_circuit"]["laundry_submeter"]["recall"],
            "precision": cnn_test_metrics["per_circuit"]["laundry_submeter"]["precision"],
            "f1": cnn_test_metrics["per_circuit"]["laundry_submeter"]["f1"],
            "actual_on_fraction": round(float(np.mean(y_test_true[test_valid, 1] >= 100.0)), 4),
            "predicted_on_fraction": round(float(np.mean(cnn_test_pred[test_valid, 1] >= 100.0)), 4),
        },
        "inference_latency_ms_per_1k_points": {
            "seq2point_cnn": round(cnn_elapsed_ms / max(len(test_slice) / 1000.0, 1e-6), 4),
            "empirical_baseline": round(base_elapsed_ms / max(len(test_slice) / 1000.0, 1e-6), 4),
        },
        "known_limitations": [
            "Trained and evaluated chronologically on 1 residential household (UCI ID 235); cross-house generalization is unverified because UK-DALE and REDD were inaccessible.",
            "Targets are physical circuit submeters (kitchen, laundry/fridge, water heater/HVAC) plus unallocated residual rather than single plug sensors.",
        ],
    }
    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    out = evaluate_deployed_nilm()
    print(json.dumps({
        "selected_model_name": out["selected_model_name"],
        "architecture": out["architecture"],
        "model_version": out["model_version"],
        "window_size_minutes": out["window_size_minutes"],
        "test_macro_mae_w": out["test_metrics"]["seq2point_cnn"]["macro_mae_w"],
        "test_macro_f1": out["test_metrics"]["seq2point_cnn"]["macro_f1"],
        "per_circuit_test_recall": out["per_circuit_test_recall"],
        "per_circuit_test": out["test_metrics"]["seq2point_cnn"]["per_circuit"],
    }, indent=2))
