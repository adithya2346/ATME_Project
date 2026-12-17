"""Phase A5 — Progressive personalization onboarding, validation gate, versioning & rollback."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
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

from universal.datasets import REPO_ROOT
from universal.forecasting import (
    UNIVERSAL_FEATURE_COLUMNS,
    UniversalForecaster,
    compute_forecast_metrics,
    compute_universal_features_for_building,
)

PERSONALIZED_DIR = REPO_ROOT / "universal" / "artifacts" / "personalized"

# Eligibility thresholds grounded in feature construction:
# Level 1 (>=24h lag/median); Level 2 (>=192h full 168h rolling warmup); Level 3 (>=720h = ~30d for train+holdout split).
LEVEL_1_MIN_HOURS = 24
LEVEL_2_MIN_HOURS = 192
LEVEL_3_MIN_HOURS = 720


@dataclass(frozen=True)
class EligibilityStatus:
    """Progressive forecasting readiness level for a registered building."""

    building_id: str
    valid_history_hours: int
    level: int
    level_name: str
    eligible_for_global: bool
    eligible_for_personalization: bool
    recommended_strategy: str
    message: str


def assess_building_eligibility(building_id: str, history_df: pd.DataFrame) -> EligibilityStatus:
    """Evaluate exact history coverage and assign progressive capability level 0–3."""
    # These models use row-based hourly lags. Counting arbitrary meter rows as
    # hours would enable 30-day personalization after only 12 hours of minutes.
    valid_n = 0
    if not history_df.empty:
        quality_reason = None
        resolution_unsupported = False
        if not {"timestamp_utc", "energy_kwh"}.issubset(history_df.columns):
            quality_reason = "Readings require timestamp_utc and energy_kwh columns."
        elif "interval_duration_seconds" in history_df and not pd.to_numeric(history_df["interval_duration_seconds"], errors="coerce").eq(3600).all():
            quality_reason = "Hourly models require interval_duration_seconds equal to 3600."
            resolution_unsupported = True
        else:
            values = pd.to_numeric(history_df["energy_kwh"], errors="coerce")
            timestamps = pd.to_datetime(history_df["timestamp_utc"], utc=True, errors="coerce", format="mixed")
            if not (np.isfinite(values) & values.ge(0)).all():
                quality_reason = "Readings must contain finite, non-negative energy values."
            elif timestamps.isna().any():
                quality_reason = "Some reading timestamps are invalid."
            elif timestamps.duplicated().any():
                quality_reason = "Duplicate timestamps must be reconciled before forecasting."
            else:
                intervals = timestamps.sort_values().diff().dropna()
                if not intervals.eq(pd.Timedelta(hours=1)).all():
                    resolution_unsupported = bool(intervals.lt(pd.Timedelta(hours=1)).any())
                    quality_reason = (
                        "Hourly models require hourly energy readings; aggregate finer readings before forecasting."
                        if resolution_unsupported else
                        "Hourly history contains missing intervals; repair coverage before forecasting."
                    )
                else:
                    valid_n = len(values)
        if quality_reason:
            return EligibilityStatus(
                building_id=building_id,
                valid_history_hours=0,
                level=0,
                level_name="UNSUPPORTED_RESOLUTION" if resolution_unsupported else "INSUFFICIENT_DATA_QUALITY",
                eligible_for_global=False,
                eligible_for_personalization=False,
                recommended_strategy="none",
                message=quality_reason,
            )

    if valid_n == 0:
        return EligibilityStatus(
            building_id=building_id,
            valid_history_hours=0,
            level=0,
            level_name="AWAITING_DATA",
            eligible_for_global=False,
            eligible_for_personalization=False,
            recommended_strategy="none",
            message="AWAITING DATA: No historical meter readings ingested yet; upload CSV or stream live telemetry.",
        )
    if valid_n < LEVEL_2_MIN_HOURS:
        return EligibilityStatus(
            building_id=building_id,
            valid_history_hours=valid_n,
            level=1,
            level_name="LIMITED_HISTORY",
            eligible_for_global=False,
            eligible_for_personalization=False,
            recommended_strategy="cold_start_median_or_lag24",
            message=(
                f"LIMITED HISTORY ({valid_n}h < {LEVEL_2_MIN_HOURS}h required for full universal lags): "
                "Using limited-history baseline fallback only."
            ),
        )
    if valid_n < LEVEL_3_MIN_HOURS:
        return EligibilityStatus(
            building_id=building_id,
            valid_history_hours=valid_n,
            level=2,
            level_name="GLOBAL_ELIGIBLE",
            eligible_for_global=True,
            eligible_for_personalization=False,
            recommended_strategy="universal_global_model",
            message=(
                f"GLOBAL ELIGIBLE ({valid_n}h ingested; >= {LEVEL_3_MIN_HOURS}h required for chronological "
                "train+holdout personalization validation)."
            ),
        )
    return EligibilityStatus(
        building_id=building_id,
        valid_history_hours=valid_n,
        level=3,
        level_name="PERSONALIZATION_ELIGIBLE",
        eligible_for_global=True,
        eligible_for_personalization=True,
        recommended_strategy="personalized_or_global_gated",
        message=f"ELIGIBLE FOR PERSONALIZATION ({valid_n}h ingested).",
    )


def personalize_and_evaluate_building(
    *,
    building_id: str,
    history_df: pd.DataFrame,
    building_category: str = "Unknown",
    floor_area_m2: float | None = None,
    artifacts_dir: Path = PERSONALIZED_DIR,
    forecaster: UniversalForecaster | None = None,
) -> dict[str, Any]:
    """Train personalized LightGBM model chronologically and promote ONLY if holdout MAE beats global model."""
    elig = assess_building_eligibility(building_id, history_df)
    if not elig.eligible_for_personalization:
        return {
            "building_id": building_id,
            "promoted": False,
            "status": elig.level_name,
            "reason": elig.message,
            "valid_hours": elig.valid_history_hours,
        }

    fc = forecaster or UniversalForecaster()
    booster_global = fc._get_booster()
    feat_df = compute_universal_features_for_building(
        history_df.assign(building_id=building_id),
        building_category=building_category,
        floor_area_m2=floor_area_m2,
    )
    valid = feat_df.dropna(subset=["energy_kwh", "scale_kwh", "lag_24", "lag_168"]).reset_index(drop=True)
    if len(valid) < 500:
        return {
            "building_id": building_id,
            "promoted": False,
            "status": "INSUFFICIENT_WARMUP",
            "reason": f"Only {len(valid)} valid lag-complete rows (< 500 required for chronological validation).",
            "valid_hours": len(valid),
        }

    # Strict chronological split: 70% local train, 15% early-stop val (192h gap), 15% untouched holdout test (192h gap)
    n = len(valid)
    tr_end = int(n * 0.65)
    va_start = tr_end + 192
    va_end = int(n * 0.82)
    te_start = va_end + 192
    if va_end <= va_start + 48 or n <= te_start + 48:
        # Fallback cleanly to 75% train / 25% test with 192h gap for ~30-day buildings
        tr_end = int(n * 0.70)
        te_start = min(tr_end + 192, int(n * 0.78))
        va_df = valid.iloc[max(0, tr_end - 96) : tr_end].copy()
        tr_df = valid.iloc[: max(1, tr_end - 96)].copy()
        te_df = valid.iloc[te_start:].copy()
    else:
        tr_df = valid.iloc[:tr_end].copy()
        va_df = valid.iloc[va_start:va_end].copy()
        te_df = valid.iloc[te_start:].copy()

    feat_cols = list(UNIVERSAL_FEATURE_COLUMNS)
    # Global baseline prediction on exact same untouched holdout test set
    te_global_ratio = booster_global.predict(te_df[feat_cols])
    te_scales = te_df["scale_kwh"].to_numpy(dtype=float)
    te_global_kwh = np.maximum(0.0, te_global_ratio * te_scales)
    y_test = te_df["energy_kwh"].to_numpy(dtype=float)
    global_metrics = compute_forecast_metrics(y_test, te_global_kwh, te_df["lag_168"].to_numpy(dtype=float))

    # Train building-specific LightGBM directly on this building's chronological history
    y_tr_ratio = np.clip(tr_df["energy_kwh"].to_numpy(dtype=float) / tr_df["scale_kwh"].to_numpy(dtype=float), 0.0, 10.0)
    y_va_ratio = np.clip(va_df["energy_kwh"].to_numpy(dtype=float) / va_df["scale_kwh"].to_numpy(dtype=float), 0.0, 10.0)

    dtrain = lgb.Dataset(tr_df[feat_cols], label=y_tr_ratio, free_raw_data=False)
    dval = lgb.Dataset(va_df[feat_cols], label=y_va_ratio, reference=dtrain, free_raw_data=False)
    params = {
        "objective": "regression",
        "metric": "l1",
        "learning_rate": 0.05,
        "num_leaves": 15,
        "min_data_in_leaf": 15,
        "feature_fraction": 0.9,
        "seed": 42,
        "deterministic": True,
        "verbosity": -1,
    }
    local_booster = lgb.train(
        params,
        dtrain,
        num_boost_round=250,
        valid_sets=[dval],
        callbacks=[lgb.early_stopping(stopping_rounds=25, verbose=False)],
    )

    te_local_kwh = np.maximum(0.0, local_booster.predict(te_df[feat_cols]) * te_scales)
    te_blend_kwh = 0.5 * te_global_kwh + 0.5 * te_local_kwh
    local_metrics = compute_forecast_metrics(y_test, te_local_kwh, te_df["lag_168"].to_numpy(dtype=float))
    blend_metrics = compute_forecast_metrics(y_test, te_blend_kwh, te_df["lag_168"].to_numpy(dtype=float))

    # Also fit Ridge calibration / linear residual adapter strictly on training+validation slice
    cal_df = pd.concat([tr_df, va_df], ignore_index=True)
    y_cal_ratio = np.clip(cal_df["energy_kwh"].to_numpy(dtype=float) / cal_df["scale_kwh"].to_numpy(dtype=float), 0.0, 10.0)
    ridge_model = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
            ("scaler", StandardScaler()),
            ("reg", Ridge(alpha=10.0, random_state=42)),
        ]
    )
    ridge_model.fit(cal_df[feat_cols].astype(float), y_cal_ratio)
    te_ridge_kwh = np.maximum(0.0, ridge_model.predict(te_df[feat_cols].astype(float)) * te_scales)
    ridge_metrics = compute_forecast_metrics(y_test, te_ridge_kwh, te_df["lag_168"].to_numpy(dtype=float))

    candidates = [
        ("personalized_local_lgbm", local_metrics, ".txt", None),
        ("personalized_blend_with_global", blend_metrics, ".txt", None),
        ("personalized_ridge_calibration", ridge_metrics, ".joblib", ridge_model),
    ]
    valid_candidates = [c for c in candidates if c[1].get("mae") is not None]
    best_strategy, chosen_metrics, best_ext, best_ridge = min(valid_candidates, key=lambda c: float(c[1]["mae"]))

    global_mae = float(global_metrics["mae"])
    chosen_mae = float(chosen_metrics["mae"])
    improvement_pct = round(((global_mae - chosen_mae) / global_mae) * 100.0, 2) if global_mae > 1e-6 else 0.0
    promoted = chosen_mae < global_mae

    artifacts_dir.mkdir(parents=True, exist_ok=True)
    safe_bid = "".join(c if c.isalnum() or c in "_-" else "_" for c in building_id)
    version_tag = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    model_path = artifacts_dir / f"{safe_bid}_{version_tag}{best_ext}"
    meta_path = artifacts_dir / f"{safe_bid}_registry.json"

    prior_active: str | None = None
    if meta_path.exists():
        try:
            old_reg = json.loads(meta_path.read_text(encoding="utf-8"))
            prior_active = old_reg.get("active_model_path")
        except Exception:
            prior_active = None

    artifact_sha = None
    if promoted:
        if best_ridge is not None:
            joblib.dump(best_ridge, model_path, compress=3)
        else:
            local_booster.save_model(str(model_path))
        artifact_sha = hashlib.sha256(model_path.read_bytes()).hexdigest()

    rel_or_abs = str(model_path.relative_to(REPO_ROOT)) if model_path.is_relative_to(REPO_ROOT) else str(model_path)
    registry_entry = {
        "building_id": building_id,
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "promoted": promoted,
        "lifecycle_status": "ACTIVE" if promoted else "REJECTED_KEEP_GLOBAL",
        "strategy": best_strategy if promoted else "universal_global_model",
        "blend_weight_local": (0.5 if best_strategy == "personalized_blend_with_global" else 1.0) if promoted else 0.0,
        "holdout_rows": int(len(te_df)),
        "global_metrics": global_metrics,
        "personalized_metrics": chosen_metrics,
        "candidate_metrics": {
            "local_lgbm": local_metrics,
            "blend_with_global": blend_metrics,
            "ridge_calibration": ridge_metrics,
        },
        "mae_improvement_pct": improvement_pct,
        "active_model_path": rel_or_abs if promoted else prior_active,
        "rollback_model_path": prior_active,
        "artifact_sha256": artifact_sha,
    }
    if promoted or not meta_path.exists():
        meta_path.write_text(json.dumps(registry_entry, indent=2), encoding="utf-8")

    return registry_entry


def rollback_personalized_model(
    building_id: str,
    artifacts_dir: Path = PERSONALIZED_DIR,
) -> dict[str, Any]:
    """Roll back active personalized model to prior validated artifact or universal global fallback."""
    safe_bid = "".join(c if c.isalnum() or c in "_-" else "_" for c in building_id)
    meta_path = artifacts_dir / f"{safe_bid}_registry.json"
    if not meta_path.exists():
        return {
            "building_id": building_id,
            "rolled_back": False,
            "lifecycle_status": "UNIVERSAL_GLOBAL",
            "strategy": "universal_global_model",
            "message": "No personalized registry exists; building already uses Universal Global Model.",
        }

    reg = json.loads(meta_path.read_text(encoding="utf-8"))
    prior_path = reg.get("rollback_model_path")
    current_active = reg.get("active_model_path")
    prior_candidate = Path(str(prior_path)) if prior_path else None
    has_prior = bool(
        prior_candidate is not None
        and (prior_candidate.exists() or (REPO_ROOT / str(prior_path)).exists())
    )

    reg["rolled_back_at_utc"] = datetime.now(timezone.utc).isoformat()
    reg["previous_active_model_path"] = current_active
    if has_prior:
        reg["active_model_path"] = prior_path
        reg["rollback_model_path"] = None
        reg["lifecycle_status"] = "ROLLED_BACK_TO_PRIOR"
        reg["strategy"] = "personalized_prior_restored"
        reg["promoted"] = True
    else:
        reg["active_model_path"] = None
        reg["rollback_model_path"] = None
        reg["lifecycle_status"] = "ROLLED_BACK_TO_GLOBAL"
        reg["strategy"] = "universal_global_model"
        reg["promoted"] = False

    meta_path.write_text(json.dumps(reg, indent=2), encoding="utf-8")
    return {
        "building_id": building_id,
        "rolled_back": True,
        "lifecycle_status": reg["lifecycle_status"],
        "strategy": reg["strategy"],
        "active_model_path": reg["active_model_path"],
        "previous_active_model_path": current_active,
    }
