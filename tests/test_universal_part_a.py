"""Comprehensive unit & integration tests covering Phases A1–A8."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from universal.anomaly import detect_anomalies
from universal.classification import CATEGORIES, classify_building_load
from universal.forecasting import (
    UNIVERSAL_META_PATH,
    UniversalForecaster,
    compute_forecast_metrics,
)
from universal.industrial import ADVISORY_SAFETY_NOTICE, compute_industrial_facility_analytics
from universal.optimization import TariffConfig, generate_domain_recommendations
from universal.personalization import assess_building_eligibility, personalize_and_evaluate_building
from universal.preprocessing import (
    PROCESSED_DIR,
    causal_short_gap_fill,
    normalize_power_to_energy,
)


def _synthetic_test_hourly(
    hours: int = 800,
    *,
    base_kwh: float = 120.0,
    tz: str = "UTC",
    building_id: str = "FIXTURE_BLD",
) -> pd.DataFrame:
    """Explicit isolated test fixture — never used as production data."""
    idx = pd.date_range("2025-01-01T00:00:00Z", periods=hours, freq="h")
    vals = []
    for i, ts in enumerate(idx):
        diurnal = 25.0 if 8 <= ts.hour <= 18 else -15.0
        wknd = -20.0 if ts.dayofweek >= 5 else 10.0
        vals.append(max(5.0, base_kwh + diurnal + wknd + (i % 5) * 1.5))
    return pd.DataFrame(
        {
            "building_id": building_id,
            "timestamp_utc": idx.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "timezone": tz,
            "energy_kwh": vals,
            "average_power_kw": vals,
            "temperature_c": 18.0 + 4.0 * np.sin(np.arange(hours) * 2 * np.pi / 24.0),
        }
    )


def test_phase_a1_a2_unit_conversions_and_causal_gaps() -> None:
    # 1 kW over 60 seconds = 1/60 kWh; 1000 W over 900s = 0.25 kWh
    kwh_from_kw, _ = normalize_power_to_energy(pd.Series([6.0, -2.0]), unit="kw", interval_duration_seconds=60)
    assert kwh_from_kw.iloc[0] == pytest.approx(0.1)
    assert pd.isna(kwh_from_kw.iloc[1])  # Negative power rejected safely

    kwh_from_w, _ = normalize_power_to_energy(pd.Series([2000.0]), unit="w", interval_duration_seconds=900)
    assert kwh_from_w.iloc[0] == pytest.approx(0.5)

    # Cumulative counter with reset drops reset diff cleanly to NaN without fabricated consumption
    cum, _ = normalize_power_to_energy(pd.Series([100.0, 105.0, 2.0, 8.0]), unit="cumulative_kwh", interval_duration_seconds=3600)
    assert cum.iloc[1] == pytest.approx(5.0)
    assert pd.isna(cum.iloc[2])
    assert cum.iloc[3] == pytest.approx(6.0)

    # Causal <=3h gap fills ONLY once gap closes; >3h remains NaN
    ts = pd.date_range("2025-01-01", periods=10, freq="h")
    vals = pd.Series([10.0, np.nan, np.nan, 14.0, 15.0, np.nan, np.nan, np.nan, np.nan, 20.0])
    filled, flags, avail = causal_short_gap_fill(vals, pd.Series(ts), max_gap_hours=3)
    assert flags.iloc[1] == "imputed_causal"
    assert pd.Timestamp(avail.iloc[1]) == ts[3]  # Closed at hour 3!
    assert filled.iloc[1] == 10.0  # Strictly backward observed value, NEVER 14.0 future
    assert flags.iloc[6] == "missing"
    assert pd.isna(filled.iloc[6])


def test_phase_a3_registry_and_classifier_abstention() -> None:
    report_path = Path("universal/artifacts/classification_report.json")
    assert report_path.exists()
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    assert rep["total_buildings_evaluated"] >= 1000
    assert set(rep["models"]["lightgbm"]["confusion_matrix_labels"]) == set(CATEGORIES)

    df = _synthetic_test_hourly(300, base_kwh=80.0)
    res = classify_building_load(df)
    assert res["top_candidate"] in CATEGORIES
    assert 0.0 <= res["confidence"] <= 1.0
    # Strict threshold -> returns UNKNOWN explicitly when threshold higher than probability
    forced_abstain = classify_building_load(df, threshold=0.9999)
    assert forced_abstain["predicted_category"] == "UNKNOWN"
    assert forced_abstain["requires_confirmation"] is True


def test_phase_a4_universal_forecaster_unseen_and_no_temperature() -> None:
    assert UNIVERSAL_META_PATH.exists()
    fc = UniversalForecaster()
    hist = _synthetic_test_hourly(400, base_kwh=25.0)
    hist["temperature_c"] = np.nan  # Missing weather handled natively without crashing
    last_ts = pd.Timestamp(hist["timestamp_utc"].iloc[-1])
    targets = [(last_ts + pd.Timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ") for h in range(1, 25)]

    preds = fc.predict_next_24h(
        hist,
        target_timestamps_utc=targets,
        building_category="Residential",
        floor_area_m2=None,
    )
    assert len(preds) == 24
    assert (preds["predicted_kwh"] >= 0.0).all()
    assert (preds["method"] == "universal_lightgbm").all()

    # Zero-handling metric check
    m = compute_forecast_metrics(np.array([0.0, 10.0, 20.0]), np.array([0.5, 11.0, 18.0]))
    assert m["zero_actual_rows"] == 1
    assert m["mape_pos"] is not None


def test_phase_a5_personalization_levels_and_promotion_gate(tmp_path: Path) -> None:
    # Level 0: Awaiting
    assert assess_building_eligibility("B0", pd.DataFrame()).level == 0
    # Level 1: Limited
    assert assess_building_eligibility("B1", _synthetic_test_hourly(72)).level == 1
    # Level 2: Global eligible
    assert assess_building_eligibility("B2", _synthetic_test_hourly(240)).level == 2
    # Level 3: Personalization on real unseen building from preprocessed cohort (if present)
    canon_path = PROCESSED_DIR / "canonical_hourly.csv.gz"
    if canon_path.exists():
        meta = json.loads(UNIVERSAL_META_PATH.read_text(encoding="utf-8"))
        unseen_bid = meta["unseen_building_ids"][0]
        df = pd.read_csv(canon_path, usecols=["building_id", "building_category", "timestamp_utc", "timezone", "energy_kwh", "temperature_c", "floor_area_m2"])
        bld_df = df[df["building_id"] == unseen_bid].copy()
        res = personalize_and_evaluate_building(
            building_id=unseen_bid,
            history_df=bld_df,
            building_category=str(bld_df["building_category"].iloc[0]),
            artifacts_dir=tmp_path / "pers",
        )
        assert "global_metrics" in res and "personalized_metrics" in res
        if res["promoted"]:
            assert res["personalized_metrics"]["mae"] < res["global_metrics"]["mae"]
            assert res["lifecycle_status"] == "ACTIVE"
        else:
            assert res["lifecycle_status"] == "REJECTED_KEEP_GLOBAL"


def test_phase_a6_industrial_analytics() -> None:
    df = _synthetic_test_hourly(200, base_kwh=250.0, building_id="TEST_IND")
    analytics = compute_industrial_facility_analytics(df)
    assert "Day_Shift_08_16" in analytics["shift_breakdown"]
    assert "UNAVAILABLE" in analytics["production_intensity_status"]
    assert analytics["advisory_notice"] == ADVISORY_SAFETY_NOTICE


def test_phase_a7_anomaly_separation_and_injected_robustness() -> None:
    df = _synthetic_test_hourly(120, base_kwh=100.0)
    # Inject synthetic data faults and consumption spike for robustness testing (NOT field precision)
    df.loc[10, "energy_kwh"] = -5.0  # negative
    df.loc[20:26, "energy_kwh"] = 77.777  # stuck flatline 7 hours
    df.loc[80, "energy_kwh"] = 950.0  # massive operational spike

    alerts = detect_anomalies(df, building_id="TEST_ANOM")
    methods = {a["detection_method"] for a in alerts}
    classes = {a["anomaly_class"] for a in alerts}
    assert "non_negative_bound_check" in methods
    assert "stuck_meter_flatline" in methods
    assert "robust_mad_zscore" in methods
    assert classes == {"data_quality", "operational"}


def test_phase_a8_domain_recommendations_flat_vs_tou() -> None:
    df = _synthetic_test_hourly(240, base_kwh=100.0)
    # Elevate night consumption artificially in fixture to trigger night rule
    hrs = pd.to_datetime(df["timestamp_utc"]).dt.hour
    df.loc[(hrs >= 22) | (hrs <= 5), "energy_kwh"] = 180.0
    fc_df = pd.DataFrame(
        {
            "timestamp_utc": ["2025-01-12T18:00:00Z"],
            "predicted_kwh": [260.0],
        }
    )

    flat_res = generate_domain_recommendations(
        df,
        building_id="TEST_REC",
        building_category="Commercial",
        tariff=TariffConfig(tariff_type="flat", flat_rate_per_kwh=8.0),
        forecast_df=fc_df,
    )
    peak_flat = [r for r in flat_res["recommendations"] if "Peak" in r["title"]][0]
    assert peak_flat["estimated_energy_saving_kwh"] == 0.0
    assert peak_flat["estimated_cost_saving"] == 0.0

    tou_res = generate_domain_recommendations(
        df,
        building_id="TEST_REC",
        building_category="Commercial",
        tariff=TariffConfig(tariff_type="tou", flat_rate_per_kwh=8.0, peak_rate_per_kwh=12.0, offpeak_rate_per_kwh=6.0),
        forecast_df=fc_df,
    )
    peak_tou = [r for r in tou_res["recommendations"] if "Peak" in r["title"]][0]
    assert peak_tou["estimated_energy_saving_kwh"] == 0.0  # Pure load shifting doesn't cut kWh
    assert peak_tou["estimated_cost_saving"] > 0.0  # TOU rate spread arbitrage
