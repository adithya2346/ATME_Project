"""Synthetic isolated fixtures for real-reading aggregation and classification."""
from datetime import datetime, timedelta, timezone

import pytest

from universal.consumption import analyze_consumption


def rows(count, start=0, value=1):
    return [{"timestamp_utc": (datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(hours=start+i)).isoformat(), "energy_kwh": value} for i in range(count)]


def test_empty_and_insufficient_reference_are_honest():
    result = analyze_consumption([])
    assert result["count"] == 0
    assert result["peak_interval"] is None
    assert result["average_interval_kwh"] is None
    assert result["severity"]["level"] == "UNCLASSIFIED"


def test_totals_reconcile_without_filling_missing_hours():
    sample = rows(1) + rows(1, start=5, value=3)
    result = analyze_consumption(sample[::-1])
    assert result["total_kwh"] == 4
    assert result["count"] == 2
    assert result["average_interval_kwh"] == 2
    assert result["peak_interval"]["energy_kwh"] == 3
    assert len(result["readings"]) == 2


@pytest.mark.parametrize("value,level", [(0, "LOW"), (1, "NORMAL"), (2, "CRITICAL")])
def test_prior_reference_classification(value, level):
    result = analyze_consumption(rows(1, start=200, value=value), rows(168))
    assert result["severity"]["level"] == level
    assert result["severity"]["reference_count"] == 168


def test_reference_must_precede_entire_reporting_window():
    with pytest.raises(ValueError, match="precede"):
        analyze_consumption(rows(2, start=100), rows(168))


@pytest.mark.parametrize("value", [-1, float("inf"), float("nan")])
def test_invalid_energy_rejected(value):
    with pytest.raises(ValueError):
        analyze_consumption(rows(1, value=value))


def test_duplicate_timestamp_rejected():
    with pytest.raises(ValueError, match="Duplicate"):
        analyze_consumption(rows(1) * 2)


def test_minute_reference_does_not_count_as_168_hours():
    reference = [{"timestamp_utc": (datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=i)).isoformat(), "energy_kwh": 1} for i in range(168)]
    assert analyze_consumption(rows(1, start=200), reference)["severity"]["level"] == "UNCLASSIFIED"


def test_high_band_uses_building_reference_distribution():
    reference = rows(200)
    for i, row in enumerate(reference):
        row["energy_kwh"] = i
    result = analyze_consumption(rows(1, start=201, value=190), reference)
    assert result["severity"]["level"] == "HIGH"
    assert result["severity"]["expected_range_kwh"]["upper"] == pytest.approx(179.1)
    assert "not a verified equipment fault" in result["severity"]["reason"]


def test_explicit_minute_interval_cannot_be_classified_against_hours():
    sample = rows(1, start=200)
    sample[0]["interval_duration_seconds"] = 60
    assert analyze_consumption(sample, rows(168))["severity"]["level"] == "UNCLASSIFIED"
