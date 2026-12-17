"""Phase 4: NILM Model Optimization — Comparing Causal CNN-v2, LSTM, and CNN-LSTM."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset

from nilm.models import (
    CNN_WEIGHTS_PATH,
    EVAL_REPORT_PATH,
    MANIFEST_PATH,
    SUBMETER_COLS,
    CausalSeq2PointCNN,
    compute_nilm_metrics,
    conserve_energy_predictions,
    load_deployed_cnn,
    predict_frame_with_cnn,
)
from nilm.preprocessing import (
    ON_THRESHOLDS_W,
    TARGET_CIRCUITS,
    chronological_nilm_split,
    load_uci_nilm_frame,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
NILM_OPT_REPORT_PATH = PROJECT_ROOT / "nilm" / "artifacts" / "nilm_optimization_report.json"
OPT_WINDOW_SIZE = 90


def compute_enhanced_nilm_channels(
    frame: pd.DataFrame, scaler_mean: float, scaler_std: float
) -> np.ndarray:
    """Build 8 strictly causal 1-minute signal channels: [norm_agg, diff1, roll_std10, roll_min30, hod_sin, hod_cos, dow_sin, dow_cos]."""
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


def build_enhanced_windows(
    frame: pd.DataFrame,
    indices: np.ndarray,
    window_size: int,
    scaler_mean: float,
    scaler_std: float,
) -> tuple[np.ndarray, np.ndarray]:
    channels = compute_enhanced_nilm_channels(frame, scaler_mean, scaler_std)
    valid_idx = indices[indices >= (window_size - 1)]
    x = np.empty((len(valid_idx), channels.shape[0], window_size), dtype=np.float32)
    for row_i, t in enumerate(valid_idx):
        x[row_i] = channels[:, t - window_size + 1 : t + 1]
    y = frame.iloc[valid_idx][SUBMETER_COLS].to_numpy(dtype=np.float32)
    return x, y


def sample_balanced_indices(frame: pd.DataFrame, max_samples: int, window_size: int, seed: int = 42) -> np.ndarray:
    rng = np.random.default_rng(seed)
    valid_mask = frame["is_valid"].to_numpy()
    valid_pos = np.flatnonzero(valid_mask)
    valid_pos = valid_pos[valid_pos >= (window_size - 1)]
    if len(valid_pos) <= max_samples:
        return np.sort(valid_pos)

    sub_vals = frame.iloc[valid_pos][SUBMETER_COLS].to_numpy(dtype=np.float32)
    thresholds = np.array([ON_THRESHOLDS_W[c] for c in TARGET_CIRCUITS], dtype=np.float32)
    # Oversample laundry & kitchen events specifically so sparse circuits don't collapse
    laundry_on = sub_vals[:, 1] >= thresholds[1]
    kitchen_on = sub_vals[:, 0] >= thresholds[0]
    any_on = np.any(sub_vals >= thresholds[None, :], axis=1)

    sparse_idx = valid_pos[laundry_on | kitchen_on]
    other_on_idx = valid_pos[any_on & ~(laundry_on | kitchen_on)]
    off_idx = valid_pos[~any_on]

    n_sparse = min(len(sparse_idx), int(max_samples * 0.35))
    n_other = min(len(other_on_idx), int(max_samples * 0.35))
    n_off = min(len(off_idx), max_samples - n_sparse - n_other)
    chosen = np.concatenate([
        rng.choice(sparse_idx, size=n_sparse, replace=False) if n_sparse > 0 else np.empty(0, dtype=int),
        rng.choice(other_on_idx, size=n_other, replace=False) if n_other > 0 else np.empty(0, dtype=int),
        rng.choice(off_idx, size=n_off, replace=False) if n_off > 0 else np.empty(0, dtype=int),
    ])
    return np.sort(chosen)


class CausalSeq2PointCNNLSTM(nn.Module):
    """Enhanced causal 1D-CNN + LSTM with multi-task ON/OFF gate & power regression."""

    def __init__(self, in_channels: int = 8, window_size: int = OPT_WINDOW_SIZE, num_targets: int = 3) -> None:
        super().__init__()
        self.window_size = window_size
        self.in_channels = in_channels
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
        feat = self.conv(x)  # [B, 48, W]
        seq = feat.permute(0, 2, 1)  # [B, W, 48]
        lstm_out, _ = self.lstm(seq)  # [B, W, 64]
        pooled_mean = lstm_out.mean(dim=1)
        latest_step = lstm_out[:, -1, :]
        h = self.shared(torch.cat([pooled_mean, latest_step], dim=-1))
        power = self.softplus(self.power_head(h))
        gate_logits = self.gate_head(h)
        return power, gate_logits

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        power, gate_logits = self.forward_with_logits(x)
        return power * torch.sigmoid(gate_logits)


class CausalSeq2PointLSTM(nn.Module):
    """Pure LSTM baseline for comparison."""

    def __init__(self, in_channels: int = 8, window_size: int = OPT_WINDOW_SIZE, num_targets: int = 3) -> None:
        super().__init__()
        self.window_size = window_size
        self.lstm = nn.LSTM(input_size=in_channels, hidden_size=64, num_layers=2, batch_first=True, dropout=0.1)
        self.head = nn.Sequential(nn.Linear(64 * 2, 64), nn.GELU(), nn.Linear(64, num_targets), nn.Softplus(beta=3.0))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        seq = x.permute(0, 2, 1)
        out, _ = self.lstm(seq)
        return self.head(torch.cat([out.mean(dim=1), out[:, -1, :]], dim=-1))


class CausalSeq2PointCNNv2(nn.Module):
    """Enhanced 8-channel Conv1d with BatchNorm + GELU + Softplus."""

    def __init__(self, in_channels: int = 8, window_size: int = OPT_WINDOW_SIZE, num_targets: int = 3) -> None:
        super().__init__()
        self.window_size = window_size
        self.conv = nn.Sequential(
            nn.Conv1d(in_channels, 48, kernel_size=5, padding=2),
            nn.BatchNorm1d(48),
            nn.GELU(),
            nn.Conv1d(48, 64, kernel_size=5, padding=2),
            nn.BatchNorm1d(64),
            nn.GELU(),
            nn.Conv1d(64, 64, kernel_size=3, padding=1),
            nn.BatchNorm1d(64),
            nn.GELU(),
        )
        self.head = nn.Sequential(nn.Linear(64 * 2, 64), nn.GELU(), nn.Linear(64, num_targets), nn.Softplus(beta=3.0))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        feat = self.conv(x)
        return self.head(torch.cat([feat.mean(dim=-1), feat[:, :, -1]], dim=-1))


def predict_enhanced_frame(
    model: nn.Module,
    frame: pd.DataFrame,
    scaler_mean: float,
    scaler_std: float,
    window_size: int = OPT_WINDOW_SIZE,
    target_scale: float = 1000.0,
    batch_size: int = 2048,
) -> tuple[np.ndarray, np.ndarray]:
    model.eval()
    channels = compute_enhanced_nilm_channels(frame, scaler_mean, scaler_std)
    series = torch.from_numpy(channels)
    agg = pd.to_numeric(frame["aggregate_w"], errors="coerce").ffill().fillna(scaler_mean).to_numpy(dtype=np.float32)

    if series.shape[1] < window_size:
        pad = window_size - series.shape[1]
        series = torch.nn.functional.pad(series, (pad, 0), mode="replicate")
        start_idx = 0
    else:
        start_idx = window_size - 1

    windows = series.unfold(dimension=1, size=window_size, step=1).permute(1, 0, 2).contiguous()
    preds = []
    with torch.no_grad():
        for i in range(0, len(windows), batch_size):
            preds.append((model(windows[i : i + batch_size]) * target_scale).cpu().numpy())
    raw_pred = np.concatenate(preds, axis=0) if preds else np.zeros((0, 3), dtype=np.float32)

    if len(frame) < window_size:
        raw_pred = raw_pred[-len(frame) :]
        return conserve_energy_predictions(raw_pred, agg), np.arange(len(frame))

    valid_indices = np.arange(start_idx, len(frame))
    return conserve_energy_predictions(raw_pred, agg[valid_indices]), valid_indices


def train_candidate(
    name: str,
    model: nn.Module,
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_val: np.ndarray,
    y_val: np.ndarray,
    *,
    epochs: int = 8,
    batch_size: int = 256,
    lr: float = 1.2e-3,
    multitask: bool = False,
) -> tuple[nn.Module, float]:
    target_scale = 1000.0
    thresholds = torch.tensor([ON_THRESHOLDS_W[c] for c in TARGET_CIRCUITS], dtype=torch.float32)
    y_tr_kw = torch.from_numpy(y_train / target_scale)
    y_tr_on = (torch.from_numpy(y_train) >= thresholds[None, :]).float()
    y_va_kw = torch.from_numpy(y_val / target_scale)
    x_va_t = torch.from_numpy(x_val)

    # Positive class weights for sparse ON events (capped at 6.0)
    pos_rates = np.clip(y_tr_on.numpy().mean(axis=0), 0.02, 0.98)
    pos_weights = torch.tensor(np.clip((1.0 - pos_rates) / pos_rates, 1.0, 6.0), dtype=torch.float32)

    loader = DataLoader(
        TensorDataset(torch.from_numpy(x_train), y_tr_kw, y_tr_on),
        batch_size=batch_size,
        shuffle=True,
    )
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)
    reg_loss_fn = nn.SmoothL1Loss(beta=0.20)
    bce_loss_fn = nn.BCEWithLogitsLoss(pos_weight=pos_weights)

    best_val_loss = float("inf")
    best_state: dict[str, Any] = {}
    t0 = time.perf_counter()

    for _ in range(epochs):
        model.train()
        for xb, yb_kw, yb_on in loader:
            optimizer.zero_grad()
            if multitask and hasattr(model, "forward_with_logits"):
                pwr, logits = model.forward_with_logits(xb)
                pred = pwr * torch.sigmoid(logits)
                loss = reg_loss_fn(pred, yb_kw) + 0.12 * bce_loss_fn(logits, yb_on)
            else:
                pred = model(xb)
                loss = reg_loss_fn(pred, yb_kw)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            optimizer.step()
        scheduler.step()

        model.eval()
        with torch.no_grad():
            val_pred = model(x_va_t)
            val_loss = float(reg_loss_fn(val_pred, y_va_kw).item())
        if val_loss < best_val_loss:
            best_val_loss = val_loss
            best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}

    train_s = round(time.perf_counter() - t0, 2)
    model.load_state_dict(best_state)
    return model, train_s


def run_nilm_optimization() -> dict[str, Any]:
    torch.set_num_threads(4)
    torch.manual_seed(42)
    np.random.seed(42)

    df = load_uci_nilm_frame()
    split = chronological_nilm_split(df, window_size=OPT_WINDOW_SIZE)

    # 1. Evaluate existing deployed baseline on untouched test split
    base_model, _ = load_deployed_cnn()
    t_b0 = time.perf_counter()
    base_pred, base_idx = predict_frame_with_cnn(base_model, split.test_df, split.scaler_mean, split.scaler_std)
    base_inf_ms = (time.perf_counter() - t_b0) * 1000.0
    base_slice = split.test_df.iloc[base_idx]
    baseline_test = compute_nilm_metrics(
        base_slice[SUBMETER_COLS].to_numpy(np.float64),
        base_pred,
        base_slice["aggregate_w"].to_numpy(np.float64),
        base_slice["is_valid"].to_numpy(bool),
    )

    # 2. Build enhanced 8-channel causal windows (100k balanced train, 25k val)
    tr_idx = sample_balanced_indices(split.train_df, max_samples=100_000, window_size=OPT_WINDOW_SIZE, seed=42)
    va_idx = sample_balanced_indices(split.val_df, max_samples=25_000, window_size=OPT_WINDOW_SIZE, seed=43)
    x_tr, y_tr = build_enhanced_windows(split.train_df, tr_idx, OPT_WINDOW_SIZE, split.scaler_mean, split.scaler_std)
    x_va, y_va = build_enhanced_windows(split.val_df, va_idx, OPT_WINDOW_SIZE, split.scaler_mean, split.scaler_std)

    candidates = {
        "cnn_v2_8ch": (CausalSeq2PointCNNv2(), False),
        "lstm_8ch": (CausalSeq2PointLSTM(), False),
        "cnn_lstm_multitask_8ch": (CausalSeq2PointCNNLSTM(), True),
    }

    val_results: dict[str, Any] = {}
    trained_models: dict[str, tuple[nn.Module, float]] = {}

    for name, (net, is_mt) in candidates.items():
        fitted, tr_s = train_candidate(name, net, x_tr, y_tr, x_va, y_va, epochs=8, batch_size=256, multitask=is_mt)
        trained_models[name] = (fitted, tr_s)
        vp, vi = predict_enhanced_frame(fitted, split.val_df, split.scaler_mean, split.scaler_std)
        vs = split.val_df.iloc[vi]
        vm = compute_nilm_metrics(
            vs[SUBMETER_COLS].to_numpy(np.float64),
            vp,
            vs["aggregate_w"].to_numpy(np.float64),
            vs["is_valid"].to_numpy(bool),
        )
        val_results[name] = {**vm, "train_seconds": tr_s}
        print(f"[VAL] {name}: MacroMAE={vm['macro_mae_w']}W, MacroF1={vm['macro_f1']}, train={tr_s}s")

    # Select winner on validation: best balance of lower MAE and higher F1
    best_name = max(
        val_results.keys(),
        key=lambda k: (val_results[k]["macro_f1"] * 100.0) - val_results[k]["macro_mae_w"],
    )
    best_net, best_tr_s = trained_models[best_name]

    t_o0 = time.perf_counter()
    opt_pred, opt_idx = predict_enhanced_frame(best_net, split.test_df, split.scaler_mean, split.scaler_std)
    opt_inf_ms = (time.perf_counter() - t_o0) * 1000.0
    opt_slice = split.test_df.iloc[opt_idx]
    optimized_test = compute_nilm_metrics(
        opt_slice[SUBMETER_COLS].to_numpy(np.float64),
        opt_pred,
        opt_slice["aggregate_w"].to_numpy(np.float64),
        opt_slice["is_valid"].to_numpy(bool),
    )

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "window_size_minutes": OPT_WINDOW_SIZE,
        "selected_candidate": best_name,
        "validation_comparison": val_results,
        "baseline_test_metrics": baseline_test,
        "optimized_test_metrics": optimized_test,
        "inference_latency_ms_per_1k_points": {
            "baseline_seq2point_cnn": round(base_inf_ms / max(len(base_slice) / 1000.0, 1e-6), 4),
            "optimized_winner": round(opt_inf_ms / max(len(opt_slice) / 1000.0, 1e-6), 4),
        },
        "train_seconds": best_tr_s,
    }
    NILM_OPT_REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = run_nilm_optimization()
    print("Winner:", rep["selected_candidate"])
    print("Baseline Test :", rep["baseline_test_metrics"]["macro_mae_w"], "W | F1=", rep["baseline_test_metrics"]["macro_f1"])
    print("Optimized Test:", rep["optimized_test_metrics"]["macro_mae_w"], "W | F1=", rep["optimized_test_metrics"]["macro_f1"])
