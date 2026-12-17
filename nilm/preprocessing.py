"""Phase B2: High-frequency NILM signal preprocessing, strict chronological splitting, and causal windowing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from nilm.datasets import UCI_HOUSEHOLD_1MIN_CSV_GZ, UCI_SUBMETERS

TARGET_CIRCUITS: tuple[str, ...] = (
    "kitchen_submeter",
    "laundry_submeter",
    "hvac_water_heater",
)

ON_THRESHOLDS_W: dict[str, float] = {
    code: float(meta["on_threshold_watts"]) for code, meta in UCI_SUBMETERS.items()
}


class InsufficientResolutionError(ValueError):
    """Raised when meter sampling resolution is too coarse for NILM disaggregation."""


def normalize_high_freq_series(
    df: pd.DataFrame,
    timestamp_col: str = "timestamp_utc",
    value_col: str = "value",
    unit: str = "W",
    expected_interval_seconds: int = 60,
) -> pd.DataFrame:
    """Validate sampling interval <= 60s and return UTC-sorted Series in Watts + kWh."""
    if expected_interval_seconds > 60:
        raise InsufficientResolutionError(
            f"INSUFFICIENT_RESOLUTION: NILM requires <=60s telemetry; received {expected_interval_seconds}s interval."
        )
    if df.empty:
        return pd.DataFrame(columns=["timestamp_utc", "aggregate_w", "energy_kwh", "is_valid"])

    work = df.copy()
    work["timestamp_utc"] = pd.to_datetime(work[timestamp_col], utc=True)
    work = work.sort_values("timestamp_utc").drop_duplicates("timestamp_utc", keep="last").reset_index(drop=True)

    if len(work) >= 3:
        deltas = work["timestamp_utc"].diff().dropna().dt.total_seconds()
        positive_deltas = deltas[deltas > 0]
        if not positive_deltas.empty:
            median_dt = float(positive_deltas.median())
            if median_dt > 90.0:
                raise InsufficientResolutionError(
                    f"INSUFFICIENT_RESOLUTION: observed median interval {median_dt:.1f}s exceeds 60s NILM limit."
                )

    vals = pd.to_numeric(work[value_col], errors="coerce").astype(float)
    unit_norm = unit.strip().lower()
    if unit_norm == "w":
        watts = vals
        kwh = vals * (expected_interval_seconds / 3600.0) / 1000.0
    elif unit_norm == "kw":
        watts = vals * 1000.0
        kwh = vals * (expected_interval_seconds / 3600.0)
    elif unit_norm in {"wh", "wh/min"}:
        factor = 3600.0 / float(expected_interval_seconds)
        watts = vals * factor
        kwh = vals / 1000.0
    elif unit_norm in {"kwh", "kwh/min"}:
        factor = 3600.0 / float(expected_interval_seconds)
        watts = vals * 1000.0 * factor
        kwh = vals
    else:
        raise ValueError(f"Unsupported NILM unit: {unit}")

    valid = np.isfinite(watts) & (watts >= 0.0)
    return pd.DataFrame(
        {
            "timestamp_utc": work["timestamp_utc"],
            "aggregate_w": np.where(valid, watts, np.nan),
            "energy_kwh": np.where(valid, kwh, np.nan),
            "is_valid": valid,
        }
    )


def load_uci_nilm_frame(
    csv_gz_path: Any = UCI_HOUSEHOLD_1MIN_CSV_GZ,
    max_rows: int | None = None,
) -> pd.DataFrame:
    """Load real 1-minute UCI household data into physical Watts + unallocated residual."""
    df = pd.read_csv(
        csv_gz_path,
        usecols=[
            "timestamp_utc",
            "Global_active_power",
            "Sub_metering_1",
            "Sub_metering_2",
            "Sub_metering_3",
        ],
        nrows=max_rows,
    )
    df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True)
    df = df.sort_values("timestamp_utc").reset_index(drop=True)

    df["aggregate_w"] = pd.to_numeric(df["Global_active_power"], errors="coerce") * 1000.0
    df["kitchen_submeter_w"] = pd.to_numeric(df["Sub_metering_1"], errors="coerce") * 60.0
    df["laundry_submeter_w"] = pd.to_numeric(df["Sub_metering_2"], errors="coerce") * 60.0
    df["hvac_water_heater_w"] = pd.to_numeric(df["Sub_metering_3"], errors="coerce") * 60.0

    valid = (
        df["aggregate_w"].notna()
        & (df["aggregate_w"] >= 0.0)
        & df["kitchen_submeter_w"].notna()
        & df["laundry_submeter_w"].notna()
        & df["hvac_water_heater_w"].notna()
    )
    df["is_valid"] = valid
    sub_sum = (
        df["kitchen_submeter_w"]
        + df["laundry_submeter_w"]
        + df["hvac_water_heater_w"]
    )
    df["unallocated_residual_w"] = np.where(
        valid, np.maximum(0.0, df["aggregate_w"] - sub_sum), np.nan
    )
    return df


@dataclass
class NilmSplitResult:
    train_df: pd.DataFrame
    val_df: pd.DataFrame
    test_df: pd.DataFrame
    scaler_mean: float
    scaler_std: float
    quality_summary: dict[str, Any]


def chronological_nilm_split(
    df: pd.DataFrame,
    window_size: int = 60,
    train_frac: float = 0.70,
    val_frac: float = 0.15,
) -> NilmSplitResult:
    """Strictly chronological split with boundary exclusion gap >= 2 * window_size minutes."""
    n = len(df)
    gap = max(120, window_size * 2)
    train_end = int(n * train_frac)
    val_start = train_end + gap
    val_end = min(n - gap - 10, int(n * (train_frac + val_frac)))
    test_start = val_end + gap

    if val_start >= val_end or test_start >= n:
        raise ValueError("Dataset too short for chronological NILM split with leakage gap.")

    train_df = df.iloc[:train_end].copy()
    val_df = df.iloc[val_start:val_end].copy()
    test_df = df.iloc[test_start:].copy()

    valid_train = train_df.loc[train_df["is_valid"], "aggregate_w"].to_numpy(dtype=np.float64)
    scaler_mean = float(np.mean(valid_train))
    scaler_std = float(max(np.std(valid_train), 1.0))

    summary = {
        "total_rows": int(n),
        "valid_rows": int(df["is_valid"].sum()),
        "missing_rows": int((~df["is_valid"]).sum()),
        "gap_minutes_per_boundary": int(gap),
        "train_rows": int(len(train_df)),
        "val_rows": int(len(val_df)),
        "test_rows": int(len(test_df)),
        "train_range": [
            train_df["timestamp_utc"].iloc[0].isoformat(),
            train_df["timestamp_utc"].iloc[-1].isoformat(),
        ],
        "val_range": [
            val_df["timestamp_utc"].iloc[0].isoformat(),
            val_df["timestamp_utc"].iloc[-1].isoformat(),
        ],
        "test_range": [
            test_df["timestamp_utc"].iloc[0].isoformat(),
            test_df["timestamp_utc"].iloc[-1].isoformat(),
        ],
        "scaler_mean_w": round(scaler_mean, 4),
        "scaler_std_w": round(scaler_std, 4),
    }
    return NilmSplitResult(
        train_df=train_df,
        val_df=val_df,
        test_df=test_df,
        scaler_mean=scaler_mean,
        scaler_std=scaler_std,
        quality_summary=summary,
    )


def build_causal_sequence_windows(
    frame: pd.DataFrame,
    indices: np.ndarray,
    window_size: int,
    scaler_mean: float,
    scaler_std: float,
) -> tuple[np.ndarray, np.ndarray | None]:
    """Build strictly causal windows [t - window_size + 1 .. t] with zero future samples."""
    agg = frame["aggregate_w"].ffill().fillna(scaler_mean).to_numpy(dtype=np.float32)
    norm_agg = (agg - float(scaler_mean)) / float(scaler_std)

    ts = pd.to_datetime(frame["timestamp_utc"], utc=True)
    hour_frac = (ts.dt.hour + ts.dt.minute / 60.0).to_numpy(dtype=np.float32)
    hod_sin = np.sin(2.0 * np.pi * hour_frac / 24.0).astype(np.float32)
    hod_cos = np.cos(2.0 * np.pi * hour_frac / 24.0).astype(np.float32)

    valid_idx = indices[indices >= (window_size - 1)]
    x = np.empty((len(valid_idx), 3, window_size), dtype=np.float32)
    for row_i, t in enumerate(valid_idx):
        s = t - window_size + 1
        e = t + 1
        x[row_i, 0, :] = norm_agg[s:e]
        x[row_i, 1, :] = hod_sin[s:e]
        x[row_i, 2, :] = hod_cos[s:e]

    target_cols = ["kitchen_submeter_w", "laundry_submeter_w", "hvac_water_heater_w"]
    if all(c in frame.columns for c in target_cols):
        y = frame.iloc[valid_idx][target_cols].to_numpy(dtype=np.float32)
    else:
        y = None
    return x, y
