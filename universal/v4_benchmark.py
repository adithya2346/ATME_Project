"""Phase 3-5 — Fair benchmark comparing Global LightGBM, Global XGBoost, Single-Building XGBoost, and Lag-Free Cold-Start."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
import xgboost as xgb

from universal.classification import CATEGORIES
from universal.forecasting import (
    COLDSTART_FEATURE_COLUMNS,
    COLDSTART_MODEL_PATH,
    UNIVERSAL_FEATURE_COLUMNS,
    UNIVERSAL_MODEL_PATH,
    UNIVERSAL_RIDGE_PATH,
    UNIVERSAL_XGB_PATH,
    V4_COMPARISON_PATH,
    _select_disjoint_unseen_buildings,
    compute_forecast_metrics,
    compute_universal_features_for_building,
)
from universal.preprocessing import PROCESSED_DIR


def _latency_ms_per_10k(n_rows: int, elapsed_s: float) -> float:
    return round((elapsed_s * 1000.0) * (10_000.0 / max(n_rows, 1)), 2)


def train_and_benchmark_v4_models(
    *,
    canonical_path: Path = PROCESSED_DIR / "canonical_hourly.csv.gz",
    lgb_path: Path = UNIVERSAL_MODEL_PATH,
    ridge_path: Path = UNIVERSAL_RIDGE_PATH,
    xgb_out: Path = UNIVERSAL_XGB_PATH,
    coldstart_out: Path = COLDSTART_MODEL_PATH,
    comparison_out: Path = V4_COMPARISON_PATH,
) -> dict[str, Any]:
    """Train & benchmark Global XGBoost, Single-Building XGBoost, and Lag-Free Cold-Start vs frozen Global LightGBM."""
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

    train_parts: list[pd.DataFrame] = []
    val_parts: list[pd.DataFrame] = []
    seen_test_parts: list[pd.DataFrame] = []
    unseen_test_parts: list[pd.DataFrame] = []
    cold_train_parts: list[pd.DataFrame] = []
    cold_val_parts: list[pd.DataFrame] = []
    per_bld_frames: dict[str, tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, str]] = {}

    for bid, grp in canon.groupby("building_id", sort=True):
        cat = str(grp["building_category"].iloc[0])
        area = float(grp["floor_area_m2"].dropna().iloc[0]) if grp["floor_area_m2"].notna().any() else None
        feat_df = compute_universal_features_for_building(grp, building_category=cat, floor_area_m2=area)
        raw_temp = pd.to_numeric(
            grp.sort_values("timestamp_utc")["temperature_c"], errors="coerce"
        ).to_numpy(dtype=float)
        feat_df["temp_c"] = raw_temp
        valid = feat_df.dropna(subset=["energy_kwh", "scale_kwh", "lag_24", "lag_168"]).reset_index(drop=True)
        n = len(valid)
        if n < 500:
            continue

        if bid in unseen_buildings:
            split_idx = int(n * 0.70)
            unseen_test_parts.append(valid.iloc[split_idx:].copy())
        else:
            tr_end = int(n * 0.70)
            va_end = int(n * 0.85)
            tr_b = valid.iloc[:tr_end].copy()
            va_b = valid.iloc[tr_end + 192 : va_end].copy()
            te_b = valid.iloc[va_end + 192 :].copy()
            train_parts.append(tr_b)
            val_parts.append(va_b)
            seen_test_parts.append(te_b)
            cold_train_parts.append(tr_b)
            cold_val_parts.append(va_b)
            per_bld_frames[bid] = (tr_b, va_b, te_b, cat)

    train_df = pd.concat(train_parts, ignore_index=True)
    val_df = pd.concat(val_parts, ignore_index=True)
    seen_test_df = pd.concat(seen_test_parts, ignore_index=True)
    unseen_test_df = pd.concat(unseen_test_parts, ignore_index=True)

    feat_cols = list(UNIVERSAL_FEATURE_COLUMNS)
    y_train_ratio = np.clip(train_df["energy_kwh"].to_numpy(dtype=float) / train_df["scale_kwh"].to_numpy(dtype=float), 0.0, 10.0)
    y_val_ratio = np.clip(val_df["energy_kwh"].to_numpy(dtype=float) / val_df["scale_kwh"].to_numpy(dtype=float), 0.0, 10.0)

    # Load frozen Universal LightGBM & Ridge without overwriting them
    lgb_booster = lgb.Booster(model_str=lgb_path.read_text(encoding="utf-8").replace("\r\n", "\n"))
    ridge_model = joblib.load(ridge_path)

    # 1. Global XGBoost on exact same chronological split
    t0 = time.perf_counter()
    xgb_global = xgb.XGBRegressor(
        n_estimators=350,
        max_depth=6,
        learning_rate=0.05,
        subsample=0.85,
        colsample_bytree=0.85,
        objective="reg:absoluteerror",
        eval_metric="mae",
        early_stopping_rounds=30,
        random_state=42,
        n_jobs=4,
    )
    xgb_global.fit(
        train_df[feat_cols].astype(float),
        y_train_ratio,
        eval_set=[(val_df[feat_cols].astype(float), y_val_ratio)],
        verbose=False,
    )
    xgb_train_s = round(time.perf_counter() - t0, 2)
    xgb_out.parent.mkdir(parents=True, exist_ok=True)
    xgb_global.save_model(str(xgb_out))

    def _bench_global(split_df: pd.DataFrame) -> dict[str, Any]:
        yt = split_df["energy_kwh"].to_numpy(dtype=float)
        scales = split_df["scale_kwh"].to_numpy(dtype=float)
        bw = split_df["lag_168"].to_numpy(dtype=float)

        t_a = time.perf_counter()
        p_lgb = np.maximum(0.0, lgb_booster.predict(split_df[feat_cols]) * scales)
        lgb_lat = _latency_ms_per_10k(len(split_df), time.perf_counter() - t_a)

        t_b = time.perf_counter()
        p_xgb = np.maximum(0.0, xgb_global.predict(split_df[feat_cols].astype(float)) * scales)
        xgb_lat = _latency_ms_per_10k(len(split_df), time.perf_counter() - t_b)

        t_c = time.perf_counter()
        p_ridge = np.maximum(0.0, ridge_model.predict(split_df[feat_cols]) * scales)
        ridge_lat = _latency_ms_per_10k(len(split_df), time.perf_counter() - t_c)

        res = {
            "universal_lightgbm": {**compute_forecast_metrics(yt, p_lgb, bw), "latency_ms_per_10k": lgb_lat},
            "universal_xgboost": {**compute_forecast_metrics(yt, p_xgb, bw), "latency_ms_per_10k": xgb_lat},
            "universal_ridge": {**compute_forecast_metrics(yt, p_ridge, bw), "latency_ms_per_10k": ridge_lat},
            "baseline_prev_week": compute_forecast_metrics(yt, bw, bw),
        }
        return res

    seen_res = _bench_global(seen_test_df)
    unseen_res = _bench_global(unseen_test_df)

    # 2. Fair Single-Building XGBoost vs Global Models on exact per-building test windows
    # Evaluate 12 diverse seen buildings across all 4 domains (including UCI Household, UCI Steel, and Hog_education_Casandra)
    sample_bids: list[str] = []
    for preferred in ("UCI_Residential_House1", "UCI_Industrial_SteelPlant", "Hog_education_Casandra"):
        if preferred in per_bld_frames:
            sample_bids.append(preferred)
    for dom in CATEGORIES:
        dom_bids = [b for b, (_, _, _, c) in sorted(per_bld_frames.items()) if c == dom and b not in sample_bids]
        sample_bids.extend(dom_bids[:3])

    single_rows: list[dict[str, Any]] = []
    for bid in sample_bids:
        tr_b, va_b, te_b, cat = per_bld_frames[bid]
        t_s = time.perf_counter()
        sb_xgb = xgb.XGBRegressor(
            n_estimators=200,
            max_depth=4,
            learning_rate=0.05,
            subsample=0.85,
            colsample_bytree=0.85,
            objective="reg:absoluteerror",
            eval_metric="mae",
            early_stopping_rounds=25,
            random_state=42,
            n_jobs=2,
        )
        y_tr_raw = tr_b["energy_kwh"].to_numpy(dtype=float)
        y_va_raw = va_b["energy_kwh"].to_numpy(dtype=float)
        sb_xgb.fit(
            tr_b[feat_cols].astype(float),
            y_tr_raw,
            eval_set=[(va_b[feat_cols].astype(float), y_va_raw)],
            verbose=False,
        )
        sb_train_s = round(time.perf_counter() - t_s, 3)

        yt = te_b["energy_kwh"].to_numpy(dtype=float)
        sc = te_b["scale_kwh"].to_numpy(dtype=float)
        bw = te_b["lag_168"].to_numpy(dtype=float)
        m_sb = compute_forecast_metrics(yt, np.maximum(0.0, sb_xgb.predict(te_b[feat_cols].astype(float))), bw)
        m_gl = compute_forecast_metrics(yt, np.maximum(0.0, lgb_booster.predict(te_b[feat_cols]) * sc), bw)
        m_gx = compute_forecast_metrics(yt, np.maximum(0.0, xgb_global.predict(te_b[feat_cols].astype(float)) * sc), bw)
        m_bw = compute_forecast_metrics(yt, bw, bw)
        single_rows.append(
            {
                "building_id": bid,
                "domain": cat,
                "train_duration_s": sb_train_s,
                "single_building_xgboost": m_sb,
                "global_lightgbm": m_gl,
                "global_xgboost": m_gx,
                "baseline_prev_week": m_bw,
            }
        )

    def _avg_metric(rows: list[dict[str, Any]], key: str, metric: str) -> float | None:
        vals = [r[key][metric] for r in rows if r[key].get(metric) is not None]
        return None if not vals else round(float(np.mean(vals)), 4)

    single_summary = {
        "buildings_compared": len(single_rows),
        "single_building_xgboost_mean_wape": _avg_metric(single_rows, "single_building_xgboost", "wape"),
        "global_lightgbm_mean_wape": _avg_metric(single_rows, "global_lightgbm", "wape"),
        "global_xgboost_mean_wape": _avg_metric(single_rows, "global_xgboost", "wape"),
        "baseline_prev_week_mean_wape": _avg_metric(single_rows, "baseline_prev_week", "wape"),
        "unseen_zero_shot_note": (
            "Single-building XGBoost requires target building history and cannot predict on 0-history unseen buildings, "
            "where Global LightGBM / Global XGBoost or Lag-Free Cold-Start apply."
        ),
        "per_building": single_rows,
    }

    # 3. Genuine Lag-Free Cold-Start Model (0h history prior from domain + optional floor area + calendar + weather)
    cold_tr = pd.concat(cold_train_parts, ignore_index=True)
    cold_va = pd.concat(cold_val_parts, ignore_index=True)
    cold_cols = list(COLDSTART_FEATURE_COLUMNS)
    y_cold_tr = np.log1p(np.maximum(0.0, cold_tr["energy_kwh"].to_numpy(dtype=float)))
    y_cold_va = np.log1p(np.maximum(0.0, cold_va["energy_kwh"].to_numpy(dtype=float)))

    t_cs = time.perf_counter()
    dtr_cs = lgb.Dataset(cold_tr[cold_cols], label=y_cold_tr, categorical_feature=["domain_code"], free_raw_data=False)
    dva_cs = lgb.Dataset(cold_va[cold_cols], label=y_cold_va, reference=dtr_cs, categorical_feature=["domain_code"], free_raw_data=False)
    cold_booster = lgb.train(
        {
            "objective": "regression",
            "metric": "l1",
            "learning_rate": 0.05,
            "num_leaves": 31,
            "min_data_in_leaf": 100,
            "feature_fraction": 0.9,
            "seed": 42,
            "num_threads": 4,
            "deterministic": True,
            "verbosity": -1,
        },
        dtr_cs,
        num_boost_round=300,
        valid_sets=[dva_cs],
        callbacks=[lgb.early_stopping(stopping_rounds=30, verbose=False)],
    )
    cold_train_s = round(time.perf_counter() - t_cs, 2)
    cold_booster.save_model(str(coldstart_out))

    # Honest evaluation on unseen buildings: with floor_area AND without floor_area vs domain median heuristic
    domain_medians = cold_tr.groupby("building_category")["energy_kwh"].median().to_dict()
    yt_unseen = unseen_test_df["energy_kwh"].to_numpy(dtype=float)
    bw_unseen = unseen_test_df["lag_168"].to_numpy(dtype=float)

    p_cold_with_area = np.maximum(0.0, np.expm1(cold_booster.predict(unseen_test_df[cold_cols])))
    unseen_no_area = unseen_test_df[cold_cols].copy()
    unseen_no_area["log1p_area"] = np.nan
    unseen_no_area["temp_c"] = np.nan
    p_cold_no_meta = np.maximum(0.0, np.expm1(cold_booster.predict(unseen_no_area)))
    p_dom_median = unseen_test_df["building_category"].map(domain_medians).fillna(float(cold_tr["energy_kwh"].median())).to_numpy(dtype=float)

    cold_eval = {
        "train_duration_s": cold_train_s,
        "unseen_with_area_and_calendar": compute_forecast_metrics(yt_unseen, p_cold_with_area, bw_unseen),
        "unseen_domain_calendar_only_no_area": compute_forecast_metrics(yt_unseen, p_cold_no_meta, bw_unseen),
        "unseen_domain_median_baseline": compute_forecast_metrics(yt_unseen, p_dom_median, bw_unseen),
        "limitation": (
            "Without >=24h building meter lags, cold-start cannot observe tenant occupancy or HVAC equipment sizing beyond "
            "floor_area_m2 and category; accuracy improves substantially once >=24h and >=192h lags are ingested."
        ),
    }

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "protocol": "Same chronological split (70/15/15 w/ 192h isolation gap) on 56 seen & 16 unseen buildings",
        "training_durations_s": {
            "global_xgboost": xgb_train_s,
            "cold_start_lag_free": cold_train_s,
        },
        "artifacts": {
            "universal_lgbm_sha256": hashlib.sha256(lgb_path.read_bytes()).hexdigest(),
            "universal_xgb_sha256": hashlib.sha256(xgb_out.read_bytes()).hexdigest(),
            "coldstart_lgbm_sha256": hashlib.sha256(coldstart_out.read_bytes()).hexdigest(),
        },
        "seen_buildings_holdout": seen_res,
        "unseen_buildings_holdout": unseen_res,
        "single_building_vs_global": single_summary,
        "cold_start_unseen_evaluation": cold_eval,
    }
    comparison_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    out = train_and_benchmark_v4_models()
    print("Saved:", V4_COMPARISON_PATH)
    print("Seen WAPE:", {k: v["wape"] for k, v in out["seen_buildings_holdout"]["overall" if "overall" in out["seen_buildings_holdout"] else "universal_lightgbm"].items()} if "overall" in out["seen_buildings_holdout"] else {k: v["wape"] for k, v in out["seen_buildings_holdout"].items()})
    print("Unseen WAPE:", {k: v["wape"] for k, v in out["unseen_buildings_holdout"].items()})
    print("Single vs Global mean WAPE:", {k: out["single_building_vs_global"][k] for k in ("single_building_xgboost_mean_wape", "global_lightgbm_mean_wape", "global_xgboost_mean_wape")})
    print("Cold-start unseen MAE/WAPE (with area vs median):", out["cold_start_unseen_evaluation"]["unseen_with_area_and_calendar"], out["cold_start_unseen_evaluation"]["unseen_domain_median_baseline"])
