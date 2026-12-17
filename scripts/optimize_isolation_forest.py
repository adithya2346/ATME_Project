"""Phase 3: Isolation Forest Anomaly Detection Optimization & Multi-Scenario Evaluation."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.preprocessing import RobustScaler

from universal.datasets import REPO_ROOT

REPORT_PATH = REPO_ROOT / "universal" / "artifacts" / "iforest_optimization_report.json"


def build_legacy_if_features(df: pd.DataFrame) -> pd.DataFrame:
    """Exact 5-feature matrix used by legacy universal/anomaly.py."""
    ts = pd.to_datetime(df["timestamp_utc"], utc=True)
    kwh = pd.to_numeric(df["energy_kwh"], errors="coerce").astype(float)
    return pd.DataFrame(
        {
            "kwh": kwh,
            "hour": ts.dt.hour.astype(float),
            "dow": ts.dt.dayofweek.astype(float),
            "roll24": kwh.rolling(24, min_periods=6).mean().bfill().ffill(),
            "diff1": kwh.diff().fillna(0.0),
        }
    )


def build_optimized_if_features(df: pd.DataFrame) -> pd.DataFrame:
    """Strictly causal, scale-invariant, cyclical 10-feature matrix (zero future leakage)."""
    ts = pd.to_datetime(df["timestamp_utc"], utc=True)
    kwh = pd.to_numeric(df["energy_kwh"], errors="coerce").astype(float)

    roll_med_24 = kwh.rolling(24, min_periods=1).median().clip(lower=0.5)
    roll_med_168 = kwh.rolling(168, min_periods=24).median().fillna(roll_med_24).clip(lower=0.5)
    roll_mean_24 = kwh.rolling(24, min_periods=1).mean()
    roll_std_24 = kwh.rolling(24, min_periods=2).std().fillna(1.0).clip(lower=0.5)

    lag_1 = kwh.shift(1).fillna(kwh)
    lag_24 = kwh.shift(24).fillna(roll_med_24)
    lag_168 = kwh.shift(168).fillna(roll_med_168)

    hour = ts.dt.hour.to_numpy(dtype=float)
    dow = ts.dt.dayofweek.to_numpy(dtype=float)

    return pd.DataFrame(
        {
            "norm_kwh": kwh / roll_med_168,
            "ratio_168": (kwh + 0.1) / (lag_168 + 0.1),
            "rolling_z_24": (kwh - roll_mean_24) / roll_std_24,
            "diff1_norm": (kwh - lag_1) / roll_med_24,
            "diff24_norm": (kwh - lag_24) / roll_med_24,
            "hour_sin": np.sin(2.0 * np.pi * hour / 24.0),
            "hour_cos": np.cos(2.0 * np.pi * hour / 24.0),
            "dow_sin": np.sin(2.0 * np.pi * dow / 7.0),
            "dow_cos": np.cos(2.0 * np.pi * dow / 7.0),
            "weekend": (dow >= 5).astype(float),
        }
    )


def inject_realistic_scenarios(
    df_test: pd.DataFrame, *, seed: int = 42
) -> dict[str, tuple[pd.DataFrame, np.ndarray]]:
    """Create 5 realistic abnormal consumption test scenarios + clean normal holdout."""
    rng = np.random.default_rng(seed)
    base = df_test.sort_values("timestamp_utc").reset_index(drop=True).copy()
    n = len(base)
    ts = pd.to_datetime(base["timestamp_utc"], utc=True)
    med = float(base["energy_kwh"].median())

    scenarios: dict[str, tuple[pd.DataFrame, np.ndarray]] = {}

    # 1. Point Spikes (2.8x - 4.5x surge for 1-2h)
    s1 = base.copy()
    y1 = np.zeros(n, dtype=int)
    spike_locs = rng.choice(np.arange(168, n - 10), size=max(8, n // 150), replace=False)
    for idx in spike_locs:
        s1.loc[idx, "energy_kwh"] = s1.loc[idx, "energy_kwh"] * rng.uniform(2.8, 4.5)
        y1[idx] = 1
    scenarios["point_spikes"] = (s1, y1)

    # 2. Off-hours / Weekend Waste (unexpected high load 00:00-04:00 or weekend)
    s2 = base.copy()
    y2 = np.zeros(n, dtype=int)
    off_hrs = np.where((ts.dt.hour <= 4) & (np.arange(n) >= 168))[0]
    if len(off_hrs) > 10:
        chosen = rng.choice(off_hrs, size=min(20, max(6, len(off_hrs) // 25)), replace=False)
        for idx in chosen:
            s2.loc[idx, "energy_kwh"] = max(s2.loc[idx, "energy_kwh"] * 3.0, med * 2.2)
            y2[idx] = 1
    scenarios["off_hours_waste"] = (s2, y2)

    # 3. Sustained Baseload Drift (+75% over 36h block)
    s3 = base.copy()
    y3 = np.zeros(n, dtype=int)
    start_d = max(168, n // 2)
    end_d = min(n, start_d + 36)
    s3.loc[start_d:end_d - 1, "energy_kwh"] = s3.loc[start_d:end_d - 1, "energy_kwh"] * 1.85 + med * 0.4
    y3[start_d:end_d] = 1
    scenarios["sustained_drift"] = (s3, y3)

    # 4. Abrupt Partial Outage / Drop (-85% during daytime peak)
    s4 = base.copy()
    y4 = np.zeros(n, dtype=int)
    day_hrs = np.where((ts.dt.hour >= 10) & (ts.dt.hour <= 16) & (np.arange(n) >= 168))[0]
    if len(day_hrs) > 10:
        chosen = rng.choice(day_hrs, size=min(18, max(6, len(day_hrs) // 25)), replace=False)
        for idx in chosen:
            s4.loc[idx, "energy_kwh"] = s4.loc[idx, "energy_kwh"] * 0.12
            y4[idx] = 1
    scenarios["abrupt_drop"] = (s4, y4)

    # 5. Clean Normal Holdout (0 anomalies -> measures False Positive Rate)
    scenarios["clean_normal"] = (base.copy(), np.zeros(n, dtype=int))

    return scenarios


def _eval_binary(y_true: np.ndarray, y_pred: np.ndarray, scores: np.ndarray) -> dict[str, Any]:
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    fpr = float(fp / max(fp + tn, 1))
    res: dict[str, Any] = {
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "fpr": round(fpr, 4),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }
    if len(np.unique(y_true)) == 2:
        res["roc_auc"] = round(float(roc_auc_score(y_true, scores)), 4)
    else:
        res["roc_auc"] = None
    return res


def optimize_isolation_forest() -> dict[str, Any]:
    clean = pd.read_csv(REPO_ROOT / "data" / "clean.csv")
    # Use Hog_education_Casandra (val/test split) for tuning & Donnie + Jewel for unseen-building testing
    cas = clean[clean["building_id"] == "Hog_education_Casandra"].sort_values("timestamp").reset_index(drop=True)
    cas_df = pd.DataFrame(
        {
            "timestamp_utc": (pd.to_datetime(cas["timestamp"], utc=True) + pd.Timedelta(hours=6)).dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "energy_kwh": cas["kwh"].astype(float),
        }
    )
    n_cas = len(cas_df)
    cas_train = cas_df.iloc[: int(n_cas * 0.60)].copy()
    cas_val = cas_df.iloc[int(n_cas * 0.60) : int(n_cas * 0.80)].copy()
    cas_test = cas_df.iloc[int(n_cas * 0.80) :].copy()

    val_scenarios = inject_realistic_scenarios(cas_val, seed=101)
    test_scenarios = inject_realistic_scenarios(cas_test, seed=202)

    # 1. Hyperparameter search + score threshold calibration on Validation scenarios
    X_tr_opt = build_optimized_if_features(cas_train).dropna()
    scaler = RobustScaler()
    X_tr_scaled = scaler.fit_transform(X_tr_opt)

    best_score = -1.0
    best_cfg: dict[str, Any] = {}
    best_threshold_k: float = 4.5
    t_search = time.perf_counter()

    def _predict_with_quantile_threshold(scores: np.ndarray, tau: float) -> np.ndarray:
        return (scores > tau).astype(int)

    for n_est in [150, 250]:
        for max_samp in [256, 512]:
            for max_feat in [0.8, 1.0]:
                iso = IsolationForest(
                    n_estimators=n_est,
                    max_samples=max_samp,
                    contamination="auto",
                    max_features=max_feat,
                    random_state=42,
                    n_jobs=2,
                )
                iso.fit(X_tr_scaled)
                tr_scores = -iso.decision_function(X_tr_scaled)
                for q in [0.001, 0.002, 0.004, 0.007, 0.01]:
                    tau = float(np.quantile(tr_scores, 1.0 - q))
                    f1s = []
                    clean_fpr = 0.0
                    for sc_name, (sc_df, sc_y) in val_scenarios.items():
                        X_sc = scaler.transform(build_optimized_if_features(sc_df))
                        scores = -iso.decision_function(X_sc)
                        pred = _predict_with_quantile_threshold(scores, tau)
                        if sc_name == "clean_normal":
                            clean_fpr = float(pred.mean())
                        else:
                            f1s.append(float(f1_score(sc_y, pred, zero_division=0)))
                    mean_f1 = float(np.mean(f1s))
                    obj = mean_f1 - 2.0 * clean_fpr
                    if mean_f1 > 0.1 and obj > best_score:
                        best_score = obj
                        best_cfg = {
                            "n_estimators": n_est,
                            "max_samples": max_samp,
                            "contamination": "auto",
                            "max_features": max_feat,
                        }
                        best_threshold_k = q

    search_time_s = round(time.perf_counter() - t_search, 2)

    # 2. Final fit of Optimized IsolationForest on cas_train
    t_fit = time.perf_counter()
    opt_iso = IsolationForest(**best_cfg, random_state=42, n_jobs=2)
    opt_iso.fit(X_tr_scaled)
    opt_tau = float(np.quantile(-opt_iso.decision_function(X_tr_scaled), 1.0 - best_threshold_k))
    train_time_s = round(time.perf_counter() - t_fit, 3)

    # 3. Evaluate Baseline vs Optimized on untouched Test scenarios
    baseline_results: dict[str, Any] = {}
    optimized_results: dict[str, Any] = {}
    base_inf_ms_list, opt_inf_ms_list = [], []

    y_all_true, y_all_base, s_all_base, y_all_opt, s_all_opt = [], [], [], [], []

    for sc_name, (sc_df, sc_y) in test_scenarios.items():
        # Legacy baseline: fit_predict on sc_df with 5 raw features and contamination=0.02
        tb0 = time.perf_counter()
        X_leg = build_legacy_if_features(sc_df)
        leg_iso = IsolationForest(contamination=0.02, random_state=42)
        leg_pred = (leg_iso.fit_predict(X_leg) == -1).astype(int)
        leg_scores = -leg_iso.decision_function(X_leg)
        base_inf_ms_list.append((time.perf_counter() - tb0) * 1000.0)
        baseline_results[sc_name] = _eval_binary(sc_y, leg_pred, leg_scores)

        # Optimized: causal 10 features + RobustScaler + tuned IF + calibrated quantile threshold
        to0 = time.perf_counter()
        X_opt = scaler.transform(build_optimized_if_features(sc_df))
        opt_scores = -opt_iso.decision_function(X_opt)
        opt_pred = _predict_with_quantile_threshold(opt_scores, opt_tau)
        opt_inf_ms_list.append((time.perf_counter() - to0) * 1000.0)
        optimized_results[sc_name] = _eval_binary(sc_y, opt_pred, opt_scores)

        y_all_true.append(sc_y)
        y_all_base.append(leg_pred)
        s_all_base.append(leg_scores)
        y_all_opt.append(opt_pred)
        s_all_opt.append(opt_scores)

    overall_base = _eval_binary(np.concatenate(y_all_true), np.concatenate(y_all_base), np.concatenate(s_all_base))
    overall_opt = _eval_binary(np.concatenate(y_all_true), np.concatenate(y_all_opt), np.concatenate(s_all_opt))

    # Also test generalization on unseen buildings (Donnie & Jewel)
    unseen_summary = {}
    for bid in ("Hog_education_Donnie", "Hog_education_Jewel"):
        bdf = clean[clean["building_id"] == bid].sort_values("timestamp").reset_index(drop=True)
        b_full = pd.DataFrame(
            {
                "timestamp_utc": (pd.to_datetime(bdf["timestamp"], utc=True) + pd.Timedelta(hours=6)).dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "energy_kwh": bdf["kwh"].astype(float),
            }
        )
        b_tr = b_full.iloc[: int(len(b_full) * 0.60)]
        b_te = b_full.iloc[int(len(b_full) * 0.80) :]
        b_sc = inject_realistic_scenarios(b_te, seed=303)

        sc_rob = RobustScaler().fit(build_optimized_if_features(b_tr))
        b_tr_scaled = sc_rob.transform(build_optimized_if_features(b_tr))
        b_iso = IsolationForest(**best_cfg, random_state=42, n_jobs=2).fit(b_tr_scaled)
        b_tau = float(np.quantile(-b_iso.decision_function(b_tr_scaled), 1.0 - best_threshold_k))

        yt_u, yb_u, sb_u, yo_u, so_u = [], [], [], [], []
        for _, (sdf, sy) in b_sc.items():
            leg_m = IsolationForest(contamination=0.02, random_state=42)
            Xl = build_legacy_if_features(sdf)
            yb_u.append((leg_m.fit_predict(Xl) == -1).astype(int))
            sb_u.append(-leg_m.decision_function(Xl))
            Xo = sc_rob.transform(build_optimized_if_features(sdf))
            so = -b_iso.decision_function(Xo)
            yo_u.append(_predict_with_quantile_threshold(so, b_tau))
            so_u.append(so)
            yt_u.append(sy)
        unseen_summary[bid] = {
            "baseline": _eval_binary(np.concatenate(yt_u), np.concatenate(yb_u), np.concatenate(sb_u)),
            "optimized": _eval_binary(np.concatenate(yt_u), np.concatenate(yo_u), np.concatenate(so_u)),
        }

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "search_time_s": search_time_s,
        "train_time_s": train_time_s,
        "best_params": {**best_cfg, "train_tail_quantile": best_threshold_k},
        "avg_inference_ms": {
            "baseline": round(float(np.mean(base_inf_ms_list)), 2),
            "optimized": round(float(np.mean(opt_inf_ms_list)), 2),
        },
        "overall_test_metrics": {
            "baseline": overall_base,
            "optimized": overall_opt,
        },
        "per_scenario_test": {
            "baseline": baseline_results,
            "optimized": optimized_results,
        },
        "unseen_buildings_test": unseen_summary,
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = optimize_isolation_forest()
    print("Best IF params:", rep["best_params"])
    print("Overall Baseline :", rep["overall_test_metrics"]["baseline"])
    print("Overall Optimized:", rep["overall_test_metrics"]["optimized"])
    print("Clean Normal FPR :", rep["per_scenario_test"]["baseline"]["clean_normal"]["fpr"], "->", rep["per_scenario_test"]["optimized"]["clean_normal"]["fpr"])
