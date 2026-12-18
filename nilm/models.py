"""Phase B3: Compact causal PyTorch Seq2Point 1D-CNN and empirical baseline for 1-minute NILM."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import threading
import time
from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset

from nilm.preprocessing import (
    ON_THRESHOLDS_W,
    TARGET_CIRCUITS,
    build_causal_sequence_windows,
    chronological_nilm_split,
    load_uci_nilm_frame,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
NILM_ARTIFACTS_DIR = PROJECT_ROOT / "nilm" / "artifacts"
CNN_WEIGHTS_PATH = NILM_ARTIFACTS_DIR / "seq2point_cnn.pt"
BASELINE_ARTIFACT_PATH = NILM_ARTIFACTS_DIR / "baseline_profile.json"
EVAL_REPORT_PATH = NILM_ARTIFACTS_DIR / "nilm_deployed_evaluation.json"
MANIFEST_PATH = NILM_ARTIFACTS_DIR / "nilm_manifest.json"

WINDOW_SIZE = 60  # Strictly causal 60-minute trailing window (zero lookahead latency)
SUBMETER_COLS = ["kitchen_submeter_w", "laundry_submeter_w", "hvac_water_heater_w"]


class CausalSeq2PointCNN(nn.Module):
    """Compact CPU-friendly 1D-CNN predicting instant circuit power from causal trailing 60-min windows."""

    def __init__(self, in_channels: int = 3, window_size: int = WINDOW_SIZE, num_targets: int = 3) -> None:
        super().__init__()
        self.in_channels = in_channels
        self.window_size = window_size
        self.conv = nn.Sequential(
            nn.Conv1d(in_channels, 32, kernel_size=5, padding=0),
            nn.ReLU(),
            nn.Conv1d(32, 48, kernel_size=5, padding=0),
            nn.ReLU(),
            nn.Conv1d(48, 48, kernel_size=3, padding=0),
            nn.ReLU(),
        )
        self.head = nn.Sequential(
            nn.Linear(48 * 2, 64),
            nn.ReLU(),
            nn.Linear(64, num_targets),
            nn.ReLU(),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        feat = self.conv(x)
        pooled_mean = feat.mean(dim=-1)
        latest_step = feat[:, :, -1]
        return self.head(torch.cat([pooled_mean, latest_step], dim=-1))


class CausalSeq2PointCNNLSTM(nn.Module):
    """Enhanced causal 1D-CNN + LSTM with multi-task ON/OFF gate & power regression."""

    def __init__(self, in_channels: int = 8, window_size: int = 90, num_targets: int = 3) -> None:
        super().__init__()
        self.in_channels = in_channels
        self.window_size = window_size
        self.conv = nn.Sequential(
            nn.Conv1d(in_channels, 32, kernel_size=5, padding=2),
            nn.BatchNorm1d(32),
            nn.GELU(),
            nn.Conv1d(32, 48, kernel_size=3, padding=1),
            nn.BatchNorm1d(48),
            nn.GELU(),
        )
        self.lstm = nn.LSTM(input_size=48, hidden_size=64, num_layers=1, batch_first=True)
        self.shared = nn.Sequential(
            nn.Linear(64 * 2, 64),
            nn.GELU(),
        )
        self.power_head = nn.Linear(64, num_targets)
        self.gate_head = nn.Linear(64, num_targets)
        self.softplus = nn.Softplus(beta=3.0)

    def forward_with_logits(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        feat = self.conv(x)
        seq = feat.permute(0, 2, 1)
        lstm_out, _ = self.lstm(seq)
        pooled_mean = lstm_out.mean(dim=1)
        latest_step = lstm_out[:, -1, :]
        h = self.shared(torch.cat([pooled_mean, latest_step], dim=-1))
        power = self.softplus(self.power_head(h))
        gate_logits = self.gate_head(h)
        return power, gate_logits

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        power, gate_logits = self.forward_with_logits(x)
        return power * torch.sigmoid(gate_logits)


def compute_enhanced_nilm_channels(
    frame: pd.DataFrame, scaler_mean: float, scaler_std: float
) -> np.ndarray:
    """Build 8 strictly causal 1-minute signal channels for CausalSeq2PointCNNLSTM."""
    agg = pd.to_numeric(frame["aggregate_w"], errors="coerce").ffill().fillna(scaler_mean).to_numpy(dtype=np.float32)
    norm_agg = (agg - float(scaler_mean)) / float(scaler_std)

    s_norm = pd.Series(norm_agg)
    diff1 = np.diff(norm_agg, prepend=norm_agg[0]).astype(np.float32)
    roll_std10 = s_norm.rolling(10, min_periods=1).std().fillna(0.0).to_numpy(dtype=np.float32)
    roll_min30 = s_norm.rolling(30, min_periods=1).min().to_numpy(dtype=np.float32)

    ts = pd.to_datetime(frame["timestamp_utc"], utc=True)
    hour_frac = (ts.dt.hour + ts.dt.minute / 60.0).to_numpy(dtype=np.float32)
    hod_sin = np.sin(2.0 * np.pi * hour_frac / 24.0).astype(np.float32)
    hod_cos = np.cos(2.0 * np.pi * hour_frac / 24.0).astype(np.float32)
    dow = ts.dt.dayofweek.to_numpy(dtype=np.float32)
    dow_sin = np.sin(2.0 * np.pi * dow / 7.0).astype(np.float32)
    dow_cos = np.cos(2.0 * np.pi * dow / 7.0).astype(np.float32)

    return np.stack([norm_agg, diff1, roll_std10, roll_min30, hod_sin, hod_cos, dow_sin, dow_cos], axis=0)


class StratifiedEmpiricalBaseline:
    """Lookup baseline trained strictly on training split: (hour_utc, aggregate_power_bin) -> mean circuit shares."""

    def __init__(self, bin_edges_w: np.ndarray, lookup_table: dict[str, list[float]], fallback_shares: list[float]) -> None:
        self.bin_edges_w = bin_edges_w
        self.lookup_table = lookup_table
        self.fallback_shares = fallback_shares

    @classmethod
    def fit(cls, train_df: pd.DataFrame) -> "StratifiedEmpiricalBaseline":
        valid = train_df[train_df["is_valid"]].copy()
        agg = valid["aggregate_w"].to_numpy(dtype=np.float64)
        edges = np.quantile(agg, [0.0, 0.25, 0.5, 0.7, 0.85, 0.95, 1.0])
        edges = np.unique(edges)
        if len(edges) < 2:
            edges = np.array([0.0, 10000.0])

        ts = pd.to_datetime(valid["timestamp_utc"], utc=True)
        valid["hour"] = ts.dt.hour
        valid["p_bin"] = np.clip(np.digitize(agg, edges[1:-1], right=False), 0, max(0, len(edges) - 2))

        denom = np.maximum(agg, 1.0)
        for idx, col in enumerate(SUBMETER_COLS):
            valid[f"share_{idx}"] = np.clip(valid[col].to_numpy(dtype=np.float64) / denom, 0.0, 1.0)

        grouped = valid.groupby(["hour", "p_bin"])[["share_0", "share_1", "share_2"]].mean()
        lookup = {
            f"{int(h)}_{int(b)}": [float(row["share_0"]), float(row["share_1"]), float(row["share_2"])]
            for (h, b), row in grouped.iterrows()
        }
        fallback = [float(valid[f"share_{i}"].mean()) for i in range(3)]
        return cls(bin_edges_w=edges, lookup_table=lookup, fallback_shares=fallback)

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        agg = np.maximum(0.0, pd.to_numeric(frame["aggregate_w"], errors="coerce").fillna(0.0).to_numpy(dtype=np.float64))
        ts = pd.to_datetime(frame["timestamp_utc"], utc=True)
        hours = ts.dt.hour.to_numpy(dtype=int)
        bins = np.clip(np.digitize(agg, self.bin_edges_w[1:-1], right=False), 0, max(0, len(self.bin_edges_w) - 2))
        out = np.zeros((len(agg), 3), dtype=np.float64)
        for i in range(len(agg)):
            shares = self.lookup_table.get(f"{hours[i]}_{bins[i]}", self.fallback_shares)
            out[i] = agg[i] * np.asarray(shares, dtype=np.float64)
        return conserve_energy_predictions(out, agg)

    def to_dict(self) -> dict[str, Any]:
        return {
            "bin_edges_w": [float(x) for x in self.bin_edges_w],
            "lookup_table": self.lookup_table,
            "fallback_shares": self.fallback_shares,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "StratifiedEmpiricalBaseline":
        return cls(
            bin_edges_w=np.asarray(payload["bin_edges_w"], dtype=np.float64),
            lookup_table=payload["lookup_table"],
            fallback_shares=[float(x) for x in payload["fallback_shares"]],
        )


def conserve_energy_predictions(pred_w: np.ndarray, aggregate_w: np.ndarray) -> np.ndarray:
    """Enforce non-negativity and sum(submeters) <= aggregate_w via proportional clamping."""
    cleaned = np.nan_to_num(np.asarray(pred_w, dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0)
    cleaned = np.maximum(0.0, cleaned)
    agg = np.maximum(0.0, np.nan_to_num(np.asarray(aggregate_w, dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0))
    row_sum = cleaned.sum(axis=1)
    exceed = row_sum > agg
    if np.any(exceed):
        scale = np.ones_like(row_sum, dtype=np.float64)
        scale[exceed] = np.where(row_sum[exceed] > 0.0, agg[exceed] / row_sum[exceed], 0.0)
        cleaned = cleaned * scale[:, None]
    return cleaned


def _sample_balanced_indices(frame: pd.DataFrame, max_samples: int, seed: int = 42) -> np.ndarray:
    rng = np.random.default_rng(seed)
    valid_mask = frame["is_valid"].to_numpy()
    valid_pos = np.flatnonzero(valid_mask)
    valid_pos = valid_pos[valid_pos >= (WINDOW_SIZE - 1)]
    if len(valid_pos) <= max_samples:
        return np.sort(valid_pos)

    sub_vals = frame.iloc[valid_pos][SUBMETER_COLS].to_numpy(dtype=np.float32)
    thresholds = np.array([ON_THRESHOLDS_W[c] for c in TARGET_CIRCUITS], dtype=np.float32)
    any_on = np.any(sub_vals >= thresholds[None, :], axis=1)
    on_idx = valid_pos[any_on]
    off_idx = valid_pos[~any_on]

    n_on = min(len(on_idx), int(max_samples * 0.65))
    n_off = min(len(off_idx), max_samples - n_on)
    chosen = np.concatenate([
        rng.choice(on_idx, size=n_on, replace=False) if n_on > 0 else np.empty(0, dtype=int),
        rng.choice(off_idx, size=n_off, replace=False) if n_off > 0 else np.empty(0, dtype=int),
    ])
    return np.sort(chosen)


def predict_frame_with_cnn(
    model: Any,
    frame: pd.DataFrame,
    scaler_mean: float,
    scaler_std: float,
    batch_size: int = 4096,
    return_raw: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """Predict on every row >= win_size - 1 causally in batches using tensor unfold."""
    model.eval()
    in_channels = int(getattr(model, "in_channels", 3))
    win_size = int(getattr(model, "window_size", WINDOW_SIZE))

    agg_raw = pd.to_numeric(frame["aggregate_w"], errors="coerce")
    agg = agg_raw.ffill().fillna(scaler_mean).to_numpy(dtype=np.float32)

    if in_channels == 8:
        series = torch.from_numpy(compute_enhanced_nilm_channels(frame, scaler_mean, scaler_std))
    else:
        norm_agg = (agg - float(scaler_mean)) / float(scaler_std)
        ts = pd.to_datetime(frame["timestamp_utc"], utc=True)
        hour_frac = (ts.dt.hour + ts.dt.minute / 60.0).to_numpy(dtype=np.float32)
        hod_sin = np.sin(2.0 * np.pi * hour_frac / 24.0).astype(np.float32)
        hod_cos = np.cos(2.0 * np.pi * hour_frac / 24.0).astype(np.float32)
        series = torch.from_numpy(np.stack([norm_agg, hod_sin, hod_cos], axis=0))

    if series.shape[1] < win_size:
        pad = win_size - 1
        series = torch.nn.functional.pad(series, (pad, 0), mode="replicate")
        start_idx = 0
    else:
        start_idx = win_size - 1

    windows = series.unfold(dimension=1, size=win_size, step=1).permute(1, 0, 2).contiguous()
    preds = []
    with torch.no_grad():
        for i in range(0, len(windows), batch_size):
            batch = windows[i : i + batch_size]
            preds.append(model(batch).cpu().numpy())
    raw_pred = np.concatenate(preds, axis=0) if preds else np.zeros((0, 3), dtype=np.float32)

    if len(frame) < win_size:
        raw_pred = raw_pred[-len(frame):]
        target_agg = agg
        conserved = conserve_energy_predictions(raw_pred, target_agg)
        return (conserved, raw_pred, np.arange(len(frame))) if return_raw else (conserved, np.arange(len(frame)))  # type: ignore[return-value]

    valid_indices = np.arange(start_idx, len(frame))
    target_agg = agg[valid_indices]
    conserved = conserve_energy_predictions(raw_pred, target_agg)
    if return_raw:
        return conserved, raw_pred.astype(np.float64), valid_indices  # type: ignore[return-value]
    return conserved, valid_indices


def compute_nilm_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    aggregate_w: np.ndarray,
    valid_mask: np.ndarray,
) -> dict[str, Any]:
    """Compute per-circuit MAE, RMSE, SAE, ON/OFF F1 and aggregate residual/conservation checks."""
    yt = y_true[valid_mask]
    yp = y_pred[valid_mask]
    agg = aggregate_w[valid_mask]

    per_circuit: dict[str, Any] = {}
    f1_scores: list[float] = []
    maes: list[float] = []

    for i, circuit in enumerate(TARGET_CIRCUITS):
        t = yt[:, i]
        p = yp[:, i]
        thresh = ON_THRESHOLDS_W[circuit]
        mae = float(np.mean(np.abs(p - t)))
        rmse = float(np.sqrt(np.mean((p - t) ** 2)))
        sum_t = float(np.sum(t))
        sum_p = float(np.sum(p))
        sae = float(abs(sum_p - sum_t) / max(sum_t, 1.0))

        t_on = t >= thresh
        p_on = p >= thresh
        tp = int(np.sum(t_on & p_on))
        fp = int(np.sum((~t_on) & p_on))
        fn = int(np.sum(t_on & (~p_on)))
        prec = float(tp / max(tp + fp, 1))
        rec = float(tp / max(tp + fn, 1))
        f1 = float(2.0 * prec * rec / max(prec + rec, 1e-12)) if (tp > 0) else 0.0

        per_circuit[circuit] = {
            "mae_w": round(mae, 4),
            "rmse_w": round(rmse, 4),
            "sae": round(sae, 6),
            "on_threshold_w": thresh,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "actual_mean_w": round(float(np.mean(t)), 4),
            "predicted_mean_w": round(float(np.mean(p)), 4),
        }
        f1_scores.append(f1)
        maes.append(mae)

    pred_sum = yp.sum(axis=1)
    conservation_violations = int(np.sum(pred_sum > (agg + 1e-4)))
    mean_agg = float(np.mean(agg))
    mean_res_pred = float(np.mean(np.maximum(0.0, agg - pred_sum)))

    return {
        "evaluated_points": int(len(yt)),
        "macro_mae_w": round(float(np.mean(maes)), 4),
        "macro_f1": round(float(np.mean(f1_scores)), 4),
        "conservation_violations": conservation_violations,
        "mean_aggregate_w": round(mean_agg, 4),
        "mean_unallocated_residual_w": round(mean_res_pred, 4),
        "unallocated_residual_share": round(mean_res_pred / max(mean_agg, 1.0), 4),
        "per_circuit": per_circuit,
    }


def train_and_evaluate_nilm(
    max_train_samples: int = 80_000,
    max_val_samples: int = 24_000,
    epochs: int = 8,
    seed: int = 42,
) -> dict[str, Any]:
    """Train baseline + PyTorch CausalSeq2PointCNN strictly on training split and evaluate on untouched test split."""
    torch.set_num_threads(4)
    torch.manual_seed(seed)
    np.random.seed(seed)

    df = load_uci_nilm_frame()
    split = chronological_nilm_split(df, window_size=WINDOW_SIZE)

    baseline = StratifiedEmpiricalBaseline.fit(split.train_df)

    train_idx = _sample_balanced_indices(split.train_df, max_samples=max_train_samples, seed=seed)
    val_idx = _sample_balanced_indices(split.val_df, max_samples=max_val_samples, seed=seed + 1)

    x_train, y_train = build_causal_sequence_windows(
        split.train_df, train_idx, WINDOW_SIZE, split.scaler_mean, split.scaler_std
    )
    x_val, y_val = build_causal_sequence_windows(
        split.val_df, val_idx, WINDOW_SIZE, split.scaler_mean, split.scaler_std
    )

    assert y_train is not None and y_val is not None
    # Normalize target Watts by 1000 so gradient magnitudes stay numerically well-scaled.
    target_scale = 1000.0
    train_loader = DataLoader(
        TensorDataset(torch.from_numpy(x_train), torch.from_numpy(y_train / target_scale)),
        batch_size=512,
        shuffle=True,
    )

    model = CausalSeq2PointCNN(in_channels=3, window_size=WINDOW_SIZE, num_targets=3)
    optimizer = torch.optim.Adam(model.parameters(), lr=1.5e-3, weight_decay=1e-5)
    loss_fn = nn.SmoothL1Loss(beta=0.25)

    best_val_loss = float("inf")
    best_state: dict[str, Any] = {}
    t_train_start = time.perf_counter()

    x_val_t = torch.from_numpy(x_val)
    y_val_t = torch.from_numpy(y_val / target_scale)

    for _epoch in range(epochs):
        model.train()
        for xb, yb in train_loader:
            optimizer.zero_grad()
            pred = model(xb)
            loss = loss_fn(pred * (1.0 / target_scale) if False else pred, yb)
            loss.backward()
            optimizer.step()

        model.eval()
        with torch.no_grad():
            val_pred = model(x_val_t)
            val_loss = float(loss_fn(val_pred, y_val_t).item())
        if val_loss < best_val_loss:
            best_val_loss = val_loss
            best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}

    train_seconds = round(time.perf_counter() - t_train_start, 3)
    model.load_state_dict(best_state)
    # Note: model outputs kW-scaled values; we bake scaling into checkpoint metadata.

    class _RescaledWrapper:
        def __init__(self, m: CausalSeq2PointCNN, s: float) -> None:
            self.m = m
            self.s = s

        def eval(self) -> None:
            self.m.eval()

        def __call__(self, xb: torch.Tensor) -> torch.Tensor:
            return self.m(xb) * self.s

    rescaled = _RescaledWrapper(model, target_scale)

    # Full untouched chronological test evaluation
    t_cnn_start = time.perf_counter()
    cnn_test_pred, test_indices = predict_frame_with_cnn(
        rescaled,  # type: ignore[arg-type]
        split.test_df,
        split.scaler_mean,
        split.scaler_std,
    )
    cnn_elapsed_ms = (time.perf_counter() - t_cnn_start) * 1000.0

    test_eval_slice = split.test_df.iloc[test_indices]
    y_test_true = test_eval_slice[SUBMETER_COLS].to_numpy(dtype=np.float64)
    test_agg = test_eval_slice["aggregate_w"].to_numpy(dtype=np.float64)
    test_valid = test_eval_slice["is_valid"].to_numpy(dtype=bool)

    t_base_start = time.perf_counter()
    base_test_pred = baseline.predict(test_eval_slice)
    base_elapsed_ms = (time.perf_counter() - t_base_start) * 1000.0

    cnn_metrics = compute_nilm_metrics(y_test_true, cnn_test_pred, test_agg, test_valid)
    base_metrics = compute_nilm_metrics(y_test_true, base_test_pred, test_agg, test_valid)

    # Validation split metrics for promotion gate audit
    cnn_val_pred, val_indices = predict_frame_with_cnn(
        rescaled,  # type: ignore[arg-type]
        split.val_df,
        split.scaler_mean,
        split.scaler_std,
    )
    val_eval_slice = split.val_df.iloc[val_indices]
    cnn_val_metrics = compute_nilm_metrics(
        val_eval_slice[SUBMETER_COLS].to_numpy(dtype=np.float64),
        cnn_val_pred,
        val_eval_slice["aggregate_w"].to_numpy(dtype=np.float64),
        val_eval_slice["is_valid"].to_numpy(dtype=bool),
    )
    base_val_metrics = compute_nilm_metrics(
        val_eval_slice[SUBMETER_COLS].to_numpy(dtype=np.float64),
        baseline.predict(val_eval_slice),
        val_eval_slice["aggregate_w"].to_numpy(dtype=np.float64),
        val_eval_slice["is_valid"].to_numpy(dtype=bool),
    )

    NILM_ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    torch.save(
        {
            "architecture": "CausalSeq2PointCNN",
            "version": "1.0.0",
            "window_size": WINDOW_SIZE,
            "target_circuits": list(TARGET_CIRCUITS),
            "target_scale": target_scale,
            "scaler_mean": split.scaler_mean,
            "scaler_std": split.scaler_std,
            "state_dict": best_state,
        },
        CNN_WEIGHTS_PATH,
    )
    BASELINE_ARTIFACT_PATH.write_text(json.dumps(baseline.to_dict(), indent=2), encoding="utf-8")

    selected_model = (
        "nilm_seq2point_cnn_v1"
        if cnn_val_metrics["macro_mae_w"] < base_val_metrics["macro_mae_w"]
        else "nilm_baseline_v1"
    )
    report: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_id": "uci_household_power_nilm",
        "sampling_interval_seconds": 60,
        "window_size_minutes": WINDOW_SIZE,
        "causal_lookahead_minutes": 0,
        "training_seconds": train_seconds,
        "selected_model_name": selected_model,
        "split_summary": split.quality_summary,
        "validation_metrics": {
            "seq2point_cnn": cnn_val_metrics,
            "empirical_baseline": base_val_metrics,
        },
        "test_metrics": {
            "seq2point_cnn": cnn_metrics,
            "empirical_baseline": base_metrics,
        },
        "inference_latency_ms_per_1k_points": {
            "seq2point_cnn": round(cnn_elapsed_ms / max(len(test_eval_slice) / 1000.0, 1e-6), 4),
            "empirical_baseline": round(base_elapsed_ms / max(len(test_eval_slice) / 1000.0, 1e-6), 4),
        },
        "known_limitations": [
            "Trained and evaluated chronologically on 1 residential household (UCI ID 235); cross-house generalization is unverified because UK-DALE and REDD were inaccessible.",
            "Targets are physical circuit submeters (kitchen, laundry/fridge, water heater/HVAC) plus unallocated residual rather than single plug sensors.",
        ],
    }
    EVAL_REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    cnn_sha = hashlib.sha256(CNN_WEIGHTS_PATH.read_bytes()).hexdigest()
    base_sha = hashlib.sha256(BASELINE_ARTIFACT_PATH.read_bytes()).hexdigest()
    manifest = {
        "active_model": selected_model,
        "artifact_path": str(CNN_WEIGHTS_PATH.relative_to(PROJECT_ROOT)).replace("\\", "/"),
        "artifact_sha256": cnn_sha,
        "baseline_path": str(BASELINE_ARTIFACT_PATH.relative_to(PROJECT_ROOT)).replace("\\", "/"),
        "baseline_sha256": base_sha,
        "supported_domains": ["residential"],
        "max_sampling_interval_seconds": 60,
        "target_circuits": list(TARGET_CIRCUITS),
        "on_thresholds_w": ON_THRESHOLDS_W,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return report


def _resolve_model_name(arch: str, version: str | None = None) -> str:
    if arch == "CausalSeq2PointCNNLSTM" or str(version or "").startswith("2."):
        return "nilm_cnn_lstm_multitask_v2"
    return "nilm_seq2point_cnn_v1"


_CNN_CACHE_LOCK = threading.Lock()
_CNN_CACHE: dict[tuple[str, int], tuple[Any, dict[str, Any]]] = {}


def load_deployed_cnn() -> tuple[Any, dict[str, Any]]:
    """Load saved CPU-compatible NILM weights (CausalSeq2PointCNNLSTM or CausalSeq2PointCNN) and metadata."""
    weights_path = Path(CNN_WEIGHTS_PATH)
    mtime_ns = weights_path.stat().st_mtime_ns
    cache_key = (str(weights_path), mtime_ns)
    with _CNN_CACHE_LOCK:
        cached = _CNN_CACHE.get(cache_key)
        if cached is not None:
            return cached

    checkpoint = torch.load(weights_path, map_location=torch.device("cpu"), weights_only=True)
    arch = str(checkpoint.get("architecture", "CausalSeq2PointCNN"))
    win_size = int(checkpoint["window_size"])
    in_ch = int(checkpoint.get("in_channels", 8 if arch == "CausalSeq2PointCNNLSTM" else 3))
    model_name = _resolve_model_name(arch, str(checkpoint.get("version", "")))
    checkpoint["model_name"] = model_name

    if arch == "CausalSeq2PointCNNLSTM":
        model: nn.Module = CausalSeq2PointCNNLSTM(in_channels=in_ch, window_size=win_size, num_targets=3)
    else:
        model = CausalSeq2PointCNN(in_channels=in_ch, window_size=win_size, num_targets=3)
    model.load_state_dict(checkpoint["state_dict"])
    model.eval()
    target_scale = float(checkpoint["target_scale"])

    class _ScaledInferenceModel:
        def __init__(self, net: nn.Module, scale: float, channels: int, w_size: int, m_name: str) -> None:
            self.net = net
            self.scale = scale
            self.in_channels = channels
            self.window_size = w_size
            self.model_name = m_name

        def eval(self) -> None:
            self.net.eval()

        def __call__(self, x: torch.Tensor) -> torch.Tensor:
            return self.net(x) * self.scale

    loaded = (_ScaledInferenceModel(model, target_scale, in_ch, win_size, model_name), checkpoint)
    with _CNN_CACHE_LOCK:
        _CNN_CACHE.clear()
        _CNN_CACHE[cache_key] = loaded
    return loaded


if __name__ == "__main__":
    rep = train_and_evaluate_nilm()
    cnn_t = rep["test_metrics"]["seq2point_cnn"]
    base_t = rep["test_metrics"]["empirical_baseline"]
    print(
        f"NILM Selected: {rep['selected_model_name']} | Train time: {rep['training_seconds']}s | "
        f"Test points: {cnn_t['evaluated_points']}"
    )
    print(
        f"CNN Test  -> Macro MAE={cnn_t['macro_mae_w']}W | Macro F1={cnn_t['macro_f1']} | "
        f"Violations={cnn_t['conservation_violations']} | Residual Share={cnn_t['unallocated_residual_share']}"
    )
    print(
        f"Base Test -> Macro MAE={base_t['macro_mae_w']}W | Macro F1={base_t['macro_f1']}"
    )
