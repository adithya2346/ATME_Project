"""Phase 2: XGBoost Energy Consumption Forecasting Optimization & Validation (Two-Stage Residual Booster)."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.model_selection import ParameterSampler

from universal.forecasting import (
    REPO_ROOT,
    UNIVERSAL_FEATURE_COLUMNS,
    UNIVERSAL_XGB_PATH,
    XGB_OPTIMIZED_FEATURE_COLUMNS,
    compute_forecast_metrics,
    compute_universal_features_for_building,
)
from universal.preprocessing import preprocess_uci_steel

RESIDUAL_XGB_PATH = REPO_ROOT / "universal" / "artifacts" / "universal_xgb_residual.json"
REPORT_PATH = REPO_ROOT / "universal" / "artifacts" / "xgb_optimization_report.json"


def load_real_hourly_cohort() -> pd.DataFrame:
    """Load real BDG2 Education + UCI Steel Industrial + UCI Household Residential."""
    clean = pd.read_csv(REPO_ROOT / "data" / "clean.csv")
    meta = pd.read_csv(REPO_ROOT / "data" / "raw" / "metadata.csv")
    sqm_map = meta.set_index("building_id")["sqm"].to_dict()

    frames: list[pd.DataFrame] = []
    for bid, g in clean.groupby("building_id"):
        ts_utc = pd.to_datetime(g["timestamp"], utc=True) + pd.Timedelta(hours=6)
        frames.append(
            pd.DataFrame(
                {
                    "building_id": bid,
                    "building_category": "Education",
                    "timestamp_utc": ts_utc.dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "timezone": "US/Central",
                    "energy_kwh": g["kwh"].astype(float),
                    "temperature_c": g["temp_c"].astype(float),
                    "floor_area_m2": float(sqm_map.get(bid, np.nan)),
                }
            )
        )

    steel_df, _ = preprocess_uci_steel()
    frames.append(
        steel_df[
            [
                "building_id",
                "building_category",
                "timestamp_utc",
                "timezone",
                "energy_kwh",
                "temperature_c",
                "floor_area_m2",
            ]
        ]
    )

    hh_txt = REPO_ROOT / "data" / "external" / "household_power_consumption.txt"
    if hh_txt.exists() and hh_txt.stat().st_size > 1024:
        from universal.preprocessing import preprocess_uci_household

        hh_df, _ = preprocess_uci_household()
        frames.append(
            hh_df[
                [
                    "building_id",
                    "building_category",
                    "timestamp_utc",
                    "timezone",
                    "energy_kwh",
                    "temperature_c",
                    "floor_area_m2",
                ]
            ]
        )

    return pd.concat(frames, ignore_index=True)


def build_chronological_splits(canon: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Strict 70/15/15 chronological split per building with 192h isolation gap."""
    train_parts, val_parts, test_parts = [], [], []
    for bid, grp in canon.groupby("building_id", sort=True):
        cat = str(grp["building_category"].iloc[0])
        area = float(grp["floor_area_m2"].dropna().iloc[0]) if grp["floor_area_m2"].notna().any() else None
        feat_df = compute_universal_features_for_building(grp, building_category=cat, floor_area_m2=area)
        valid = feat_df.dropna(subset=["energy_kwh", "scale_kwh", "lag_24", "lag_168"]).reset_index(drop=True)
        n = len(valid)
        if n < 500:
            continue
        tr_end = int(n * 0.70)
        va_end = int(n * 0.85)
        train_parts.append(valid.iloc[:tr_end].copy())
        val_parts.append(valid.iloc[tr_end + 192 : va_end].copy())
        test_parts.append(valid.iloc[va_end + 192 :].copy())
    return (
        pd.concat(train_parts, ignore_index=True),
        pd.concat(val_parts, ignore_index=True),
        pd.concat(test_parts, ignore_index=True),
    )


def optimize_xgboost() -> dict[str, Any]:
    canon = load_real_hourly_cohort()
    train_df, val_df, test_df = build_chronological_splits(canon)

    base_model = xgb.XGBRegressor()
    base_model.load_model(str(UNIVERSAL_XGB_PATH))
    base_cols = list(UNIVERSAL_FEATURE_COLUMNS)
    opt_cols = list(XGB_OPTIMIZED_FEATURE_COLUMNS)

    bm_tr = base_model.predict(train_df[base_cols].astype(float))
    bm_va = base_model.predict(val_df[base_cols].astype(float))

    t0 = time.perf_counter()
    bm_te = base_model.predict(test_df[base_cols].astype(float))
    base_test_pred = np.maximum(0.0, bm_te * test_df["scale_kwh"].to_numpy(float))
    base_inf_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    y_test = test_df["energy_kwh"].to_numpy(float)
    bw_test = test_df["lag_168"].to_numpy(float)
    baseline_metrics = compute_forecast_metrics(y_test, base_test_pred, bw_test)

    X_tr = train_df[opt_cols].astype(float).to_numpy()
    y_tr_ratio = np.clip(train_df["energy_kwh"].to_numpy(float) / train_df["scale_kwh"].to_numpy(float), 0.0, 10.0)
    y_tr_resid = y_tr_ratio - bm_tr
    scale_tr = train_df["scale_kwh"].to_numpy(float)
    y_tr_kwh = train_df["energy_kwh"].to_numpy(float)

    bld_counts = train_df["building_id"].map(train_df["building_id"].value_counts()).to_numpy(float)
    sw_tr = np.sqrt(np.clip(scale_tr, 1.0, 1000.0)) * (len(train_df) / (bld_counts * train_df["building_id"].nunique()))

    X_va = val_df[opt_cols].astype(float).to_numpy()
    y_va_ratio = np.clip(val_df["energy_kwh"].to_numpy(float) / val_df["scale_kwh"].to_numpy(float), 0.0, 10.0)
    y_va_resid = y_va_ratio - bm_va
    scale_va = val_df["scale_kwh"].to_numpy(float)
    y_va_kwh = val_df["energy_kwh"].to_numpy(float)

    # 3-fold per-building chronological CV
    cv_folds: list[tuple[np.ndarray, np.ndarray]] = []
    bld_indices = [np.where(train_df["building_id"].to_numpy() == bid)[0] for bid in sorted(train_df["building_id"].unique())]
    for fold in range(3):
        tr_idx_parts, va_idx_parts = [], []
        frac_tr = 0.50 + fold * 0.15
        frac_va = frac_tr + 0.15
        for idx_arr in bld_indices:
            c_tr = int(len(idx_arr) * frac_tr)
            c_va = int(len(idx_arr) * frac_va)
            tr_idx_parts.append(idx_arr[:c_tr])
            va_idx_parts.append(idx_arr[c_tr + 48 : c_va])
        cv_folds.append((np.concatenate(tr_idx_parts), np.concatenate(va_idx_parts)))

    param_dist = {
        "max_depth": [2, 3, 4],
        "learning_rate": [0.005, 0.01, 0.02],
        "n_estimators": [200, 350, 500],
        "min_child_weight": [10, 20, 40],
        "subsample": [0.75, 0.85],
        "colsample_bytree": [0.70, 0.85],
        "reg_alpha": [0.5, 1.0, 2.0],
        "reg_lambda": [5.0, 10.0, 20.0],
        "objective": ["reg:absoluteerror", "reg:pseudohubererror"],
    }
    candidates = list(ParameterSampler(param_dist, n_iter=15, random_state=42))

    best_cv_mae = float("inf")
    best_params: dict[str, Any] = {}
    t_search_start = time.perf_counter()

    for params in candidates:
        fold_maes = []
        for tr_idx, cv_idx in cv_folds:
            m = xgb.XGBRegressor(
                **params,
                eval_metric="mae",
                early_stopping_rounds=25,
                random_state=42,
                n_jobs=4,
            )
            m.fit(
                X_tr[tr_idx],
                y_tr_resid[tr_idx],
                sample_weight=sw_tr[tr_idx],
                eval_set=[(X_tr[cv_idx], y_tr_resid[cv_idx])],
                verbose=False,
            )
            pred_kwh = np.maximum(0.0, (bm_tr[cv_idx] + m.predict(X_tr[cv_idx])) * scale_tr[cv_idx])
            fold_maes.append(float(np.mean(np.abs(y_tr_kwh[cv_idx] - pred_kwh))))
        mean_cv_mae = float(np.mean(fold_maes))
        if mean_cv_mae < best_cv_mae:
            best_cv_mae = mean_cv_mae
            best_params = dict(params)

    search_time_s = round(time.perf_counter() - t_search_start, 2)

    t_fit_start = time.perf_counter()
    res_model = xgb.XGBRegressor(
        **best_params,
        eval_metric="mae",
        early_stopping_rounds=25,
        random_state=42,
        n_jobs=4,
    )
    res_model.fit(
        train_df[opt_cols].astype(float),
        y_tr_resid,
        sample_weight=sw_tr,
        eval_set=[(val_df[opt_cols].astype(float), y_va_resid)],
        verbose=False,
    )
    train_time_s = round(time.perf_counter() - t_fit_start, 2)

    val_pred_kwh = np.maximum(0.0, (bm_va + res_model.predict(val_df[opt_cols].astype(float))) * scale_va)
    val_metrics = compute_forecast_metrics(y_va_kwh, val_pred_kwh, val_df["lag_168"].to_numpy(float))
    base_val_pred_kwh = np.maximum(0.0, bm_va * scale_va)
    baseline_val_metrics = compute_forecast_metrics(y_va_kwh, base_val_pred_kwh, val_df["lag_168"].to_numpy(float))

    t_inf = time.perf_counter()
    bm_te_inf = base_model.predict(test_df[base_cols].astype(float))
    res_te_inf = res_model.predict(test_df[opt_cols].astype(float))
    opt_test_pred = np.maximum(0.0, (bm_te_inf + res_te_inf) * test_df["scale_kwh"].to_numpy(float))
    opt_inf_ms = round((time.perf_counter() - t_inf) * 1000.0, 2)
    optimized_metrics = compute_forecast_metrics(y_test, opt_test_pred, bw_test)

    per_building = {}
    for bid in sorted(test_df["building_id"].unique()):
        mask = test_df["building_id"] == bid
        yb = y_test[mask]
        bwb = bw_test[mask]
        per_building[str(bid)] = {
            "baseline": compute_forecast_metrics(yb, base_test_pred[mask], bwb),
            "optimized": compute_forecast_metrics(yb, opt_test_pred[mask], bwb),
        }

    importances = sorted(
        [
            {"feature": f, "importance": round(float(imp), 6)}
            for f, imp in zip(opt_cols, res_model.feature_importances_)
        ],
        key=lambda x: x["importance"],
        reverse=True,
    )

    # Promote on validation metrics only (never select/promote on test_df)
    promoted = (
        val_metrics["mae"] < baseline_val_metrics["mae"]
        and val_metrics["rmse"] <= baseline_val_metrics["rmse"]
    )
    if promoted:
        res_model.save_model(str(RESIDUAL_XGB_PATH))

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "buildings": sorted(canon["building_id"].unique().tolist()),
        "split_rows": {"train": len(train_df), "val": len(val_df), "test": len(test_df)},
        "search_time_s": search_time_s,
        "final_train_time_s": train_time_s,
        "best_cv_mae_kwh": round(best_cv_mae, 4),
        "best_params": best_params,
        "best_iteration": int(getattr(res_model, "best_iteration", best_params["n_estimators"])),
        "promoted_to_production": promoted,
        "baseline_test_metrics": {**baseline_metrics, "inference_ms": base_inf_ms},
        "optimized_val_metrics": val_metrics,
        "optimized_test_metrics": {**optimized_metrics, "inference_ms": opt_inf_ms},
        "per_building_test": per_building,
        "top_15_features": importances[:15],
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = optimize_xgboost()
    print("Promoted:", rep["promoted_to_production"])
    print("Best params:", rep["best_params"])
    print("Baseline test:", rep["baseline_test_metrics"])
    print("Optimized test:", rep["optimized_test_metrics"])
    print("Top 10 features:", [f["feature"] for f in rep["top_15_features"][:10]])
