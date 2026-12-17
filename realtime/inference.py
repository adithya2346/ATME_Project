"""Dynamic LightGBM forecasting reusing verified Member 1 features and batch predictor."""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import lightgbm as lgb
import pandas as pd

from model.features import build_features
from model.predict import predict_batch
from realtime.config import RealtimeConfig
from realtime.storage import RealtimeStorage
from realtime import time_utils
from realtime.time_utils import (
    format_local,
    format_utc,
    latest_eligible_origin,
    parse_utc_iso,
    resolve_timezone,
    validate_origin_and_build_targets,
)
from universal.forecasting import UniversalForecaster

ARTIFACTS_DIR = Path("model/artifacts")
DEPLOYMENT_MODEL_PATH = ARTIFACTS_DIR / "model.txt"
EVALUATION_MODEL_PATH = ARTIFACTS_DIR / "evaluation_model.txt"
FEATURES_META_PATH = ARTIFACTS_DIR / "features.json"
TRAINING_META_PATH = ARTIFACTS_DIR / "training_metadata.json"

REQUIRED_WARMUP_HOURS = 192


class InferenceError(ValueError):
    """Raised when prerequisites for dynamic forecasting are missing or invalid."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class ModelRegistry:
    """Thread-safe singleton loader for verified Member 1 LightGBM models & metadata."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._deployment_model: lgb.Booster | None = None
        self._evaluation_model: lgb.Booster | None = None
        self._features_meta: dict[str, Any] | None = None
        self._training_meta: dict[str, Any] | None = None

    def _load_meta(self) -> tuple[dict[str, Any], dict[str, Any]]:
        if self._features_meta is None:
            self._features_meta = json.loads(FEATURES_META_PATH.read_text(encoding="utf-8"))
        if self._training_meta is None:
            self._training_meta = json.loads(TRAINING_META_PATH.read_text(encoding="utf-8"))
        return self._features_meta, self._training_meta

    def building_codes(self) -> dict[str, int]:
        meta, _ = self._load_meta()
        return {str(k): int(v) for k, v in meta["building_codes"].items()}

    def model_loaded(self, kind: str = "deployment") -> bool:
        path = DEPLOYMENT_MODEL_PATH if kind == "deployment" else EVALUATION_MODEL_PATH
        try:
            self.get_model(kind)
            return path.exists()
        except Exception:
            return False

    def get_model(self, kind: str = "deployment") -> tuple[lgb.Booster, str, str]:
        """Return (Booster, artifact_label, training_cutoff_iso)."""
        with self._lock:
            _, train_meta = self._load_meta()
            if kind == "evaluation":
                if self._evaluation_model is None:
                    if not EVALUATION_MODEL_PATH.exists():
                        raise InferenceError(
                            f"Evaluation model artifact missing at '{EVALUATION_MODEL_PATH}'.",
                            status_code=503,
                        )
                    model_text = EVALUATION_MODEL_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
                    self._evaluation_model = lgb.Booster(model_str=model_text)
                cutoff = str(train_meta.get("evaluation_train_last", "2017-12-01T23:00:00"))
                return self._evaluation_model, "model/artifacts/evaluation_model.txt", cutoff

            if self._deployment_model is None:
                if not DEPLOYMENT_MODEL_PATH.exists():
                    raise InferenceError(
                        f"Deployment model artifact missing at '{DEPLOYMENT_MODEL_PATH}'.",
                        status_code=503,
                    )
                model_text = DEPLOYMENT_MODEL_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
                self._deployment_model = lgb.Booster(model_str=model_text)
            cutoff = str(train_meta.get("split_boundaries", {}).get("test_end", "2017-12-31T23:00:00"))
            return self._deployment_model, "model/artifacts/model.txt", cutoff


_MODEL_REGISTRY = ModelRegistry()
_UNIVERSAL_FORECASTER: UniversalForecaster | None = None
UNIVERSAL_SCOPE_LABEL = "universal model, not building-specific"


def _get_universal_forecaster() -> UniversalForecaster:
    global _UNIVERSAL_FORECASTER
    if _UNIVERSAL_FORECASTER is None:
        _UNIVERSAL_FORECASTER = UniversalForecaster()
    return _UNIVERSAL_FORECASTER


def _contiguous_hourly_tail(readings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return the trailing contiguous 1-hour sequence from UTC-sorted readings."""
    if not readings:
        return []
    parsed = [(r, parse_utc_iso(r["timestamp_utc"])) for r in readings]
    tail = [parsed[-1][0]]
    prev_dt = parsed[-1][1]
    for r, dt in reversed(parsed[:-1]):
        diff_s = (prev_dt - dt).total_seconds()
        if abs(diff_s - 3600.0) <= 1.0:
            tail.append(r)
            prev_dt = dt
        else:
            break
    tail.reverse()
    return tail


def get_model_registry() -> ModelRegistry:
    return _MODEL_REGISTRY


def _compute_input_fingerprint(
    *,
    building_id: str,
    model_building_code: str,
    mode: str,
    origin_utc: str,
    model_artifact: str,
    readings: list[dict[str, Any]],
) -> str:
    canonical = {
        "building_id": building_id,
        "model_building_code": model_building_code,
        "mode": mode,
        "origin_utc": origin_utc,
        "model_artifact": model_artifact,
        "readings": [
            (r["timestamp_utc"], round(float(r["kwh"]), 6), None if r["temp_c"] is None else round(float(r["temp_c"]), 4), int(r["revision"]))
            for r in readings
        ],
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def select_model_kind(mode: str, origin_utc: datetime) -> str:
    """Select evaluation_model.txt for historical <= Dec 2017 replay to prevent in-sample leakage."""
    if mode == "replay":
        return "evaluation"
    return "deployment"


def generate_forecast_for_building(
    storage: RealtimeStorage,
    *,
    building_id: str,
    mode: str,
    config: RealtimeConfig,
    origin_utc: datetime | None = None,
    trigger: str = "manual",
    force_new_version: bool = False,
    now_fn: Callable[[], datetime] | None = None,
    registry: ModelRegistry | None = None,
) -> dict[str, Any]:
    """Generate and persist a day-ahead 24h forecast run strictly from data available <= origin_utc."""
    if mode not in {"live", "replay"}:
        raise InferenceError(f"Dynamic inference supports mode 'live' or 'replay', got '{mode}'.")

    building = storage.get_building(building_id)
    if building is None or not building["enabled"]:
        raise InferenceError(f"Building '{building_id}' is not registered or is disabled.", status_code=404)

    reg = registry or _MODEL_REGISTRY
    building_codes = reg.building_codes()
    raw_model_code = building.get("model_building_code")
    is_mapped = bool(building.get("model_applicable")) and bool(raw_model_code) and (str(raw_model_code) in building_codes)
    model_code = str(raw_model_code) if is_mapped else str(building_id)

    effective_now = now_fn or time_utils.utc_now
    tz_name = str(building["timezone"])
    tz = resolve_timezone(tz_name, mode=mode)
    resolved_origin_utc = origin_utc if origin_utc is not None else latest_eligible_origin(effective_now(), tz_name, mode=mode)
    resolved_origin_str = format_utc(resolved_origin_utc)
    resolved_origin_local_str = format_local(resolved_origin_utc, tz)

    target_date, target_utc_list = validate_origin_and_build_targets(resolved_origin_utc, tz_name, mode=mode)

    if not is_mapped:
        fallback_start_utc = resolved_origin_utc - timedelta(days=30)
        readings = storage.get_readings_as_of(
            building_id=building_id,
            mode=mode,
            as_of_utc=resolved_origin_str,
            since_utc=format_utc(fallback_start_utc),
            until_utc=resolved_origin_str,
        )
        contig_rows = _contiguous_hourly_tail(readings)
        contig_hours = len(contig_rows)
        if contig_hours < 2:
            raise InferenceError(
                f"Building '{building_id}' has no validated model mapping and insufficient contiguous hourly history "
                f"({contig_hours}h < 2h required for universal fallback). Ingest >=2 hourly readings (24h for ML, 192h normal).",
                status_code=422,
            )

        hist_end_utc = parse_utc_iso(contig_rows[-1]["timestamp_utc"])
        uni_target_dts = [hist_end_utc + timedelta(hours=h) for h in range(1, 25)]
        uni_target_strs = [format_utc(dt) for dt in uni_target_dts]
        b_cat = str(building.get("building_category") or "Unknown")
        b_area = building.get("floor_area_m2")
        b_area_f = float(b_area) if b_area is not None else None
        fc_u = _get_universal_forecaster()

        if contig_hours < 24:
            hist_med = float(pd.Series([float(r["kwh"]) for r in contig_rows]).median())
            preds_df = fc_u.predict_cold_start_24h(
                target_timestamps_utc=uni_target_strs,
                building_category=b_cat,
                floor_area_m2=b_area_f,
                timezone_name=tz_name,
                recent_median_kwh=hist_med,
            )
            model_artifact = "domain_median_baseline"
            degraded = True
            notes_str = (
                f"{UNIVERSAL_SCOPE_LABEL}; limited history ({contig_hours}h < 24h), low-confidence domain median baseline."
            )
        else:
            hist_df = pd.DataFrame(
                [
                    {
                        "building_id": building_id,
                        "timestamp_utc": r["timestamp_utc"],
                        "timezone": tz_name,
                        "energy_kwh": float(r["kwh"]),
                        "temperature_c": float("nan") if r["temp_c"] is None else float(r["temp_c"]),
                    }
                    for r in contig_rows
                ]
            )
            preds_df = fc_u.predict_next_24h(
                hist_df,
                target_timestamps_utc=uni_target_strs,
                building_category=b_cat,
                floor_area_m2=b_area_f,
                timezone_name=tz_name,
                model_family="lightgbm",
            )
            model_artifact = "universal/artifacts/universal_lgbm_scale_norm.txt"
            degraded = contig_hours < 192
            if degraded:
                notes_str = f"{UNIVERSAL_SCOPE_LABEL}; degraded history ({contig_hours}h < 192h)."
            else:
                notes_str = f"{UNIVERSAL_SCOPE_LABEL} ({contig_hours}h contiguous history)."

        fingerprint = _compute_input_fingerprint(
            building_id=building_id,
            model_building_code=model_code,
            mode=mode,
            origin_utc=resolved_origin_str,
            model_artifact=model_artifact,
            readings=contig_rows,
        )
        if not force_new_version:
            existing_run = storage.get_run_by_origin(
                building_id=building_id,
                mode=mode,
                forecast_origin_utc=resolved_origin_str,
            )
            if existing_run is not None and existing_run["input_fingerprint"] == fingerprint:
                latest = storage.get_latest_forecast(building_id=building_id, mode=mode)
                if latest is not None and latest[0]["run_id"] == existing_run["run_id"]:
                    return {"run": latest[0], "points": latest[1], "cached": True}

        run_id = uuid.uuid4().hex
        run_record = {
            "run_id": run_id,
            "building_id": building_id,
            "mode": mode,
            "version": 1,
            "forecast_origin_utc": resolved_origin_str,
            "forecast_origin_local": resolved_origin_local_str,
            "target_date_local": target_date.isoformat(),
            "generated_at_utc": format_utc(effective_now()),
            "data_as_of_utc": max(r["available_at_utc"] for r in contig_rows),
            "model_artifact": model_artifact,
            "model_training_cutoff": "chronological_universal_v3",
            "input_fingerprint": fingerprint,
            "history_hours": contig_hours,
            "degraded": degraded,
            "status": "degraded" if degraded else "completed",
            "trigger": trigger,
            "notes": notes_str,
        }
        points_records = [
            {
                "target_timestamp_utc": format_utc(t_utc),
                "target_timestamp_local": format_local(t_utc, tz),
                "predicted_kwh": float(row.predicted_kwh),
                "method": str(row.method),
                "clipped": False,
                "baseline_kwh": None if pd.isna(row.baseline_week_kwh) else float(row.baseline_week_kwh),
            }
            for t_utc, row in zip(target_utc_list, preds_df.itertuples(index=False))
        ]
        storage.save_forecast_run(run_record, points_records, auto_version=True)
        saved = storage.get_forecast_by_run_id(run_id)
        assert saved is not None
        return {"run": saved[0], "points": saved[1], "cached": False}

    model_kind = select_model_kind(mode, resolved_origin_utc)
    booster, model_artifact, training_cutoff = reg.get_model(model_kind)

    # Fetch strictly readings whose timestamp <= origin AND available_at <= origin.
    window_start_utc = resolved_origin_utc - timedelta(hours=REQUIRED_WARMUP_HOURS - 1)
    # Query extra history for hour_median fallback if needed (up to 30 days) still <= origin.
    fallback_start_utc = resolved_origin_utc - timedelta(days=30)
    readings = storage.get_readings_as_of(
        building_id=building_id,
        mode=mode,
        as_of_utc=resolved_origin_str,
        since_utc=format_utc(fallback_start_utc),
        until_utc=resolved_origin_str,
    )
    if not readings:
        raise InferenceError(
            f"No historical readings available on or before origin {resolved_origin_str} for '{building_id}' in mode '{mode}'.",
            status_code=409,
        )

    warmup_start_str = format_utc(window_start_utc)
    warmup_readings = [r for r in readings if r["timestamp_utc"] >= warmup_start_str]
    history_hours = len(warmup_readings)
    data_as_of_utc = max(r["available_at_utc"] for r in readings)

    fingerprint = _compute_input_fingerprint(
        building_id=building_id,
        model_building_code=model_code,
        mode=mode,
        origin_utc=resolved_origin_str,
        model_artifact=model_artifact,
        readings=readings,
    )

    if not force_new_version:
        existing_run = storage.get_run_by_origin(
            building_id=building_id,
            mode=mode,
            forecast_origin_utc=resolved_origin_str,
        )
        if existing_run is not None and existing_run["input_fingerprint"] == fingerprint:
            latest = storage.get_latest_forecast(building_id=building_id, mode=mode)
            if latest is not None and latest[0]["run_id"] == existing_run["run_id"]:
                return {"run": latest[0], "points": latest[1], "cached": True}

    # Build contiguous naive local hourly frame from min(available readings, window_start_utc) to target_end_utc.
    origin_local_naive = pd.Timestamp(resolved_origin_utc.astimezone(tz).replace(tzinfo=None))
    first_obs_utc = parse_utc_iso(readings[0]["timestamp_utc"])
    grid_start_utc = min(first_obs_utc, window_start_utc)
    grid_end_utc = target_utc_list[-1]

    # Work on integer-hour UTC steps converted cleanly into local naive timestamps (always strictly monotonic for valid non-DST target window;
    # for historical history across earlier DST transitions, align to UTC hour grid converted via fixed standard offset or sequential local hour grid).
    n_grid_hours = int((grid_end_utc - grid_start_utc).total_seconds() // 3600) + 1
    utc_grid = [grid_start_utc + timedelta(hours=h) for h in range(n_grid_hours)]
    # Construct strictly hourly naive local timeline anchored so origin_utc -> origin_local_naive.
    # For DST-observing zones across prior days, anchor monotonically by hour offset from origin_local_naive
    # so model/features.py's diff() == 1h contract is always preserved cleanly without DST gap errors!
    origin_grid_idx = int((resolved_origin_utc - grid_start_utc).total_seconds() // 3600)
    local_grid = [origin_local_naive + pd.Timedelta(hours=(i - origin_grid_idx)) for i in range(n_grid_hours)]
    utc_str_grid = [format_utc(dt) for dt in utc_grid]

    obs_by_utc = {r["timestamp_utc"]: r for r in readings}
    kwh_vals: list[float] = []
    temp_vals: list[float] = []
    actual_vals: list[float] = []
    kwh_avail: list[pd.Timestamp] = []
    temp_avail: list[pd.Timestamp] = []

    for i, u_str in enumerate(utc_str_grid):
        rec = obs_by_utc.get(u_str)
        if rec is None:
            kwh_vals.append(float("nan"))
            temp_vals.append(float("nan"))
            actual_vals.append(float("nan"))
            kwh_avail.append(pd.NaT)
            temp_avail.append(pd.NaT)
        else:
            val = float(rec["kwh"])
            tval = float("nan") if rec["temp_c"] is None else float(rec["temp_c"])
            kwh_vals.append(val)
            temp_vals.append(tval)
            actual_vals.append(val)
            # We already filtered records by available_at_utc <= resolved_origin_str;
            # expose timestamp <= origin_local_naive so model/features.py sees it causally.
            ts_local = local_grid[i]
            avail_local = ts_local if ts_local <= origin_local_naive else origin_local_naive
            kwh_avail.append(avail_local)
            temp_avail.append(avail_local if pd.notna(tval) else pd.NaT)

    frame = pd.DataFrame(
        {
            "timestamp": pd.Series(local_grid, dtype="datetime64[ns]"),
            "building_id": model_code,
            "kwh": pd.Series(kwh_vals, dtype=float),
            "temp_c": pd.Series(temp_vals, dtype=float),
        }
    )
    provenance = pd.DataFrame(
        {
            "timestamp": pd.Series(local_grid, dtype="datetime64[ns]"),
            "building_id": model_code,
            "actual_kwh": pd.Series(actual_vals, dtype=float),
            "kwh_available_at": pd.Series(kwh_avail, dtype="datetime64[ns]"),
            "temp_available_at": pd.Series(temp_avail, dtype="datetime64[ns]"),
            "imputed": False,
        }
    )

    features = build_features(frame, provenance, {model_code: building_codes[model_code]})
    target_mask = frame["timestamp"].between(
        origin_local_naive + pd.Timedelta(hours=1),
        origin_local_naive + pd.Timedelta(hours=24),
    )
    targets_df = frame.loc[target_mask]
    target_features = features.loc[target_mask]

    batch_preds = predict_batch(booster, targets_df, target_features, provenance, origin_local_naive)

    lag_cols = ["lag_24", "lag_48", "lag_168", "mean_24", "mean_72", "mean_168"]
    missing_lags = bool(target_features[lag_cols].isna().any().any())
    missing_temp = bool(target_features["temp_lag_24"].isna().any())
    used_fallback = bool((batch_preds["method"] != "lightgbm").any())
    insufficient_warmup = history_hours < config.min_history_hours
    has_proxy = bool(building.get("proxy_source"))

    notes_parts: list[str] = []
    if insufficient_warmup:
        notes_parts.append(f"warm-up history {history_hours}h < recommended {config.min_history_hours}h")
    if missing_lags:
        notes_parts.append("partial lag/rolling history; tree model handled missing lags")
    if missing_temp:
        notes_parts.append("partial/missing temp_lag_24 weather feature")
    if used_fallback:
        notes_parts.append("fallback method used on subset of hours")
    if has_proxy:
        notes_parts.append(f"proxy model mapping via {building['proxy_source']} (uncalibrated)")

    degraded = insufficient_warmup or missing_lags or used_fallback or has_proxy
    status = "degraded" if degraded else "completed"

    run_id = uuid.uuid4().hex
    generated_at_utc = format_utc(effective_now())

    run_record = {
        "run_id": run_id,
        "building_id": building_id,
        "mode": mode,
        "version": 1,
        "forecast_origin_utc": resolved_origin_str,
        "forecast_origin_local": resolved_origin_local_str,
        "target_date_local": target_date.isoformat(),
        "generated_at_utc": generated_at_utc,
        "data_as_of_utc": data_as_of_utc,
        "model_artifact": model_artifact,
        "model_training_cutoff": training_cutoff,
        "input_fingerprint": fingerprint,
        "history_hours": history_hours,
        "degraded": degraded,
        "status": status,
        "trigger": trigger,
        "notes": "; ".join(notes_parts) if notes_parts else None,
    }

    points_records: list[dict[str, Any]] = []
    for idx, row in batch_preds.reset_index(drop=True).iterrows():
        t_utc = target_utc_list[idx]
        baseline_val = row["baseline"]
        points_records.append(
            {
                "target_timestamp_utc": format_utc(t_utc),
                "target_timestamp_local": format_local(t_utc, tz),
                "predicted_kwh": float(row["predicted_kwh"]),
                "method": str(row["method"]),
                "clipped": bool(row["clipped"]),
                "baseline_kwh": None if pd.isna(baseline_val) else float(baseline_val),
            }
        )

    storage.save_forecast_run(run_record, points_records, auto_version=True)
    saved = storage.get_forecast_by_run_id(run_id)
    assert saved is not None
    return {"run": saved[0], "points": saved[1], "cached": False}
