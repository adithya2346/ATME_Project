"""Phase A6 — Dedicated industrial energy forecasting, shift regimes & reactive power analytics."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd

from universal.datasets import REPO_ROOT
from universal.forecasting import (
    UNIVERSAL_FEATURE_COLUMNS,
    UniversalForecaster,
    compute_forecast_metrics,
    compute_universal_features_for_building,
)
from universal.preprocessing import PROCESSED_DIR

INDUSTRIAL_ARTIFACTS_DIR = REPO_ROOT / "universal" / "artifacts"
INDUSTRIAL_MODEL_PATH = INDUSTRIAL_ARTIFACTS_DIR / "industrial_lgbm.txt"
INDUSTRIAL_EVAL_PATH = INDUSTRIAL_ARTIFACTS_DIR / "industrial_evaluation.json"

ADVISORY_SAFETY_NOTICE = (
    "Industrial forecasts, shift usage analytics, and idle-load observations are strictly advisory "
    "decision support. Never connect automated shutoff or equipment control without an independently "
    "safety-certified industrial control system."
)


def compute_industrial_facility_analytics(
    hourly_df: pd.DataFrame,
    *,
    high_res_15m_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Compute shift-wise energy, idle baseload, peak demand kW vs kWh, and reactive stats when present."""
    if hourly_df.empty:
        return {"status": "NO_DATA", "advisory_notice": ADVISORY_SAFETY_NOTICE}

    work = hourly_df.copy()
    ts = pd.to_datetime(work["timestamp_utc"], utc=True)
    # Apply fixed timezone offset if present
    if "timezone" in work.columns and work["timezone"].notna().any():
        from universal.preprocessing import _bdg2_tz_offset_hours

        off = _bdg2_tz_offset_hours(str(work["timezone"].dropna().iloc[0]))
        ts_local = ts + pd.to_timedelta(off, unit="h")
    else:
        ts_local = ts
    work["local_hour"] = ts_local.dt.hour
    work["kwh"] = pd.to_numeric(work["energy_kwh"], errors="coerce")
    work["kw_avg"] = pd.to_numeric(work.get("average_power_kw", work["kwh"]), errors="coerce")
    valid = work.dropna(subset=["kwh"]).copy()

    # Standard 3 industrial 8-hour shifts derived strictly from local clock hours
    shift_labels = np.where(
        valid["local_hour"].between(8, 15),
        "Day_Shift_08_16",
        np.where(valid["local_hour"].between(16, 23), "Evening_Shift_16_24", "Night_Shift_00_08"),
    )
    valid["shift"] = shift_labels
    shift_stats: dict[str, dict[str, float]] = {}
    for s_name, grp in valid.groupby("shift"):
        shift_stats[str(s_name)] = {
            "hours": int(len(grp)),
            "total_kwh": round(float(grp["kwh"].sum()), 2),
            "mean_hourly_kwh": round(float(grp["kwh"].mean()), 2),
            "peak_hourly_avg_kw": round(float(grp["kw_avg"].max()), 2),
        }

    p10 = float(np.percentile(valid["kwh"], 10))
    idle_analysis: dict[str, Any] = {
        "baseload_p10_kwh": round(p10, 2),
        "mean_kwh": round(float(valid["kwh"].mean()), 2),
        "peak_interval_avg_kw": round(float(valid["kw_avg"].max()), 2),
        "total_energy_kwh": round(float(valid["kwh"].sum()), 2),
        "baseload_to_mean_ratio": round(p10 / max(float(valid["kwh"].mean()), 1e-6), 3),
    }

    regime_summary: dict[str, Any] | None = None
    reactive_summary: dict[str, Any] | None = None
    production_intensity_status = "UNAVAILABLE (no quantitative production output mass/units column measured)"

    if high_res_15m_df is not None and not high_res_15m_df.empty:
        if "Load_Type" in high_res_15m_df.columns:
            regimes = {}
            for lt, lgrp in high_res_15m_df.groupby("Load_Type"):
                e = pd.to_numeric(lgrp["Usage_kWh"], errors="coerce").dropna()
                regimes[str(lt)] = {
                    "intervals_15m": int(len(e)),
                    "total_kwh": round(float(e.sum()), 2),
                    "mean_15m_kwh": round(float(e.mean()), 2),
                    "implied_mean_kw": round(float(e.mean() * 4.0), 2),
                }
            regime_summary = regimes
            production_intensity_status = "QUALITATIVE_REGIME_ONLY (Load_Type Light/Medium/Maximum available; tonnage unavailable)"

        if "Lagging_Current_Reactive.Power_kVarh" in high_res_15m_df.columns:
            lag_q = pd.to_numeric(high_res_15m_df["Lagging_Current_Reactive.Power_kVarh"], errors="coerce").dropna()
            lead_q = pd.to_numeric(high_res_15m_df.get("Leading_Current_Reactive_Power_kVarh"), errors="coerce").dropna()
            pf = pd.to_numeric(high_res_15m_df.get("Lagging_Current_Power_Factor"), errors="coerce").dropna()
            reactive_summary = {
                "mean_lagging_kvarh_per_15m": round(float(lag_q.mean()), 3),
                "mean_leading_kvarh_per_15m": round(float(lead_q.mean()), 3) if not lead_q.empty else None,
                "mean_lagging_power_factor_pct": round(float(pf.mean()), 2) if not pf.empty else None,
            }

    return {
        "building_id": str(valid["building_id"].iloc[0]) if "building_id" in valid.columns else "unknown",
        "energy_vs_power_note": "Distinguishes integrated interval energy (kWh) from interval-average demand (kW). Instantaneous sub-second peak demand is not measured.",
        "shift_breakdown": shift_stats,
        "load_summary": idle_analysis,
        "operating_regimes": regime_summary,
        "reactive_power_summary": reactive_summary,
        "production_intensity_status": production_intensity_status,
        "advisory_notice": ADVISORY_SAFETY_NOTICE,
    }


def train_and_evaluate_industrial_model(
    *,
    canonical_path: Path = PROCESSED_DIR / "canonical_hourly.csv.gz",
    high_res_steel_path: Path = PROCESSED_DIR / "uci_steel_15min.csv.gz",
    model_out: Path = INDUSTRIAL_MODEL_PATH,
    eval_out: Path = INDUSTRIAL_EVAL_PATH,
) -> dict[str, Any]:
    """Train dedicated industrial LightGBM vs General Universal Model across industrial cohort."""
    canon = pd.read_csv(canonical_path, low_memory=False)
    ind = canon[canon["building_category"] == "Industrial"].copy()
    global_fc = UniversalForecaster()
    global_booster = global_fc._get_booster()

    tr_parts, va_parts, te_parts = [], [], []
    for _bid, grp in ind.groupby("building_id", sort=True):
        area = float(grp["floor_area_m2"].dropna().iloc[0]) if grp["floor_area_m2"].notna().any() else None
        feat = compute_universal_features_for_building(grp, building_category="Industrial", floor_area_m2=area)
        valid = feat.dropna(subset=["energy_kwh", "scale_kwh", "lag_24", "lag_168"]).reset_index(drop=True)
        n = len(valid)
        if n < 500:
            continue
        tr_end = int(n * 0.70)
        va_end = int(n * 0.85)
        tr_parts.append(valid.iloc[:tr_end].copy())
        va_parts.append(valid.iloc[tr_end + 192 : va_end].copy())
        te_parts.append(valid.iloc[va_end + 192 :].copy())

    train_df = pd.concat(tr_parts, ignore_index=True)
    val_df = pd.concat(va_parts, ignore_index=True)
    test_df = pd.concat(te_parts, ignore_index=True)

    feat_cols = list(UNIVERSAL_FEATURE_COLUMNS)
    y_tr = np.clip(train_df["energy_kwh"].to_numpy(float) / train_df["scale_kwh"].to_numpy(float), 0.0, 10.0)
    y_va = np.clip(val_df["energy_kwh"].to_numpy(float) / val_df["scale_kwh"].to_numpy(float), 0.0, 10.0)

    dtrain = lgb.Dataset(train_df[feat_cols], label=y_tr, free_raw_data=False)
    dval = lgb.Dataset(val_df[feat_cols], label=y_va, reference=dtrain, free_raw_data=False)
    booster = lgb.train(
        {
            "objective": "regression",
            "metric": "l1",
            "learning_rate": 0.05,
            "num_leaves": 31,
            "min_data_in_leaf": 30,
            "seed": 42,
            "deterministic": True,
            "verbosity": -1,
        },
        dtrain,
        num_boost_round=400,
        valid_sets=[dval],
        callbacks=[lgb.early_stopping(stopping_rounds=30, verbose=False)],
    )

    model_out.parent.mkdir(parents=True, exist_ok=True)
    booster.save_model(str(model_out))

    scales = test_df["scale_kwh"].to_numpy(float)
    y_true = test_df["energy_kwh"].to_numpy(float)
    pred_ind = np.maximum(0.0, booster.predict(test_df[feat_cols]) * scales)
    pred_glob = np.maximum(0.0, global_booster.predict(test_df[feat_cols]) * scales)
    pred_week = test_df["lag_168"].to_numpy(float)

    steel_hr = pd.read_csv(high_res_steel_path, compression="gzip") if high_res_steel_path.exists() else None
    steel_analytics = compute_industrial_facility_analytics(
        ind[ind["building_id"] == "UCI_Industrial_SteelPlant"], high_res_15m_df=steel_hr
    )

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "industrial_facilities": int(ind["building_id"].nunique()),
        "test_rows": int(len(test_df)),
        "industrial_specific_model": compute_forecast_metrics(y_true, pred_ind, pred_week),
        "universal_global_model": compute_forecast_metrics(y_true, pred_glob, pred_week),
        "baseline_prev_week": compute_forecast_metrics(y_true, pred_week, pred_week),
        "uci_steel_analytics": steel_analytics,
        "artifact_sha256": hashlib.sha256(model_out.read_bytes()).hexdigest(),
        "advisory_notice": ADVISORY_SAFETY_NOTICE,
    }
    eval_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(train_and_evaluate_industrial_model(), indent=2))
