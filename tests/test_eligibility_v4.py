"""Isolated synthetic fixtures testing hourly model routing, not model accuracy."""
import numpy as np
import pandas as pd
import pytest

from universal.personalization import assess_building_eligibility


def history(n=240, freq="h"):
    return pd.DataFrame({"timestamp_utc": pd.date_range("2025-01-01", periods=n, freq=freq, tz="UTC"), "energy_kwh": np.ones(n)})


@pytest.mark.parametrize("n,level", [(0, 0), (191, 1), (192, 2), (719, 2), (720, 3)])
def test_hourly_thresholds(n, level):
    assert assess_building_eligibility("B", history(n)).level == level


def test_minute_rows_are_not_hours():
    result = assess_building_eligibility("B", history(720, "min"))
    assert not result.eligible_for_global
    assert result.level_name == "UNSUPPORTED_RESOLUTION"


@pytest.mark.parametrize("problem", ["duplicate", "gap", "infinite", "negative", "invalid_timestamp", "missing_column"])
def test_invalid_hourly_history_cannot_enable_models(problem):
    frame = history(720)
    if problem == "duplicate":
        frame = pd.concat([frame, frame.iloc[[-1]]], ignore_index=True)
    elif problem == "gap":
        frame = frame.drop(index=500)
    elif problem == "infinite":
        frame.loc[500, "energy_kwh"] = np.inf
    elif problem == "negative":
        frame.loc[500, "energy_kwh"] = -1
    elif problem == "invalid_timestamp":
        frame["timestamp_utc"] = frame.timestamp_utc.astype(str)
        frame.loc[500, "timestamp_utc"] = "invalid"
    else:
        frame = frame.drop(columns="energy_kwh")
    result = assess_building_eligibility("B", frame)
    assert not result.eligible_for_global
    assert not result.eligible_for_personalization
    assert result.level_name == "INSUFFICIENT_DATA_QUALITY"


def test_unsorted_hourly_data_remains_eligible():
    assert assess_building_eligibility("B", history().iloc[::-1]).eligible_for_global


@pytest.mark.parametrize("interval", [60, 900, 7200, float("nan")])
def test_explicit_interval_rejects_non_hourly_singleton(interval):
    frame = history(1).assign(interval_duration_seconds=interval)
    assert assess_building_eligibility("B", frame).level_name == "UNSUPPORTED_RESOLUTION"


@pytest.mark.parametrize("problem", ["overlap", "gap", "too_long"])
def test_forecaster_rejects_noncausal_target_window(problem):
    from universal.forecasting import UniversalForecaster
    frame = history()
    start = frame.timestamp_utc.iloc[-1] + pd.Timedelta(hours=1)
    if problem == "overlap":
        start -= pd.Timedelta(hours=2)
    elif problem == "gap":
        start += pd.Timedelta(hours=3)
    targets = pd.date_range(start, periods=25 if problem == "too_long" else 24, freq="h").strftime("%Y-%m-%dT%H:%M:%SZ").tolist()
    frame["timestamp_utc"] = frame.timestamp_utc.dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    with pytest.raises(ValueError, match="target|Target|24"):
        UniversalForecaster().predict_next_24h(frame, target_timestamps_utc=targets)
