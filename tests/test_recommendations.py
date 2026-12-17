"""Unit tests for the ENERGIX AI recommendation engine."""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd
import pytest

from recommend import config
from recommend.engine import (
    RecommendationDataError,
    generate_recommendations,
)
from recommend.savings import (
    SavingsValidationError,
    calculate_co2_reduction_kg,
    calculate_energy_savings_kwh,
    calculate_financial_savings_inr,
    estimate_savings,
)


def _write_clean_csv(path: Path, rows: list[dict[str, object]]) -> Path:
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def _write_forecast_csv(path: Path, rows: list[dict[str, object]]) -> Path:
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def _normal_weekday_clean_rows(building_id: str = "B1") -> list[dict[str, object]]:
    """Generate normal campus consumption: higher during weekday daytime, low at night & weekend."""
    rows: list[dict[str, object]] = []
    # Mon-Fri (2026-12-07 to 2026-12-11)
    for day in range(7, 12):
        for hour, kwh in [(2, 8.0), (3, 8.5), (10, 30.0), (14, 31.0), (16, 29.0)]:
            rows.append(
                {
                    "timestamp": f"2026-12-{day:02d}T{hour:02d}:00:00",
                    "building_id": building_id,
                    "kwh": kwh,
                    "temp_c": 26.0,
                }
            )
    # Sat-Sun (2026-12-12 to 2026-12-13) low weekend load
    for day in (12, 13):
        for hour, kwh in [(10, 10.0), (14, 10.5)]:
            rows.append(
                {
                    "timestamp": f"2026-12-{day:02d}T{hour:02d}:00:00",
                    "building_id": building_id,
                    "kwh": kwh,
                    "temp_c": 25.0,
                }
            )
    return rows


def test_normal_consumption_no_recommendations(tmp_path: Path) -> None:
    clean_csv = _write_clean_csv(tmp_path / "clean.csv", _normal_weekday_clean_rows())
    forecast_csv = _write_forecast_csv(
        tmp_path / "forecast.csv",
        [
            {
                "timestamp": "2026-12-14T10:00:00",
                "building_id": "B1",
                "actual_kwh": None,
                "predicted_kwh": 30.0,
            }
        ],
    )

    recs = generate_recommendations("B1", clean_csv, forecast_csv)
    assert recs == []


def test_high_night_time_consumption(tmp_path: Path) -> None:
    rows = _normal_weekday_clean_rows()
    for r in rows:
        hour = int(str(r["timestamp"]).split("T")[1].split(":")[0])
        if hour <= 5 or hour >= 22:
            r["kwh"] = 28.0  # abnormally high night base load vs ~30 kWh daytime
    clean_csv = _write_clean_csv(tmp_path / "clean.csv", rows)

    recs = generate_recommendations("B1", clean_csv, tmp_path / "missing_forecast.csv")
    titles = [r["title"] for r in recs]
    assert "Reduce Night-Time Base Load" in titles
    night_rec = next(r for r in recs if r["title"] == "Reduce Night-Time Base Load")
    assert night_rec["saving_kwh"] > 0
    assert night_rec["saving_inr"] == round(
        night_rec["saving_kwh"] * config.ELECTRICITY_TARIFF_INR_PER_KWH, 2
    )


def test_predicted_peak_demand(tmp_path: Path) -> None:
    clean_csv = _write_clean_csv(tmp_path / "clean.csv", _normal_weekday_clean_rows())
    forecast_csv = _write_forecast_csv(
        tmp_path / "forecast.csv",
        [
            {
                "timestamp": "2026-12-14T14:00:00",
                "building_id": "B1",
                "actual_kwh": None,
                "predicted_kwh": 65.0,
            },
            {
                "timestamp": "2026-12-14T15:00:00",
                "building_id": "B1",
                "actual_kwh": None,
                "predicted_kwh": 70.0,
            },
        ],
    )

    recs = generate_recommendations("B1", clean_csv, forecast_csv)
    titles = [r["title"] for r in recs]
    assert "Shift Non-Essential Loads During Predicted Peak Demand" in titles
    peak_rec = next(
        r for r in recs if r["title"] == "Shift Non-Essential Loads During Predicted Peak Demand"
    )
    # Peak-load shifting must not be counted as guaranteed kWh reduction
    assert peak_rec["saving_kwh"] == 0.0
    assert peak_rec["saving_inr"] == 0.0
    assert "2026-12-14 14:00" in peak_rec["reason"]


def test_high_weekend_consumption(tmp_path: Path) -> None:
    rows = _normal_weekday_clean_rows()
    for r in rows:
        if "2026-12-12" in str(r["timestamp"]) or "2026-12-13" in str(r["timestamp"]):
            r["kwh"] = 28.0  # elevated weekend load close to weekday average
    clean_csv = _write_clean_csv(tmp_path / "clean.csv", rows)

    recs = generate_recommendations("B1", clean_csv, tmp_path / "missing_forecast.csv")
    titles = [r["title"] for r in recs]
    assert "Curb Elevated Weekend Energy Consumption" in titles


def test_unusual_consumption_spikes(tmp_path: Path) -> None:
    rows = _normal_weekday_clean_rows()
    # Inject one extreme isolated spike
    rows.append(
        {
            "timestamp": "2026-12-09T12:00:00",
            "building_id": "B1",
            "kwh": 140.0,
            "temp_c": 27.0,
        }
    )
    clean_csv = _write_clean_csv(tmp_path / "clean.csv", rows)

    recs = generate_recommendations("B1", clean_csv, tmp_path / "missing_forecast.csv")
    titles = [r["title"] for r in recs]
    assert "Investigate Unusual Consumption Spikes" in titles
    spike_rec = next(r for r in recs if r["title"] == "Investigate Unusual Consumption Spikes")
    assert "140.00 kWh" in spike_rec["reason"]


def test_unknown_building_and_missing_files(tmp_path: Path) -> None:
    clean_csv = _write_clean_csv(tmp_path / "clean.csv", _normal_weekday_clean_rows("B1"))
    assert generate_recommendations("UNKNOWN", clean_csv, tmp_path / "missing.csv") == []
    assert generate_recommendations("B1", tmp_path / "missing_clean.csv", tmp_path / "missing.csv") == []


def test_malformed_and_invalid_csv_inputs(tmp_path: Path) -> None:
    # Empty CSV
    empty_csv = tmp_path / "empty.csv"
    empty_csv.write_text("", encoding="utf-8")
    with pytest.raises(RecommendationDataError):
        generate_recommendations("B1", empty_csv, tmp_path / "missing.csv")

    # Missing required columns
    missing_col_csv = tmp_path / "missing_col.csv"
    missing_col_csv.write_text("timestamp,building_id,kwh\n2026-12-10T10:00:00,B1,10\n", encoding="utf-8")
    with pytest.raises(RecommendationDataError):
        generate_recommendations("B1", missing_col_csv, tmp_path / "missing.csv")

    # Invalid numeric values
    bad_num_csv = tmp_path / "bad_num.csv"
    bad_num_csv.write_text(
        "timestamp,building_id,kwh,temp_c\n2026-12-10T10:00:00,B1,abc,25.0\n",
        encoding="utf-8",
    )
    with pytest.raises(RecommendationDataError):
        generate_recommendations("B1", bad_num_csv, tmp_path / "missing.csv")


def test_savings_calculator_normal_and_co2() -> None:
    energy_kwh = calculate_energy_savings_kwh(excess_kwh=25.0, capture_factor=0.5)
    assert energy_kwh == 12.5

    financial_inr = calculate_financial_savings_inr(energy_kwh, tariff_inr_per_kwh=8.0)
    assert financial_inr == 100.0

    co2_kg = calculate_co2_reduction_kg(energy_kwh, emission_factor_kg_per_kwh=0.71)
    assert co2_kg == 8.88

    k, i = estimate_savings(excess_kwh=25.0, capture_factor=0.5, tariff_inr_per_kwh=8.0)
    assert k == 12.5 and i == 100.0


def test_savings_calculator_zero_and_peak_shift() -> None:
    assert calculate_energy_savings_kwh(0.0, capture_factor=0.5) == 0.0
    assert calculate_financial_savings_inr(0.0) == 0.0
    assert calculate_co2_reduction_kg(0.0) == 0.0

    # Peak-load shifting must not be counted as energy reduction
    k, i = estimate_savings(excess_kwh=40.0, capture_factor=0.5, is_load_shift_only=True)
    assert k == 0.0 and i == 0.0


@pytest.mark.parametrize(
    "bad_val",
    [-1.0, -0.01, "10", True, None, float("nan"), float("inf"), float("-inf")],
)
def test_savings_calculator_rejects_invalid_inputs(bad_val: object) -> None:
    with pytest.raises(SavingsValidationError):
        calculate_energy_savings_kwh(excess_kwh=bad_val)  # type: ignore[arg-type]

    with pytest.raises(SavingsValidationError):
        calculate_financial_savings_inr(saving_kwh=10.0, tariff_inr_per_kwh=bad_val)  # type: ignore[arg-type]

    with pytest.raises(SavingsValidationError):
        calculate_co2_reduction_kg(saving_kwh=10.0, emission_factor_kg_per_kwh=bad_val)  # type: ignore[arg-type]


def test_no_duplicate_recommendations_and_contract_keys(tmp_path: Path) -> None:
    rows = _normal_weekday_clean_rows()
    for r in rows:
        r["kwh"] = 29.0  # triggers night & weekend
    rows.append(
        {"timestamp": "2026-12-09T12:00:00", "building_id": "B1", "kwh": 150.0, "temp_c": 27.0}
    )
    clean_csv = _write_clean_csv(tmp_path / "clean.csv", rows)
    forecast_csv = _write_forecast_csv(
        tmp_path / "forecast.csv",
        [
            {
                "timestamp": "2026-12-14T14:00:00",
                "building_id": "B1",
                "actual_kwh": None,
                "predicted_kwh": 80.0,
            }
        ],
    )

    recs = generate_recommendations("B1", clean_csv, forecast_csv)
    titles = [r["title"] for r in recs]
    assert len(titles) == len(set(titles))
    for rec in recs:
        assert set(rec.keys()) == {"title", "reason", "saving_kwh", "saving_inr"}
        assert rec["saving_kwh"] >= 0.0 and math.isfinite(rec["saving_kwh"])
        assert rec["saving_inr"] >= 0.0 and math.isfinite(rec["saving_inr"])
