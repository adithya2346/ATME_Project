"""Task 11 regression tests: personalization must select on validation and touch test set once."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from universal.personalization import personalize_and_evaluate_building


def _make_series(hours: int = 1200) -> pd.DataFrame:
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = []
    for i in range(hours):
        h = i % 24
        base = 20.0 + 8.0 * np.sin(2 * np.pi * h / 24.0)
        rows.append(
            {
                "building_id": "TASK11_BLD",
                "timestamp_utc": (start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "timezone": "UTC",
                "energy_kwh": float(max(0.5, base)),
                "interval_duration_seconds": 3600,
                "temperature_c": np.nan,
            }
        )
    return pd.DataFrame(rows)


def test_personalization_selects_on_validation_and_evaluates_test_once(tmp_path: Path) -> None:
    df = _make_series(1200)
    res = personalize_and_evaluate_building(
        building_id="TASK11_BLD",
        history_df=df,
        building_category="Commercial",
        artifacts_dir=tmp_path,
    )
    assert res.get("selection_split") == "validation"
    assert res.get("evaluation_split") == "untouched_test"
    val_rows = int(res["validation_rows"])
    test_rows = int(res["holdout_rows"])
    assert val_rows >= 48
    assert test_rows >= 48
    # Candidate metrics must be computed strictly on validation rows, not test rows
    for cand_name, metrics in res["candidate_metrics"].items():
        assert int(metrics["rows"]) == val_rows, f"{cand_name} evaluated on {metrics['rows']} rows instead of validation_rows={val_rows}"
    # Untouched test metrics must match holdout_rows
    assert int(res["personalized_metrics"]["rows"]) == test_rows
    assert int(res["global_metrics"]["rows"]) == test_rows
