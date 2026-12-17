"""Task 10 regression test: served UniversalForecaster disables universal_xgb_residual.json by default."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from universal.forecasting import (
    UNIVERSAL_FEATURE_COLUMNS,
    UNIVERSAL_XGB_RESIDUAL_PATH,
    UniversalForecaster,
    compute_universal_features_for_building,
)


def _sample_history(hours: int = 240) -> pd.DataFrame:
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return pd.DataFrame(
        {
            "building_id": ["TASK10_BLD"] * hours,
            "timestamp_utc": [(start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ") for i in range(hours)],
            "timezone": ["UTC"] * hours,
            "energy_kwh": [10.0 + 3.0 * np.sin(2 * np.pi * (i % 24) / 24.0) for i in range(hours)],
            "temperature_c": [np.nan] * hours,
        }
    )


def test_residual_booster_disabled_by_default_and_matches_base_xgboost() -> None:
    assert UNIVERSAL_XGB_RESIDUAL_PATH.exists(), "Expected residual artifact present in repo for regression check"

    fc = UniversalForecaster()
    assert fc.enable_xgb_residual is False
    assert fc._get_xgb_residual_model() is None

    hist = _sample_history(240)
    targets = [(datetime(2026, 1, 11, tzinfo=timezone.utc) + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in range(24)]
    preds = fc.predict_next_24h(hist, target_timestamps_utc=targets, building_category="Commercial", model_family="xgboost")

    # Verify served predictions match base UNIVERSAL_XGB_PATH without residual correction
    future = pd.DataFrame(
        {
            "building_id": "TASK10_BLD",
            "timestamp_utc": targets,
            "timezone": "UTC",
            "energy_kwh": np.nan,
            "temperature_c": np.nan,
        }
    )
    feats = compute_universal_features_for_building(pd.concat([hist, future], ignore_index=True), building_category="Commercial")
    tf = feats[feats["timestamp_utc"].isin(set(targets))].reset_index(drop=True)
    base_ratios = fc._get_xgb_model().predict(tf[list(UNIVERSAL_FEATURE_COLUMNS)].astype(float))
    expected_kwh = np.maximum(0.0, base_ratios * tf["scale_kwh"].to_numpy(dtype=float))
    assert np.allclose(preds["predicted_kwh"].to_numpy(dtype=float), expected_kwh, atol=1e-6)
