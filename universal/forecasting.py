"""Phase A4 — Universal scale-normalized day-ahead forecasting and unseen-building evaluation."""

from __future__ import annotations

import hashlib
import json
import math
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from universal.classification import CATEGORIES
from universal.datasets import REPO_ROOT
from universal.preprocessing import PROCESSED_DIR

UNIVERSAL_ARTIFACTS_DIR = REPO_ROOT / "universal" / "artifacts"
UNIVERSAL_MODEL_PATH = UNIVERSAL_ARTIFACTS_DIR / "universal_lgbm.txt"
UNIVERSAL_XGB_PATH = UNIVERSAL_ARTIFACTS_DIR / "universal_xgb.json"
UNIVERSAL_XGB_RESIDUAL_PATH = UNIVERSAL_ARTIFACTS_DIR / "universal_xgb_residual.json"
COLDSTART_MODEL_PATH = UNIVERSAL_ARTIFACTS_DIR / "coldstart_lgbm.txt"
UNIVERSAL_RIDGE_PATH = UNIVERSAL_ARTIFACTS_DIR / "universal_ridge.joblib"
UNIVERSAL_META_PATH = UNIVERSAL_ARTIFACTS_DIR / "universal_meta.json"
UNIVERSAL_EVAL_PATH = UNIVERSAL_ARTIFACTS_DIR / "universal_evaluation.json"
V4_COMPARISON_PATH = UNIVERSAL_ARTIFACTS_DIR / "v4_model_comparison.json"

COLDSTART_FEATURE_COLUMNS: tuple[str, ...] = (
    "domain_code",
    "hour_sin",
    "hour_cos",
    "weekday_sin",
    "weekday_cos",
    "weekend",
    "month_sin",
    "month_cos",
    "log1p_area",
    "temp_c",
)

DOMAIN_CODE_MAP: dict[str, int] = {
    "Residential": 0,
    "Commercial": 1,
    "Education": 2,
    "Industrial": 3,
    "Unknown": -1,
}

UNIVERSAL_FEATURE_COLUMNS: tuple[str, ...] = (
    "domain_code",
    "hour_sin",
    "hour_cos",
    "weekday_sin",
    "weekday_cos",
    "weekend",
    "month_sin",
    "month_cos",
    "log1p_scale",
    "lag_24_norm",
    "lag_48_norm",
    "lag_72_norm",
    "lag_168_norm",
    "lag_336_norm",
    "mean_24_norm",
    "std_24_norm",
    "mean_72_norm",
    "std_168_norm",
    "temp_lag_24",
    "temp_diff_24",
    "log1p_area",
)

XGB_OPTIMIZED_FEATURE_COLUMNS: tuple[str, ...] = UNIVERSAL_FEATURE_COLUMNS + (
    "lag_504_norm",
    "seasonal_3w_median_norm",
    "ratio_24_168",
    "diff_24_168_norm",
    "max_24_norm",
    "min_24_norm",
    "hour_sin_weekend",
    "hour_cos_weekend",
    "cdd_lag_24",
    "hdd_lag_24",
    "doy_sin",
    "doy_cos",
)

MIN_WARMUP_HOURS = 192
MIN_SCALE_KWH = 0.25


def _domain_code(category: str | None) -> int:
    if not category:
        return -1
    return DOMAIN_CODE_MAP.get(category.strip(), -1)


def compute_universal_features_for_building(
    df_bld: pd.DataFrame,
    *,
    building_category: str = "Unknown",
    floor_area_m2: float | None = None,
) -> pd.DataFrame:
    """Build strictly causal day-ahead (`<= 23:00` prior origin) universal features for one series.

    Expects hourly sorted frame with `timestamp_utc`, `energy_kwh`, optional `temperature_c`, `timezone`.
    Features at target time `t` only look back `>= 24h` (`lag_24`..`lag_336`) so an entire 24h calendar batch
    is leakage-free relative to its `t - 24h..1h` origin!
    """
    work = df_bld.sort_values("timestamp_utc").reset_index(drop=True).copy()
    ts_utc = pd.to_datetime(work["timestamp_utc"], utc=True)

    # Approximate local solar hour/weekday cleanly when fixed offset/timezone exists
    local_hours = ts_utc.dt.hour
    local_dow = ts_utc.dt.dayofweek
    if "timezone" in work.columns and work["timezone"].notna().any():
        tz_str = str(work["timezone"].dropna().iloc[0])
        from universal.preprocessing import _bdg2_tz_offset_hours

        off = _bdg2_tz_offset_hours(tz_str)
        local_ts = ts_utc + pd.to_timedelta(off, unit="h")
        local_hours = local_ts.dt.hour
        local_dow = local_ts.dt.dayofweek
        months = local_ts.dt.month
        doys = local_ts.dt.dayofyear
    else:
        months = ts_utc.dt.month
        doys = ts_utc.dt.dayofyear

    kwh = pd.to_numeric(work["energy_kwh"], errors="coerce").astype(float)
    temp = (
        pd.to_numeric(work["temperature_c"], errors="coerce").astype(float)
        if "temperature_c" in work.columns
        else pd.Series(np.nan, index=work.index)
    )

    # Every lagged series shifts by >= 24 hours so batch targets [origin+1 .. origin+24] never leak target day!
    base_24 = kwh.shift(24)
    mean_168 = base_24.rolling(168, min_periods=72).mean()
    scale = np.maximum(mean_168.to_numpy(dtype=float), MIN_SCALE_KWH)

    lag_24 = kwh.shift(24).to_numpy(dtype=float)
    lag_48 = kwh.shift(48).to_numpy(dtype=float)
    lag_72 = kwh.shift(72).to_numpy(dtype=float)
    lag_168 = kwh.shift(168).to_numpy(dtype=float)
    lag_336 = kwh.shift(336).to_numpy(dtype=float)
    lag_504 = kwh.shift(504).to_numpy(dtype=float)

    mean_24 = base_24.rolling(24, min_periods=12).mean().to_numpy(dtype=float)
    std_24 = base_24.rolling(24, min_periods=12).std().fillna(0.0).to_numpy(dtype=float)
    max_24 = base_24.rolling(24, min_periods=12).max().to_numpy(dtype=float)
    min_24 = base_24.rolling(24, min_periods=12).min().to_numpy(dtype=float)
    mean_72 = base_24.rolling(72, min_periods=24).mean().to_numpy(dtype=float)
    std_168 = base_24.rolling(168, min_periods=72).std().fillna(0.0).to_numpy(dtype=float)

    area_val = np.log1p(float(floor_area_m2)) if (floor_area_m2 is not None and math.isfinite(floor_area_m2) and floor_area_m2 > 0) else np.nan
    temp_lag_24 = temp.shift(24).to_numpy(dtype=float)
    temp_diff_24 = (temp.shift(24) - temp.shift(48)).to_numpy(dtype=float)
    cdd_lag_24 = np.where(np.isfinite(temp_lag_24), np.maximum(temp_lag_24 - 22.0, 0.0), np.nan)
    hdd_lag_24 = np.where(np.isfinite(temp_lag_24), np.maximum(18.0 - temp_lag_24, 0.0), np.nan)

    # Seasonal 3-week median baseline (for baseline benchmark and normalized ratio fallback)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        med_3w = np.nanmedian(np.vstack([lag_168, lag_336, lag_504]), axis=0)

    hour_sin_arr = np.sin(2.0 * np.pi * local_hours.to_numpy(dtype=float) / 24.0)
    hour_cos_arr = np.cos(2.0 * np.pi * local_hours.to_numpy(dtype=float) / 24.0)
    weekend_arr = (local_dow.to_numpy(dtype=int) >= 5).astype(float)

    out = pd.DataFrame(
        {
            "building_id": work["building_id"] if "building_id" in work.columns else "unknown",
            "building_category": building_category,
            "timestamp_utc": work["timestamp_utc"],
            "local_hour": local_hours.to_numpy(dtype=int),
            "energy_kwh": kwh.to_numpy(dtype=float),
            "scale_kwh": scale,
            "lag_24": lag_24,
            "lag_168": lag_168,
            "seasonal_3w_median": med_3w,
            "domain_code": float(_domain_code(building_category)),
            "hour_sin": hour_sin_arr,
            "hour_cos": hour_cos_arr,
            "weekday_sin": np.sin(2.0 * np.pi * local_dow.to_numpy(dtype=float) / 7.0),
            "weekday_cos": np.cos(2.0 * np.pi * local_dow.to_numpy(dtype=float) / 7.0),
            "weekend": weekend_arr,
            "month_sin": np.sin(2.0 * np.pi * months.to_numpy(dtype=float) / 12.0),
            "month_cos": np.cos(2.0 * np.pi * months.to_numpy(dtype=float) / 12.0),
            "log1p_scale": np.log1p(scale),
            "lag_24_norm": lag_24 / scale,
            "lag_48_norm": lag_48 / scale,
            "lag_72_norm": lag_72 / scale,
            "lag_168_norm": lag_168 / scale,
            "lag_336_norm": lag_336 / scale,
            "mean_24_norm": mean_24 / scale,
            "std_24_norm": std_24 / scale,
            "mean_72_norm": mean_72 / scale,
            "std_168_norm": std_168 / scale,
            "temp_lag_24": temp_lag_24,
            "temp_diff_24": temp_diff_24,
            "log1p_area": area_val,
            "lag_504_norm": lag_504 / scale,
            "seasonal_3w_median_norm": med_3w / scale,
            "ratio_24_168": (lag_24 + 0.1) / (lag_168 + 0.1),
            "diff_24_168_norm": (lag_24 - lag_168) / scale,
            "max_24_norm": max_24 / scale,
            "min_24_norm": min_24 / scale,
            "hour_sin_weekend": hour_sin_arr * weekend_arr,
            "hour_cos_weekend": hour_cos_arr * weekend_arr,
            "cdd_lag_24": cdd_lag_24,
            "hdd_lag_24": hdd_lag_24,
            "doy_sin": np.sin(2.0 * np.pi * doys.to_numpy(dtype=float) / 365.25),
            "doy_cos": np.cos(2.0 * np.pi * doys.to_numpy(dtype=float) / 365.25),
        }
    )
    return out


def compute_forecast_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_baseline_week: np.ndarray | None = None,
) -> dict[str, Any]:
    """Compute honest regression + multi-scale energy metrics handling zero loads safely."""
    valid = np.isfinite(y_true) & np.isfinite(y_pred)
    if not valid.any():
        return {"rows": 0, "mae": None, "rmse": None, "wape": None, "smape": None, "mape_pos": None, "mase": None}

    yt = y_true[valid]
    yp = np.maximum(0.0, y_pred[valid])
    err = yt - yp
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err ** 2)))
    mean_true = float(np.mean(yt))
    nrmse = float(rmse / mean_true * 100.0) if abs(mean_true) > 1e-6 else None
    ss_tot = float(np.sum((yt - mean_true) ** 2))
    r2 = float(1.0 - np.sum(err ** 2) / ss_tot) if ss_tot > 1e-9 else None
    sum_true = float(np.sum(np.abs(yt)))
    wape = float(np.sum(np.abs(err)) / sum_true * 100.0) if sum_true > 1e-6 else None
    denom = np.abs(yt) + np.abs(yp)
    smape_arr = np.where(denom > 1e-6, 200.0 * np.abs(err) / denom, 0.0)
    smape = float(np.mean(smape_arr))

    pos_mask = yt > 0.1
    mape_pos = float(np.mean(np.abs(yt[pos_mask] - yp[pos_mask]) / yt[pos_mask] * 100.0)) if pos_mask.any() else None
    zero_rows = int((yt <= 1e-6).sum())

    mase = None
    if y_baseline_week is not None:
        bw = y_baseline_week[valid]
        bw_ok = np.isfinite(bw)
        if bw_ok.any():
            base_mae = float(np.mean(np.abs(yt[bw_ok] - bw[bw_ok])))
            if base_mae > 1e-6:
                mase = float(mae / base_mae)

    return {
        "rows": int(valid.sum()),
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "nrmse": None if nrmse is None else round(nrmse, 3),
        "r2": None if r2 is None else round(r2, 4),
        "wape": None if wape is None else round(wape, 3),
        "smape": round(smape, 3),
        "mape_pos": None if mape_pos is None else round(mape_pos, 3),
        "zero_actual_rows": zero_rows,
        "mase": None if mase is None else round(mase, 4),
    }


def _select_disjoint_unseen_buildings(canon: pd.DataFrame) -> set[str]:
    """Deterministically select building-disjoint unseen test cohort across all 4 domains."""
    hog_protected = {"Hog_education_Casandra", "Hog_education_Donnie", "Hog_education_Jewel"}
    unseen_targets = {"Residential": 4, "Commercial": 5, "Education": 4, "Industrial": 3}
    chosen: set[str] = set()
    for cat, count in unseen_targets.items():
        # Prefer BDG2 buildings so UCI single-facility unique datasets train/chronologically-test cleanly,
        # OR hold out real BDG2 facilities across sites while never selecting Hog benchmark trio.
        pool = sorted(
            set(
                canon[
                    (canon["building_category"] == cat)
                    & (~canon["building_id"].isin(hog_protected))
                    & (~canon["dataset_id"].isin(["uci_household_power", "uci_steel_industry"]))
                ]["building_id"].unique()
            )
        )
        # Take from tail alphabetically cleanly
        chosen.update(pool[-count:])
    return chosen


def train_and_evaluate_universal_models(
    *,
    canonical_path: Path = PROCESSED_DIR / "canonical_hourly.csv.gz",
    model_out: Path = UNIVERSAL_MODEL_PATH,
    ridge_out: Path = UNIVERSAL_RIDGE_PATH,
    meta_out: Path = UNIVERSAL_META_PATH,
    eval_out: Path = UNIVERSAL_EVAL_PATH,
) -> dict[str, Any]:
    """Train Universal LightGBM & Ridge on seen buildings (chronological split) and test on unseen buildings."""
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

    for bid, grp in canon.groupby("building_id", sort=True):
        cat = str(grp["building_category"].iloc[0])
        area = float(grp["floor_area_m2"].dropna().iloc[0]) if grp["floor_area_m2"].notna().any() else None
        feat_df = compute_universal_features_for_building(grp, building_category=cat, floor_area_m2=area)
        # Keep rows with valid target AND minimum warmup (scale_kwh & lag_168 non-null)
        valid = feat_df.dropna(subset=["energy_kwh", "scale_kwh", "lag_24", "lag_168"]).reset_index(drop=True)
        n = len(valid)
        if n < 500:
            continue

        if bid in unseen_buildings:
            # Evaluate untouched last 30% of unseen building series
            split_idx = int(n * 0.70)
            unseen_test_parts.append(valid.iloc[split_idx:].copy())
        else:
            tr_end = int(n * 0.70)
            va_end = int(n * 0.85)
            # Leave explicit 192h chronological gap before validation & test so lag windows stay clean across boundaries!
            train_parts.append(valid.iloc[:tr_end].copy())
            val_parts.append(valid.iloc[tr_end + 192 : va_end].copy())
            seen_test_parts.append(valid.iloc[va_end + 192 :].copy())

    train_df = pd.concat(train_parts, ignore_index=True)
    val_df = pd.concat(val_parts, ignore_index=True)
    seen_test_df = pd.concat(seen_test_parts, ignore_index=True)
    unseen_test_df = pd.concat(unseen_test_parts, ignore_index=True)

    feat_cols = list(UNIVERSAL_FEATURE_COLUMNS)
    y_train_ratio = np.clip(train_df["energy_kwh"].to_numpy(dtype=float) / train_df["scale_kwh"].to_numpy(dtype=float), 0.0, 10.0)
    y_val_ratio = np.clip(val_df["energy_kwh"].to_numpy(dtype=float) / val_df["scale_kwh"].to_numpy(dtype=float), 0.0, 10.0)

    # 1. Universal Ridge Baseline
    ridge = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("reg", Ridge(alpha=10.0, random_state=42)),
        ]
    )
    ridge.fit(train_df[feat_cols], y_train_ratio)

    # 2. Universal LightGBM (Scale-Normalized L1 Regression)
    dtrain = lgb.Dataset(train_df[feat_cols], label=y_train_ratio, categorical_feature=["domain_code"], free_raw_data=False)
    dval = lgb.Dataset(val_df[feat_cols], label=y_val_ratio, reference=dtrain, categorical_feature=["domain_code"], free_raw_data=False)
    params = {
        "objective": "regression",
        "metric": "l1",
        "learning_rate": 0.05,
        "num_leaves": 63,
        "min_data_in_leaf": 50,
        "feature_fraction": 0.85,
        "bagging_fraction": 0.85,
        "bagging_freq": 1,
        "seed": 42,
        "num_threads": 4,
        "deterministic": True,
        "verbosity": -1,
    }
    booster = lgb.train(
        params,
        dtrain,
        num_boost_round=500,
        valid_sets=[dval],
        callbacks=[lgb.early_stopping(stopping_rounds=40, verbose=False)],
    )

    def _evaluate_split(split_df: pd.DataFrame) -> dict[str, Any]:
        y_true = split_df["energy_kwh"].to_numpy(dtype=float)
        scales = split_df["scale_kwh"].to_numpy(dtype=float)
        pred_lgb = np.maximum(0.0, booster.predict(split_df[feat_cols]) * scales)
        pred_ridge = np.maximum(0.0, ridge.predict(split_df[feat_cols]) * scales)
        pred_week = split_df["lag_168"].to_numpy(dtype=float)
        pred_day = split_df["lag_24"].to_numpy(dtype=float)
        pred_med3 = split_df["seasonal_3w_median"].to_numpy(dtype=float)

        overall = {
            "universal_lightgbm": compute_forecast_metrics(y_true, pred_lgb, pred_week),
            "universal_ridge": compute_forecast_metrics(y_true, pred_ridge, pred_week),
            "baseline_prev_week": compute_forecast_metrics(y_true, pred_week, pred_week),
            "baseline_prev_day": compute_forecast_metrics(y_true, pred_day, pred_week),
            "baseline_3w_median": compute_forecast_metrics(y_true, pred_med3, pred_week),
        }
        per_domain: dict[str, Any] = {}
        for dom in CATEGORIES:
            mask = (split_df["building_category"] == dom).to_numpy()
            if mask.any():
                per_domain[dom] = {
                    "buildings": int(split_df.loc[mask, "building_id"].nunique()),
                    "universal_lightgbm": compute_forecast_metrics(y_true[mask], pred_lgb[mask], pred_week[mask]),
                    "universal_ridge": compute_forecast_metrics(y_true[mask], pred_ridge[mask], pred_week[mask]),
                    "baseline_prev_week": compute_forecast_metrics(y_true[mask], pred_week[mask], pred_week[mask]),
                }
        # Horizon slices assuming standard 23:00 day-ahead origin (hour 0..5 = +1..6h, 6..11 = +7..12h, 12..23 = +13..24h)
        h_slices: dict[str, Any] = {}
        lh = split_df["local_hour"].to_numpy(dtype=int)
        for label, lo, hi in [("h1_to_6", 0, 5), ("h7_to_12", 6, 11), ("h13_to_24", 12, 23)]:
            hm = (lh >= lo) & (lh <= hi)
            if hm.any():
                h_slices[label] = {
                    "universal_lightgbm": compute_forecast_metrics(y_true[hm], pred_lgb[hm], pred_week[hm]),
                    "baseline_prev_week": compute_forecast_metrics(y_true[hm], pred_week[hm], pred_week[hm]),
                }
        return {"overall": overall, "per_domain": per_domain, "by_horizon": h_slices}

    seen_eval = _evaluate_split(seen_test_df)
    unseen_eval = _evaluate_split(unseen_test_df)

    # Save versioned artifacts safely
    model_out.parent.mkdir(parents=True, exist_ok=True)
    booster.save_model(str(model_out))
    joblib.dump(ridge, ridge_out, compress=3)

    meta = {
        "model_id": "universal_lgbm_scale_norm_v1",
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        "best_iteration": int(booster.best_iteration),
        "feature_columns": feat_cols,
        "domain_code_map": DOMAIN_CODE_MAP,
        "min_warmup_hours": MIN_WARMUP_HOURS,
        "min_scale_kwh": MIN_SCALE_KWH,
        "seen_train_rows": int(len(train_df)),
        "seen_val_rows": int(len(val_df)),
        "seen_test_rows": int(len(seen_test_df)),
        "unseen_test_rows": int(len(unseen_test_df)),
        "unseen_building_ids": sorted(unseen_buildings),
        "artifact_sha256": {
            "universal_lgbm.txt": hashlib.sha256(model_out.read_bytes()).hexdigest(),
            "universal_ridge.joblib": hashlib.sha256(ridge_out.read_bytes()).hexdigest(),
        },
    }
    meta_out.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    evaluation = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "protocol": "Chronological split (70/15/15 with 192h isolation gap) on 56 seen facilities + zero-shot evaluation on 16 building-disjoint unseen facilities across 4 domains",
        "seen_buildings_holdout": seen_eval,
        "unseen_buildings_holdout": unseen_eval,
    }
    eval_out.write_text(json.dumps(evaluation, indent=2), encoding="utf-8")
    return evaluation


class UniversalForecaster:
    """Thread-safe universal LightGBM + XGBoost + Lag-Free Cold-Start day-ahead forecaster."""

    def __init__(
        self,
        model_path: Path = UNIVERSAL_MODEL_PATH,
        xgb_path: Path = UNIVERSAL_XGB_PATH,
        xgb_residual_path: Path = UNIVERSAL_XGB_RESIDUAL_PATH,
        coldstart_path: Path = COLDSTART_MODEL_PATH,
        enable_xgb_residual: bool = False,
    ) -> None:
        self.model_path = model_path
        self.xgb_path = xgb_path
        self.xgb_residual_path = xgb_residual_path
        self.coldstart_path = coldstart_path
        self.enable_xgb_residual = bool(enable_xgb_residual)
        self._booster: lgb.Booster | None = None
        self._xgb_model: Any | None = None
        self._xgb_residual_model: Any | None = None
        self._coldstart_booster: lgb.Booster | None = None

    def _get_booster(self) -> lgb.Booster:
        if self._booster is None:
            if not self.model_path.exists():
                raise FileNotFoundError(f"Universal model artifact missing at '{self.model_path}'.")
            txt = self.model_path.read_text(encoding="utf-8").replace("\r\n", "\n")
            self._booster = lgb.Booster(model_str=txt)
        return self._booster

    def _get_xgb_model(self) -> Any:
        if self._xgb_model is None:
            if not self.xgb_path.exists():
                raise FileNotFoundError(f"Universal XGBoost artifact missing at '{self.xgb_path}'.")
            import xgboost as xgb

            model = xgb.XGBRegressor()
            model.load_model(str(self.xgb_path))
            self._xgb_model = model
        return self._xgb_model

    def _get_xgb_residual_model(self) -> Any | None:
        # Residual booster was fitted to in-sample residuals and test-promoted; disabled by default in serving.
        if not self.enable_xgb_residual:
            return None
        if self._xgb_residual_model is None and self.xgb_residual_path.exists():
            import xgboost as xgb

            res_model = xgb.XGBRegressor()
            res_model.load_model(str(self.xgb_residual_path))
            self._xgb_residual_model = res_model
        return self._xgb_residual_model

    def _get_coldstart_booster(self) -> lgb.Booster:
        if self._coldstart_booster is None:
            if not self.coldstart_path.exists():
                raise FileNotFoundError(f"Cold-start lag-free artifact missing at '{self.coldstart_path}'.")
            txt = self.coldstart_path.read_text(encoding="utf-8").replace("\r\n", "\n")
            self._coldstart_booster = lgb.Booster(model_str=txt)
        return self._coldstart_booster

    def predict_cold_start_24h(
        self,
        *,
        target_timestamps_utc: list[str],
        building_category: str = "Unknown",
        floor_area_m2: float | None = None,
        timezone_name: str = "UTC",
        recent_median_kwh: float | None = None,
    ) -> pd.DataFrame:
        """Lag-free cold-start inference from metadata + calendar features when < 24h lag history exists."""
        targets = pd.to_datetime(target_timestamps_utc, utc=True, errors="coerce", format="mixed")
        if not 1 <= len(targets) <= 24 or targets.isna().any():
            raise ValueError("Target window must contain 1 to 24 valid hourly timestamps.")

        from universal.preprocessing import _bdg2_tz_offset_hours

        off = _bdg2_tz_offset_hours(timezone_name)
        local_ts = targets + pd.to_timedelta(off, unit="h")
        area_val = (
            np.log1p(float(floor_area_m2))
            if (floor_area_m2 is not None and math.isfinite(floor_area_m2) and floor_area_m2 > 0)
            else np.nan
        )
        feat_df = pd.DataFrame(
            {
                "domain_code": float(_domain_code(building_category)),
                "hour_sin": np.sin(2.0 * np.pi * local_ts.hour.to_numpy(dtype=float) / 24.0),
                "hour_cos": np.cos(2.0 * np.pi * local_ts.hour.to_numpy(dtype=float) / 24.0),
                "weekday_sin": np.sin(2.0 * np.pi * local_ts.dayofweek.to_numpy(dtype=float) / 7.0),
                "weekday_cos": np.cos(2.0 * np.pi * local_ts.dayofweek.to_numpy(dtype=float) / 7.0),
                "weekend": (local_ts.dayofweek.to_numpy(dtype=int) >= 5).astype(float),
                "month_sin": np.sin(2.0 * np.pi * local_ts.month.to_numpy(dtype=float) / 12.0),
                "month_cos": np.cos(2.0 * np.pi * local_ts.month.to_numpy(dtype=float) / 12.0),
                "log1p_area": area_val,
                "temp_c": np.nan,
            }
        )
        # Cold-start LightGBM prior scored WAPE 87.55 (with area+temp) / 95.92 (without)
        # vs 80.37 for the domain median baseline, so always serve the median baseline
        # for <24h limited-history regimes and mark low confidence.
        domain_fallback_medians = {
            "Education": 75.0,
            "Commercial": 55.0,
            "Industrial": 120.0,
            "Residential": 1.5,
            "Mixed-use": 50.0,
            "Unknown": 25.0,
        }
        if recent_median_kwh is not None and math.isfinite(recent_median_kwh):
            chosen_med = max(0.0, float(recent_median_kwh))
        else:
            chosen_med = domain_fallback_medians.get(building_category, 25.0)
        preds = np.full(len(targets), chosen_med, dtype=float)
        method = "domain_median_baseline"

        return pd.DataFrame(
            {
                "timestamp_utc": targets.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "predicted_kwh": preds.astype(float),
                "method": [method] * len(targets),
                "scale_kwh": [np.nan] * len(targets),
                "baseline_week_kwh": [None] * len(targets),
            }
        )

    def predict_next_24h(
        self,
        history_df: pd.DataFrame,
        *,
        target_timestamps_utc: list[str],
        building_category: str = "Unknown",
        floor_area_m2: float | None = None,
        timezone_name: str = "UTC",
        model_family: str = "lightgbm",
    ) -> pd.DataFrame:
        """Forecast 24 future hours strictly from observed `history_df` prior to first target."""
        if len(history_df) < 24:
            raise ValueError(f"At least 24 hours required for baseline/lag inference, got {len(history_df)}.")
        # Row shifts are time lags only on an uninterrupted hourly grid. Reject
        # overlapping targets rather than allowing observations from the target
        # window to enter normalization, lag features or the median fallback.
        timestamps = pd.to_datetime(history_df["timestamp_utc"], utc=True, errors="coerce", format="mixed")
        targets = pd.to_datetime(target_timestamps_utc, utc=True, errors="coerce", format="mixed")
        if timestamps.isna().any() or timestamps.duplicated().any() or not timestamps.sort_values().diff().dropna().eq(pd.Timedelta(hours=1)).all():
            raise ValueError("Forecast history must have unique, contiguous hourly timestamps.")
        if not 1 <= len(targets) <= 24 or targets.isna().any():
            raise ValueError("Target window must contain 1 to 24 valid hourly timestamps.")
        expected = pd.date_range(timestamps.max() + pd.Timedelta(hours=1), periods=len(targets), freq="h")
        if not targets.equals(expected):
            raise ValueError("Targets must be consecutive hours immediately after observed history.")
        history_df = history_df.copy()
        history_df["timestamp_utc"] = timestamps.dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        target_timestamps_utc = targets.strftime("%Y-%m-%dT%H:%M:%SZ").tolist()
        hist = history_df.sort_values("timestamp_utc").copy()
        hist["timezone"] = timezone_name
        hist["building_id"] = hist.get("building_id", "target_building")
        if "temperature_c" not in hist.columns:
            hist["temperature_c"] = np.nan

        future_rows = pd.DataFrame(
            {
                "building_id": hist["building_id"].iloc[0],
                "timestamp_utc": target_timestamps_utc,
                "timezone": timezone_name,
                "energy_kwh": np.nan,
                "temperature_c": np.nan,
            }
        )
        # Reindex contiguous hourly from earliest history (last 504h needed) through final target
        max_hist = hist.tail(600)
        combined = pd.concat([max_hist[["building_id", "timestamp_utc", "timezone", "energy_kwh", "temperature_c"]], future_rows], ignore_index=True)
        feat_df = compute_universal_features_for_building(
            combined, building_category=building_category, floor_area_m2=floor_area_m2
        )
        target_df = feat_df[feat_df["timestamp_utc"].isin(set(target_timestamps_utc))].reset_index(drop=True)
        if model_family == "xgboost":
            xgb_model = self._get_xgb_model()
            booster_names = xgb_model.get_booster().feature_names
            xgb_cols = list(booster_names) if booster_names else list(UNIVERSAL_FEATURE_COLUMNS)
            ratios = xgb_model.predict(target_df[xgb_cols].astype(float))
            res_model = self._get_xgb_residual_model()
            if res_model is not None:
                res_names = res_model.get_booster().feature_names
                res_cols = list(res_names) if res_names else list(XGB_OPTIMIZED_FEATURE_COLUMNS)
                ratios = ratios + res_model.predict(target_df[res_cols].astype(float))
            method_label = "universal_xgboost"
        else:
            booster = self._get_booster()
            ratios = booster.predict(target_df[list(UNIVERSAL_FEATURE_COLUMNS)])
            method_label = "universal_lightgbm"
        scales = target_df["scale_kwh"].to_numpy(dtype=float)

        # Fallback cleanly if scale_kwh (<72h history) is missing
        preds = np.where(np.isfinite(scales) & np.isfinite(ratios), np.maximum(0.0, ratios * scales), target_df["lag_24"].to_numpy(dtype=float))
        methods = np.where(np.isfinite(scales) & np.isfinite(ratios), method_label, "prev_day_fallback")
        # Final fallback to building overall median if < 24h lag
        hist_med = float(pd.to_numeric(hist["energy_kwh"], errors="coerce").median())
        still_nan = ~np.isfinite(preds)
        if still_nan.any():
            preds[still_nan] = max(0.0, hist_med)
            methods[still_nan] = "history_median_fallback"

        return pd.DataFrame(
            {
                "timestamp_utc": target_df["timestamp_utc"],
                "predicted_kwh": preds.astype(float),
                "method": methods,
                "scale_kwh": scales,
                "baseline_week_kwh": target_df["lag_168"].to_numpy(dtype=float),
            }
        )


if __name__ == "__main__":
    summary = train_and_evaluate_universal_models()
    print(json.dumps(summary, indent=2))
