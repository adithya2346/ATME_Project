"""Evaluate the actual served UniversalForecaster pipeline without retraining or residual correction."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from universal.forecasting import (
    UNIVERSAL_FEATURE_COLUMNS,
    UNIVERSAL_MODEL_PATH,
    UNIVERSAL_XGB_PATH,
    UniversalForecaster,
    _select_disjoint_unseen_buildings,
    compute_forecast_metrics,
    compute_universal_features_for_building,
)
from universal.preprocessing import PROCESSED_DIR, REPO_ROOT

SERVED_EVAL_REPORT_PATH = REPO_ROOT / "universal" / "artifacts" / "served_pipeline_evaluation.json"


def evaluate_served_pipeline(
    *,
    canonical_path: Path = PROCESSED_DIR / "canonical_hourly.csv.gz",
    report_path: Path = SERVED_EVAL_REPORT_PATH,
) -> dict[str, Any]:
    """Evaluate served UniversalForecaster (residual disabled by default) on chronological holdouts."""
    canon = pd.read_csv(
        canonical_path,
        usecols=[
            "building_id",
            "dataset_id",
            "building_category",
            "timestamp_utc",
            "timezone",
            "energy_kwh",
            "temperature_c",
            "floor_area_m2",
        ],
    )
    unseen_buildings = _select_disjoint_unseen_buildings(canon)
    forecaster = UniversalForecaster()  # default: enable_xgb_residual=False
    assert forecaster.enable_xgb_residual is False
    assert forecaster._get_xgb_residual_model() is None

    feat_cols = list(UNIVERSAL_FEATURE_COLUMNS)
    lgb_booster = forecaster._get_booster()
    xgb_model = forecaster._get_xgb_model()

    seen_parts: list[pd.DataFrame] = []
    unseen_parts: list[pd.DataFrame] = []
    e2e_windows_y: list[np.ndarray] = []
    e2e_windows_bw: list[np.ndarray] = []
    e2e_windows_lgb: list[np.ndarray] = []
    e2e_windows_xgb: list[np.ndarray] = []

    e2e_sampled_buildings = 0
    for bid, grp in canon.groupby("building_id", sort=True):
        cat = str(grp["building_category"].iloc[0])
        area = float(grp["floor_area_m2"].dropna().iloc[0]) if grp["floor_area_m2"].notna().any() else None
        grp_sorted = grp.sort_values("timestamp_utc").reset_index(drop=True)
        feat_df = compute_universal_features_for_building(grp_sorted, building_category=cat, floor_area_m2=area)
        valid = feat_df.dropna(subset=["energy_kwh", "scale_kwh", "lag_24", "lag_168"]).reset_index(drop=True)
        n = len(valid)
        if n < 500:
            continue
        if bid in unseen_buildings:
            split_idx = int(n * 0.70)
            unseen_parts.append(valid.iloc[split_idx:].copy())
        else:
            va_end = int(n * 0.85)
            seen_parts.append(valid.iloc[va_end + 192 :].copy())

        # True end-to-end UniversalForecaster.predict_next_24h() check (temperature_c unavailable in future targets)
        # Reindex to strictly contiguous hourly grid and sample a 24h holdout window from tail if contiguous
        if e2e_sampled_buildings < 20 and len(grp_sorted) >= 240:
            tail = grp_sorted.tail(240).reset_index(drop=True)
            ts = pd.to_datetime(tail["timestamp_utc"], utc=True, errors="coerce")
            if ts.notna().all() and ts.diff().dropna().eq(pd.Timedelta(hours=1)).all():
                hist = tail.iloc[:216].copy()
                fut = tail.iloc[216:240].copy()
                targets = fut["timestamp_utc"].tolist()
                tz = str(hist["timezone"].iloc[0]) if "timezone" in hist.columns else "UTC"
                p_lgb_24 = forecaster.predict_next_24h(
                    hist, target_timestamps_utc=targets, building_category=cat, floor_area_m2=area, timezone_name=tz, model_family="lightgbm"
                )
                p_xgb_24 = forecaster.predict_next_24h(
                    hist, target_timestamps_utc=targets, building_category=cat, floor_area_m2=area, timezone_name=tz, model_family="xgboost"
                )
                y_24 = fut["energy_kwh"].to_numpy(dtype=float)
                bw_24 = tail.iloc[216 - 168 : 240 - 168]["energy_kwh"].to_numpy(dtype=float)
                e2e_windows_y.append(y_24)
                e2e_windows_bw.append(bw_24)
                e2e_windows_lgb.append(p_lgb_24["predicted_kwh"].to_numpy(dtype=float))
                e2e_windows_xgb.append(p_xgb_24["predicted_kwh"].to_numpy(dtype=float))
                e2e_sampled_buildings += 1

    seen_df = pd.concat(seen_parts, ignore_index=True)
    unseen_df = pd.concat(unseen_parts, ignore_index=True)

    def _eval_split(df: pd.DataFrame) -> dict[str, Any]:
        yt = df["energy_kwh"].to_numpy(dtype=float)
        sc = df["scale_kwh"].to_numpy(dtype=float)
        bw = df["lag_168"].to_numpy(dtype=float)

        t0 = time.perf_counter()
        p_lgb = np.maximum(0.0, lgb_booster.predict(df[feat_cols]) * sc)
        lgb_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        t1 = time.perf_counter()
        p_xgb = np.maximum(0.0, xgb_model.predict(df[feat_cols].astype(float)) * sc)
        xgb_ms = round((time.perf_counter() - t1) * 1000.0, 2)

        return {
            "universal_lightgbm_served": {**compute_forecast_metrics(yt, p_lgb, bw), "inference_ms": lgb_ms},
            "universal_xgboost_served": {**compute_forecast_metrics(yt, p_xgb, bw), "inference_ms": xgb_ms},
            "baseline_prev_week": compute_forecast_metrics(yt, bw, bw),
        }

    e2e_metrics = {}
    if e2e_windows_y:
        ye = np.concatenate(e2e_windows_y)
        bwe = np.concatenate(e2e_windows_bw)
        pl = np.concatenate(e2e_windows_lgb)
        px = np.concatenate(e2e_windows_xgb)
        e2e_metrics = {
            "buildings_evaluated": e2e_sampled_buildings,
            "horizon_hours": 24,
            "universal_lightgbm_predict_next_24h": compute_forecast_metrics(ye, pl, bwe),
            "universal_xgboost_predict_next_24h": compute_forecast_metrics(ye, px, bwe),
            "baseline_prev_week": compute_forecast_metrics(ye, bwe, bwe),
        }

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "enable_xgb_residual_default": forecaster.enable_xgb_residual,
        "residual_model_loaded": forecaster._get_xgb_residual_model() is not None,
        "artifacts": {
            "universal_lgbm_sha256": hashlib.sha256(UNIVERSAL_MODEL_PATH.read_bytes()).hexdigest(),
            "universal_xgb_sha256": hashlib.sha256(UNIVERSAL_XGB_PATH.read_bytes()).hexdigest(),
        },
        "seen_buildings_holdout": _eval_split(seen_df),
        "unseen_buildings_holdout": _eval_split(unseen_df),
        "end_to_end_predict_next_24h_sample": e2e_metrics,
        "residual_audit_note": (
            "scripts/optimize_xgboost.py previously fitted universal_xgb_residual.json on in-sample training "
            "residuals and promoted it using test_df metrics; disabled by default in UniversalForecaster serving."
        ),
    }
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    out = evaluate_served_pipeline()
    print(json.dumps(out, indent=2))
