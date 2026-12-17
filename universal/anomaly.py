"""Phase A7 — Multi-method anomaly detection separating data-quality faults from operational events."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import RobustScaler


def detect_anomalies(
    df: pd.DataFrame,
    *,
    building_id: str,
    meter_id: str = "main_meter",
    predictions_df: pd.DataFrame | None = None,
    mad_threshold: float = 3.5,
    flatline_hours: int = 6,
    max_alerts: int = 100,
) -> list[dict[str, Any]]:
    """Detect operational anomalies & meter data-quality faults with full supporting evidence.

    Separates `data_quality` anomalies (negatives, missing gaps, stuck meters, abrupt drops)
    from `operational` events (MAD spikes, IsolationForest outliers, forecast residual deviations)
    without falsely claiming certainty on physical fault diagnosis.
    """
    if df.empty:
        return []

    work = df.sort_values("timestamp_utc").reset_index(drop=True).copy()
    work["ts"] = pd.to_datetime(work["timestamp_utc"], utc=True)
    work["kwh"] = pd.to_numeric(work["energy_kwh"], errors="coerce").astype(float)
    alerts: list[dict[str, Any]] = []

    def _add(
        *,
        ts_str: str,
        severity: str,
        observed: float | None,
        expected: float | None,
        method: str,
        anomaly_class: str,
        explanation: str,
        quality_note: str,
    ) -> None:
        alerts.append(
            {
                "building_id": building_id,
                "meter_id": meter_id,
                "timestamp": ts_str,
                "severity": severity,
                "observed_value": None if observed is None or not np.isfinite(observed) else round(float(observed), 3),
                "expected_value": None if expected is None or not np.isfinite(expected) else round(float(expected), 3),
                "detection_method": method,
                "anomaly_class": anomaly_class,
                "supporting_explanation": explanation,
                "data_quality": quality_note,
                "investigation_status": "open",
            }
        )

    # 1. Data quality: negative values & missing timestamp gaps
    neg_rows = work[work["kwh"] < 0.0]
    for r in neg_rows.itertuples(index=False):
        _add(
            ts_str=str(r.timestamp_utc),
            severity="high",
            observed=float(r.kwh),
            expected=0.0,
            method="non_negative_bound_check",
            anomaly_class="data_quality",
            explanation="Negative electricity reading violates physical energy integration bounds.",
            quality_note="sensor_or_sign_fault",
        )

    diffs = work["ts"].diff()
    gap_rows = work[diffs > pd.Timedelta(hours=1)]
    for idx in gap_rows.index:
        gap_h = int(diffs.loc[idx].total_seconds() // 3600) - 1
        _add(
            ts_str=str(work.loc[idx, "timestamp_utc"]),
            severity="medium" if gap_h < 6 else "high",
            observed=None,
            expected=float(work["kwh"].median()) if work["kwh"].notna().any() else None,
            method="interval_continuity_check",
            anomaly_class="data_quality",
            explanation=f"Missing {gap_h} hourly interval(s) prior to this timestamp.",
            quality_note="missing_readings",
        )

    # 2. Data quality: stuck / flatline positive meter (>= flatline_hours identical positive readings)
    valid = work[work["kwh"].notna() & (work["kwh"] >= 0.0)].reset_index(drop=True)
    if len(valid) >= flatline_hours:
        vals = valid["kwh"].to_numpy()
        run_len = 1
        for i in range(1, len(vals)):
            if abs(vals[i] - vals[i - 1]) <= 1e-6 and vals[i] > 0.0:
                run_len += 1
                if run_len == flatline_hours:
                    _add(
                        ts_str=str(valid.loc[i, "timestamp_utc"]),
                        severity="medium",
                        observed=float(vals[i]),
                        expected=None,
                        method="stuck_meter_flatline",
                        anomaly_class="data_quality",
                        explanation=f"Meter held constant at {vals[i]:.2f} kWh across {flatline_hours}+ consecutive hours.",
                        quality_note="possible_frozen_telemetry",
                    )
            else:
                run_len = 1

    # 3. Data quality / shutdown check: abrupt drop to 0 from high rolling median
    if len(valid) >= 12:
        roll_med = valid["kwh"].rolling(24, min_periods=6).median().shift(1)
        resets = valid[(valid["kwh"] <= 0.01) & (roll_med > 20.0)]
        for idx in resets.index[:10]:
            _add(
                ts_str=str(valid.loc[idx, "timestamp_utc"]),
                severity="medium",
                observed=float(valid.loc[idx, "kwh"]),
                expected=float(roll_med.loc[idx]),
                method="abrupt_zero_drop_or_reset",
                anomaly_class="data_quality",
                explanation=f"Sudden drop to {valid.loc[idx, 'kwh']:.2f} kWh from trailing median {roll_med.loc[idx]:.2f} kWh (meter outage or unscheduled shutdown).",
                quality_note="meter_dropout_or_shutdown",
            )

    # 4. Operational anomaly: Robust MAD Z-score spikes
    if len(valid) >= 24:
        med = float(valid["kwh"].median())
        mad = float(np.median(np.abs(valid["kwh"] - med)))
        if mad > 1e-6:
            z = 0.6745 * (valid["kwh"] - med) / mad
            roll7 = valid["kwh"].rolling(7, center=True, min_periods=3).median().bfill().ffill()
            spikes = valid[(z > mad_threshold) & (valid["kwh"] > 1.75 * np.maximum(roll7, 0.1))]
            for idx in spikes.index[:25]:
                _add(
                    ts_str=str(valid.loc[idx, "timestamp_utc"]),
                    severity="high" if float(z.loc[idx]) > 5.0 else "medium",
                    observed=float(valid.loc[idx, "kwh"]),
                    expected=float(roll7.loc[idx]),
                    method="robust_mad_zscore",
                    anomaly_class="operational",
                    explanation=f"Consumption {valid.loc[idx, 'kwh']:.2f} kWh exceeded rolling median {roll7.loc[idx]:.2f} kWh (MAD Z={z.loc[idx]:.2f}).",
                    quality_note="ok",
                )

    # 5. Operational anomaly: Optimized IsolationForest multivariate detector (only when >= 48 hours exist)
    if len(valid) >= 48:
        kwh_s = valid["kwh"]
        roll_med_24 = kwh_s.rolling(24, min_periods=1).median().clip(lower=0.5)
        roll_med_168 = kwh_s.rolling(168, min_periods=24).median().fillna(roll_med_24).clip(lower=0.5)
        roll_mean_24 = kwh_s.rolling(24, min_periods=1).mean()
        roll_std_24 = kwh_s.rolling(24, min_periods=2).std().fillna(1.0).clip(lower=0.5)
        lag_1 = kwh_s.shift(1).fillna(kwh_s)
        lag_24 = kwh_s.shift(24).fillna(roll_med_24)
        lag_168 = kwh_s.shift(168).fillna(roll_med_168)
        hr = valid["ts"].dt.hour.to_numpy(dtype=float)
        dw = valid["ts"].dt.dayofweek.to_numpy(dtype=float)

        iso_df = pd.DataFrame(
            {
                "norm_kwh": kwh_s / roll_med_168,
                "ratio_168": (kwh_s + 0.1) / (lag_168 + 0.1),
                "rolling_z_24": (kwh_s - roll_mean_24) / roll_std_24,
                "diff1_norm": (kwh_s - lag_1) / roll_med_24,
                "diff24_norm": (kwh_s - lag_24) / roll_med_24,
                "hour_sin": np.sin(2.0 * np.pi * hr / 24.0),
                "hour_cos": np.cos(2.0 * np.pi * hr / 24.0),
                "dow_sin": np.sin(2.0 * np.pi * dw / 7.0),
                "dow_cos": np.cos(2.0 * np.pi * dw / 7.0),
                "weekend": (dw >= 5).astype(float),
            }
        )
        base_end = int(len(iso_df) * 0.60) if len(iso_df) >= 168 else len(iso_df)
        scaler = RobustScaler()
        X_base = scaler.fit_transform(iso_df.iloc[:base_end])
        X_all = scaler.transform(iso_df)

        iso = IsolationForest(
            n_estimators=150,
            max_samples=min(256, len(X_base)),
            contamination="auto",
            max_features=0.8,
            random_state=42,
        )
        iso.fit(X_base)
        base_scores = -iso.decision_function(X_base)
        all_scores = -iso.decision_function(X_all)
        tau = float(np.quantile(base_scores, 0.999))
        out_idx = valid.index[all_scores > tau]
        for idx in out_idx[:15]:
            _add(
                ts_str=str(valid.loc[idx, "timestamp_utc"]),
                severity="low",
                observed=float(valid.loc[idx, "kwh"]),
                expected=float(roll_med_24.loc[idx]),
                method="isolation_forest",
                anomaly_class="operational",
                explanation="Multivariate IsolationForest (scale-normalized causal features) flagged load/hour/ramp deviation relative to baseline patterns (statistical alert, not a hardware fault diagnosis).",
                quality_note="ok",
            )

    # 6. Operational anomaly: Sustained excessive baseload shift (rolling 48h 10th-pct > 2.0x trailing 14d baseline p10)
    if len(valid) >= 24 * 14:
        roll_p10_48h = valid["kwh"].rolling(48, min_periods=24).quantile(0.10)
        base_p10_14d = valid["kwh"].rolling(24 * 14, min_periods=24 * 7).quantile(0.10).shift(48)
        baseload_shifts = valid[(roll_p10_48h > 2.0 * np.maximum(base_p10_14d, 1.0)) & (roll_p10_48h - base_p10_14d > 2.0)]
        for idx in baseload_shifts.index[::24][:5]:
            _add(
                ts_str=str(valid.loc[idx, "timestamp_utc"]),
                severity="medium",
                observed=float(roll_p10_48h.loc[idx]),
                expected=float(base_p10_14d.loc[idx]),
                method="sustained_baseload_shift",
                anomaly_class="operational",
                explanation=f"48h 10th-percentile baseload ({roll_p10_48h.loc[idx]:.2f} kWh/h) rose >2x over 14-day baseline ({base_p10_14d.loc[idx]:.2f} kWh/h).",
                quality_note="ok",
            )

    # 7. Operational anomaly: Weekend waste where weekend mean exceeds weekday median by >1.15x
    if len(valid) >= 168:
        is_wknd = valid["ts"].dt.dayofweek >= 5
        wkday_med = float(valid.loc[~is_wknd, "kwh"].median()) if (~is_wknd).any() else 0.0
        wknd_high = valid[is_wknd & (valid["kwh"] > max(wkday_med * 1.15, 2.0))]
        if wkday_med > 1.0 and len(wknd_high) >= 6:
            peak_idx = int(wknd_high["kwh"].idxmax())
            _add(
                ts_str=str(valid.loc[peak_idx, "timestamp_utc"]),
                severity="medium",
                observed=float(valid.loc[peak_idx, "kwh"]),
                expected=wkday_med,
                method="weekend_load_anomaly",
                anomaly_class="operational",
                explanation=f"Weekend interval reached {valid.loc[peak_idx, 'kwh']:.2f} kWh against weekday median {wkday_med:.2f} kWh across {len(wknd_high)} elevated weekend hours.",
                quality_note="ok",
            )

    # 8. Operational anomaly: Forecast residual outliers when predicted actuals supplied
    if predictions_df is not None and not predictions_df.empty and "predicted_kwh" in predictions_df.columns:
        merged = valid.merge(predictions_df[["timestamp_utc", "predicted_kwh"]], on="timestamp_utc", how="inner")
        if len(merged) >= 6:
            resids = np.abs(merged["kwh"] - pd.to_numeric(merged["predicted_kwh"], errors="coerce"))
            r_med = float(resids.median())
            r_mad = max(float(np.median(np.abs(resids - r_med))), 1.0)
            bad = merged[resids > max(r_med + 3.5 * r_mad, 0.35 * np.maximum(merged["predicted_kwh"], 1.0))]
            for idx in bad.index[:20]:
                _add(
                    ts_str=str(merged.loc[idx, "timestamp_utc"]),
                    severity="medium",
                    observed=float(merged.loc[idx, "kwh"]),
                    expected=float(merged.loc[idx, "predicted_kwh"]),
                    method="forecast_residual_threshold",
                    anomaly_class="operational",
                    explanation=f"Actual consumption deviated from model forecast by {abs(merged.loc[idx, 'kwh'] - merged.loc[idx, 'predicted_kwh']):.2f} kWh.",
                    quality_note="ok",
                )

    return alerts[:max_alerts]
