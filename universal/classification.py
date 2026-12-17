"""Phase A3 — Building category identification with site-disjoint validation and abstention."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder, StandardScaler

from universal.datasets import BDG2_RAW_DIR, EXTERNAL_RAW_DIR, REPO_ROOT
from universal.preprocessing import BDG2_TO_BROAD_CATEGORY, PROCESSED_DIR

UNIVERSAL_ARTIFACTS_DIR = REPO_ROOT / "universal" / "artifacts"
CLASSIFIER_PATH = UNIVERSAL_ARTIFACTS_DIR / "building_classifier.joblib"
CLASSIFIER_REPORT_PATH = UNIVERSAL_ARTIFACTS_DIR / "classification_report.json"

CATEGORIES: tuple[str, ...] = ("Residential", "Commercial", "Education", "Industrial")
ABSTENTION_THRESHOLD: float = 0.55

CLASSIFIER_FEATURE_COLUMNS: tuple[str, ...] = (
    *(f"h{h:02d}_ratio" for h in range(24)),
    "night_to_day_ratio",
    "weekend_to_weekday_ratio",
    "morning_ramp_ratio",
    "evening_peak_ratio",
    "load_factor",
    "peak_to_avg_p95",
    "cv",
    "iqr_to_median",
    "acf_24",
    "acf_168",
)


def extract_building_load_features(df: pd.DataFrame) -> dict[str, float]:
    """Compute scale-invariant hourly profile features for one building (`timestamp_utc`, `energy_kwh`)."""
    work = df[["timestamp_utc", "energy_kwh"]].dropna().copy()
    if len(work) < 168:
        raise ValueError(f"At least 168 valid hourly observations required for profiling, got {len(work)}.")

    ts = pd.to_datetime(work["timestamp_utc"], utc=True)
    # Use building local clock if already converted or approximate from UTC/offset; profile ratios rely on periodic pattern.
    hours = ts.dt.hour
    dow = ts.dt.dayofweek
    vals = pd.to_numeric(work["energy_kwh"], errors="coerce").astype(float)

    mean_v = float(vals.mean())
    std_v = float(vals.std())
    med_v = float(vals.median())
    q25, q75, p95 = np.percentile(vals, [25, 75, 95])
    scale = max(mean_v, 1e-6)

    hourly_means = vals.groupby(hours).mean().reindex(range(24)).fillna(mean_v)
    feats: dict[str, float] = {f"h{h:02d}_ratio": float(hourly_means.loc[h] / scale) for h in range(24)}

    is_night = (hours >= 22) | (hours <= 5)
    is_day = (hours >= 8) & (hours <= 17)
    night_mean = float(vals[is_night].mean()) if is_night.any() else mean_v
    day_mean = float(vals[is_day].mean()) if is_day.any() else mean_v
    feats["night_to_day_ratio"] = float(night_mean / max(day_mean, 1e-6))

    is_wknd = dow >= 5
    wknd_mean = float(vals[is_wknd].mean()) if is_wknd.any() else mean_v
    wkdy_mean = float(vals[~is_wknd].mean()) if (~is_wknd).any() else mean_v
    feats["weekend_to_weekday_ratio"] = float(wknd_mean / max(wkdy_mean, 1e-6))

    morn = vals[(hours >= 8) & (hours <= 11)].mean()
    early = vals[(hours >= 4) & (hours <= 7)].mean()
    feats["morning_ramp_ratio"] = float((morn if np.isfinite(morn) else mean_v) / max(float(early if np.isfinite(early) else mean_v), 1e-6))

    eve = vals[(hours >= 18) & (hours <= 22)].mean()
    mid = vals[(hours >= 10) & (hours <= 16)].mean()
    feats["evening_peak_ratio"] = float((eve if np.isfinite(eve) else mean_v) / max(float(mid if np.isfinite(mid) else mean_v), 1e-6))

    p95_val = max(float(p95), 1e-6)
    feats["load_factor"] = float(mean_v / p95_val)
    feats["peak_to_avg_p95"] = float(p95_val / scale)
    feats["cv"] = float(std_v / scale)
    feats["iqr_to_median"] = float((q75 - q25) / max(med_v, 1e-6))

    s_series = pd.Series(vals.to_numpy())
    acf24 = s_series.autocorr(lag=24) if len(s_series) > 48 else 0.0
    acf168 = s_series.autocorr(lag=168) if len(s_series) > 336 else 0.0
    feats["acf_24"] = float(0.0 if pd.isna(acf24) else acf24)
    feats["acf_168"] = float(0.0 if pd.isna(acf168) else acf168)
    return feats


def _build_all_bdg2_profile_table(raw_dir: Path = BDG2_RAW_DIR) -> pd.DataFrame:
    """Vectorized extraction across all >=90% covered BDG2 buildings for building-disjoint classification."""
    meta = pd.read_csv(raw_dir / "metadata.csv")
    elec = pd.read_csv(raw_dir / "electricity_cleaned.csv")
    elec_ts = pd.to_datetime(elec["timestamp"])
    hours = elec_ts.dt.hour
    dow = elec_ts.dt.dayofweek

    valid_cols = set(elec.columns) - {"timestamp"}
    cov = elec.drop(columns=["timestamp"]).notna().mean()
    meta["valid_cov"] = meta["building_id"].map(cov).fillna(0.0)
    eligible = meta[
        meta["primaryspaceusage"].isin(BDG2_TO_BROAD_CATEGORY)
        & (meta["valid_cov"] >= 0.90)
        & meta["building_id"].isin(valid_cols)
    ].copy()

    sub_df = elec[eligible["building_id"].tolist()].apply(pd.to_numeric, errors="coerce")
    sub_df = sub_df.where(sub_df >= 0.0, np.nan)

    means = sub_df.mean(axis=0).clip(lower=1e-6)
    stds = sub_df.std(axis=0).fillna(0.0)
    meds = sub_df.median(axis=0).clip(lower=1e-6)
    q25 = sub_df.quantile(0.25, axis=0)
    q75 = sub_df.quantile(0.75, axis=0)
    p95 = sub_df.quantile(0.95, axis=0).clip(lower=1e-6)

    hourly_means = sub_df.groupby(hours).mean()
    is_night = (hours >= 22) | (hours <= 5)
    is_day = (hours >= 8) & (hours <= 17)
    is_wknd = dow >= 5

    night_means = sub_df[is_night].mean(axis=0)
    day_means = sub_df[is_day].mean(axis=0).clip(lower=1e-6)
    wknd_means = sub_df[is_wknd].mean(axis=0)
    wkdy_means = sub_df[~is_wknd].mean(axis=0).clip(lower=1e-6)
    morn_means = sub_df[(hours >= 8) & (hours <= 11)].mean(axis=0)
    early_means = sub_df[(hours >= 4) & (hours <= 7)].mean(axis=0).clip(lower=1e-6)
    eve_means = sub_df[(hours >= 18) & (hours <= 22)].mean(axis=0)
    mid_means = sub_df[(hours >= 10) & (hours <= 16)].mean(axis=0).clip(lower=1e-6)

    # Autocorrelation lag 24 & 168 vectorized
    x0 = sub_df - means
    denom = (x0 ** 2).sum(axis=0).replace(0.0, np.nan)
    acf24 = ((x0.iloc[24:].to_numpy() * x0.iloc[:-24].to_numpy()).sum(axis=0)) / denom.to_numpy()
    acf168 = ((x0.iloc[168:].to_numpy() * x0.iloc[:-168].to_numpy()).sum(axis=0)) / denom.to_numpy()

    rows: list[dict[str, Any]] = []
    for idx, bmeta in enumerate(eligible.itertuples(index=False)):
        bid = str(bmeta.building_id)
        row: dict[str, Any] = {
            "building_id": bid,
            "site_id": str(bmeta.site_id),
            "building_category": BDG2_TO_BROAD_CATEGORY[str(bmeta.primaryspaceusage)],
        }
        m = float(means[bid])
        for h in range(24):
            row[f"h{h:02d}_ratio"] = float(hourly_means.loc[h, bid] / m)
        row["night_to_day_ratio"] = float(night_means[bid] / day_means[bid])
        row["weekend_to_weekday_ratio"] = float(wknd_means[bid] / wkdy_means[bid])
        row["morning_ramp_ratio"] = float(morn_means[bid] / early_means[bid])
        row["evening_peak_ratio"] = float(eve_means[bid] / mid_means[bid])
        row["load_factor"] = float(m / p95[bid])
        row["peak_to_avg_p95"] = float(p95[bid] / m)
        row["cv"] = float(stds[bid] / m)
        row["iqr_to_median"] = float((q75[bid] - q25[bid]) / meds[bid])
        row["acf_24"] = float(0.0 if np.isnan(acf24[idx]) else acf24[idx])
        row["acf_168"] = float(0.0 if np.isnan(acf168[idx]) else acf168[idx])
        rows.append(row)
    return pd.DataFrame(rows)


def train_and_evaluate_classifier(
    *,
    canonical_path: Path = PROCESSED_DIR / "canonical_hourly.csv.gz",
    classifier_path: Path = CLASSIFIER_PATH,
    report_path: Path = CLASSIFIER_REPORT_PATH,
) -> dict[str, Any]:
    """Train LogisticRegression, RandomForest, and LightGBM on site-disjoint folds and save the winner."""
    table = _build_all_bdg2_profile_table()

    # Append UCI Household & UCI Steel from preprocessed canonical cohort so UCI sites appear cleanly too.
    if canonical_path.exists():
        canon = pd.read_csv(canonical_path, usecols=["building_id", "facility_id", "dataset_id", "building_category", "timestamp_utc", "energy_kwh"])
        for ds_id, grp_id, cat in [
            ("uci_household_power", "UCI_ID235", "Residential"),
            ("uci_steel_industry", "DAEWOO_Steel", "Industrial"),
        ]:
            sub = canon[canon["dataset_id"] == ds_id]
            if not sub.empty:
                feats = extract_building_load_features(sub)
                feats["building_id"] = str(sub["building_id"].iloc[0])
                feats["site_id"] = grp_id
                feats["building_category"] = cat
                table = pd.concat([table, pd.DataFrame([feats])], ignore_index=True)

    table = table.dropna(subset=list(CLASSIFIER_FEATURE_COLUMNS)).reset_index(drop=True)
    X = table[list(CLASSIFIER_FEATURE_COLUMNS)].astype(float)
    y = table["building_category"].to_numpy()
    groups = table["site_id"].to_numpy()

    cv = StratifiedGroupKFold(n_splits=5)
    candidates = {
        "logistic_regression": Pipeline(
            [
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(max_iter=1500, class_weight="balanced", random_state=42)),
            ]
        ),
        "random_forest": RandomForestClassifier(
            n_estimators=250, class_weight="balanced", random_state=42, n_jobs=-1
        ),
        "lightgbm": lgb.LGBMClassifier(
            n_estimators=200,
            learning_rate=0.05,
            num_leaves=31,
            class_weight="balanced",
            random_state=42,
            verbosity=-1,
            n_jobs=2,
        ),
        "xgboost": xgb.XGBClassifier(
            n_estimators=200,
            learning_rate=0.05,
            max_depth=5,
            subsample=0.85,
            colsample_bytree=0.85,
            eval_metric="mlogloss",
            random_state=42,
            n_jobs=2,
        ),
    }

    eval_results: dict[str, dict[str, Any]] = {}
    best_name = ""
    best_f1 = -1.0

    splits = list(cv.split(X, y, groups))
    for name, est in candidates.items():
        oof_pred = np.empty(len(y), dtype=object)
        oof_prob = np.zeros((len(y), len(CATEGORIES)), dtype=float)
        # Map fitted classes dynamically cleanly across splits
        for tr_idx, te_idx in splits:
            from sklearn.base import clone

            model = clone(est)
            if name == "xgboost":
                le = LabelEncoder()
                y_tr_enc = le.fit_transform(y[tr_idx])
                model.fit(X.iloc[tr_idx], y_tr_enc)
                oof_pred[te_idx] = le.inverse_transform(model.predict(X.iloc[te_idx]))
                probs = model.predict_proba(X.iloc[te_idx])
                cls_order = list(le.classes_)
            else:
                model.fit(X.iloc[tr_idx], y[tr_idx])
                oof_pred[te_idx] = model.predict(X.iloc[te_idx])
                probs = model.predict_proba(X.iloc[te_idx])
                cls_order = list(model.classes_)
            for c_i, c_name in enumerate(CATEGORIES):
                if c_name in cls_order:
                    oof_prob[te_idx, c_i] = probs[:, cls_order.index(c_name)]

        macro_f1 = float(f1_score(y, oof_pred, labels=list(CATEGORIES), average="macro", zero_division=0))
        rep_dict = classification_report(y, oof_pred, labels=list(CATEGORIES), output_dict=True, zero_division=0)
        cm = confusion_matrix(y, oof_pred, labels=list(CATEGORIES)).tolist()

        # Evaluate selective predictions with confidence abstention
        max_probs = oof_prob.max(axis=1)
        accepted = max_probs >= ABSTENTION_THRESHOLD
        abstained_rate = float(1.0 - accepted.mean())
        selective_f1 = (
            float(f1_score(y[accepted], oof_pred[accepted], labels=list(CATEGORIES), average="macro", zero_division=0))
            if accepted.any()
            else 0.0
        )

        eval_results[name] = {
            "macro_f1": round(macro_f1, 4),
            "weighted_f1": round(float(rep_dict["weighted avg"]["f1-score"]), 4),
            "accuracy": round(float(rep_dict["accuracy"]), 4),
            "per_class": {
                c: {
                    "precision": round(float(rep_dict[c]["precision"]), 4),
                    "recall": round(float(rep_dict[c]["recall"]), 4),
                    "f1": round(float(rep_dict[c]["f1-score"]), 4),
                    "support": int(rep_dict[c]["support"]),
                }
                for c in CATEGORIES
            },
            "confusion_matrix_labels": list(CATEGORIES),
            "confusion_matrix": cm,
            "abstention_threshold": ABSTENTION_THRESHOLD,
            "abstention_rate": round(abstained_rate, 4),
            "selective_macro_f1": round(selective_f1, 4),
        }
        if macro_f1 > best_f1:
            best_f1 = macro_f1
            best_name = name

    # Fit selected winning classifier across all profiled buildings and persist bundle + checksum.
    winner = candidates[best_name]
    if best_name == "xgboost":
        le_full = LabelEncoder()
        winner.fit(X, le_full.fit_transform(y))
        winner_classes = list(le_full.classes_)
    else:
        winner.fit(X, y)
        winner_classes = list(winner.classes_)

    classifier_path.parent.mkdir(parents=True, exist_ok=True)
    bundle = {
        "model_name": best_name,
        "estimator": winner,
        "classes": winner_classes,
        "feature_columns": list(CLASSIFIER_FEATURE_COLUMNS),
        "categories": list(CATEGORIES),
        "abstention_threshold": ABSTENTION_THRESHOLD,
        "trained_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    joblib.dump(bundle, classifier_path, compress=3)
    artifact_sha = hashlib.sha256(classifier_path.read_bytes()).hexdigest()

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_buildings_evaluated": int(len(table)),
        "unique_sites_grouped": int(table["site_id"].nunique()),
        "domain_counts": table["building_category"].value_counts().to_dict(),
        "evaluation_protocol": "5-fold StratifiedGroupKFold grouped by site_id (site- & building-disjoint)",
        "selected_model": best_name,
        "artifact_path": str(classifier_path.relative_to(REPO_ROOT)),
        "artifact_sha256": artifact_sha,
        "models": eval_results,
        "known_limitations": (
            "BDG2 Commercial/Education buildings share substantial daytime schedule overlap across campuses, "
            "and Industrial representation is smaller (~25 sites/facilities). Confidence below 0.55 triggers "
            "UNKNOWN/confirmation-required rather than forced labeling."
        ),
    }
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def classify_building_load(
    df: pd.DataFrame,
    *,
    classifier_path: Path = CLASSIFIER_PATH,
    threshold: float = ABSTENTION_THRESHOLD,
) -> dict[str, Any]:
    """Predict building category from hourly load with explicit UNKNOWN abstention on low confidence."""
    bundle = joblib.load(classifier_path)
    feats = extract_building_load_features(df)
    X = pd.DataFrame([[feats[c] for c in bundle["feature_columns"]]], columns=bundle["feature_columns"], dtype=float)
    est = bundle["estimator"]
    probs = est.predict_proba(X)[0]
    cls_names = [str(c) for c in (bundle.get("classes") or getattr(est, "classes_", CATEGORIES))]
    prob_map = {cls_names[i]: round(float(probs[i]), 4) for i in range(len(cls_names))}
    best_idx = int(np.argmax(probs))
    best_cat = cls_names[best_idx]
    best_conf = float(probs[best_idx])

    if best_conf < threshold:
        return {
            "predicted_category": "UNKNOWN",
            "top_candidate": best_cat,
            "confidence": round(best_conf, 4),
            "requires_confirmation": True,
            "probabilities": prob_map,
        }
    return {
        "predicted_category": best_cat,
        "top_candidate": best_cat,
        "confidence": round(best_conf, 4),
        "requires_confirmation": False,
        "probabilities": prob_map,
    }


if __name__ == "__main__":
    res = train_and_evaluate_classifier()
    print(json.dumps(res, indent=2))
