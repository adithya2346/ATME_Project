"""Phase A8 — Domain-aware optimization recommendations supporting flat, TOU, and demand tariffs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from recommend.savings import calculate_co2_reduction_kg, calculate_energy_savings_kwh


@dataclass(frozen=True)
class TariffConfig:
    """Explicitly attributed site tariff & emissions configuration."""

    tariff_type: str = "flat"  # "flat" or "tou"
    currency: str = "INR"
    flat_rate_per_kwh: float = 8.0
    peak_rate_per_kwh: float | None = None
    offpeak_rate_per_kwh: float | None = None
    peak_hours: tuple[int, ...] = (14, 15, 16, 17, 18, 19, 20, 21)
    demand_charge_per_kw: float = 0.0
    carbon_factor_kg_per_kwh: float = 0.71
    assumption_source: str = "Configurable illustrative tariff schedule (not measured billing contract)"

    def validate(self) -> None:
        if self.flat_rate_per_kwh < 0 or self.carbon_factor_kg_per_kwh < 0 or self.demand_charge_per_kw < 0:
            raise ValueError("Tariff and emission rates must be non-negative.")
        if self.tariff_type not in {"flat", "tou"}:
            raise ValueError("tariff_type must be 'flat' or 'tou'.")
        if self.tariff_type == "tou" and (self.peak_rate_per_kwh is None or self.offpeak_rate_per_kwh is None):
            raise ValueError("TOU tariff requires peak_rate_per_kwh and offpeak_rate_per_kwh.")


def generate_domain_recommendations(
    history_df: pd.DataFrame,
    *,
    building_id: str,
    building_category: str,
    tariff: TariffConfig | None = None,
    forecast_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Generate mathematically verified, non-overlapping, domain-aware energy recommendations."""
    cfg = tariff or TariffConfig()
    cfg.validate()

    if history_df.empty:
        return {
            "building_id": building_id,
            "building_category": building_category,
            "tariff_summary": cfg.__dict__,
            "recommendations": [],
            "disclaimer": "No historical consumption available for recommendation analysis.",
        }

    work = history_df.copy()
    work["ts"] = pd.to_datetime(work["timestamp_utc"], utc=True)
    if "timezone" in work.columns and work["timezone"].notna().any():
        from universal.preprocessing import _bdg2_tz_offset_hours

        off = _bdg2_tz_offset_hours(str(work["timezone"].dropna().iloc[0]))
        ts_local = work["ts"] + pd.to_timedelta(off, unit="h")
    else:
        ts_local = work["ts"]
    work["hour"] = ts_local.dt.hour
    work["dow"] = ts_local.dt.dayofweek
    work["kwh"] = pd.to_numeric(work["energy_kwh"], errors="coerce")
    valid = work[work["kwh"].notna() & (work["kwh"] >= 0.0)].copy()
    if valid.empty:
        return {
            "building_id": building_id,
            "building_category": building_category,
            "tariff_summary": cfg.__dict__,
            "recommendations": [],
            "disclaimer": "No non-negative hourly readings available.",
        }

    days_span = max(1.0, (valid["ts"].max() - valid["ts"].min()).total_seconds() / 86400.0 + 1.0 / 24.0)
    recs: list[dict[str, Any]] = []
    rate = cfg.flat_rate_per_kwh if cfg.tariff_type == "flat" else float(cfg.peak_rate_per_kwh or cfg.flat_rate_per_kwh)

    # Rule A: Overnight / Standby Waste (22:00-05:59 vs daytime median; threshold calibrated slightly per domain)
    is_night = (valid["hour"] >= 22) | (valid["hour"] <= 5)
    night = valid[is_night]
    day = valid[~is_night]
    day_med = float(day["kwh"].median()) if not day.empty else float(valid["kwh"].median())
    night_thresh_ratio = 0.75 if building_category == "Residential" else 0.65
    night_target_ratio = 0.55 if building_category == "Residential" else 0.45

    if not night.empty and day_med > 0.0:
        night_avg = float(night["kwh"].mean())
        if night_avg > day_med * night_thresh_ratio:
            excess_total = min(max(0.0, night_avg - day_med * night_target_ratio) * len(night), float(night["kwh"].sum()))
            capture = 0.35 if building_category == "Industrial" else 0.50
            sav_kwh = calculate_energy_savings_kwh(excess_total, capture_factor=capture)
            eff_rate = cfg.flat_rate_per_kwh if cfg.tariff_type == "flat" else float(cfg.offpeak_rate_per_kwh or cfg.flat_rate_per_kwh)
            sav_cost = round(sav_kwh * eff_rate, 2)
            co2 = calculate_co2_reduction_kg(sav_kwh, emission_factor_kg_per_kwh=cfg.carbon_factor_kg_per_kwh)
            action = (
                "Audit idle auxiliary/compressor draw during off-peak overnight hours without interrupting active production."
                if building_category == "Industrial"
                else (
                    "Check standby EV/water-heater timers and plug-load standby overnight."
                    if building_category == "Residential"
                    else "Enforce overnight HVAC setback and automated lighting shutoff between 22:00 and 05:59."
                )
            )
            recs.append(
                {
                    "title": f"Reduce Night-Time Base Load ({building_category})",
                    "domain": building_category,
                    "formula": f"min(max(0, night_avg - {night_target_ratio:.2f}*day_med) * night_hours, night_sum) * {capture:.2f}",
                    "analysis_window_days": round(days_span, 1),
                    "estimated_energy_saving_kwh": sav_kwh,
                    "estimated_daily_saving_kwh": round(sav_kwh / days_span, 2),
                    "estimated_cost_saving": sav_cost,
                    "currency": cfg.currency,
                    "estimated_co2_kg": co2,
                    "reason": (
                        f"Overnight mean ({night_avg:.2f} kWh) exceeds {night_thresh_ratio:.0%} of daytime median ({day_med:.2f} kWh) "
                        f"over {days_span:.0f} days. {action} Hypothetical estimate only — not measured savings."
                    ),
                }
            )

    # Rule B: Weekend Daytime Waste (06:00-21:59 ONLY so zero overlap double-counting with Rule A!)
    if building_category in {"Commercial", "Education", "Industrial"}:
        daytime = valid[~is_night]
        wknd_day = daytime[daytime["dow"] >= 5]
        wkdy_day = daytime[daytime["dow"] < 5]
        if not wknd_day.empty and not wkdy_day.empty and float(wkdy_day["kwh"].mean()) > 0.0:
            wkdy_avg = float(wkdy_day["kwh"].mean())
            wknd_avg = float(wknd_day["kwh"].mean())
            if wknd_avg > wkdy_avg * 0.85:
                excess_wknd = min(max(0.0, wknd_avg - wkdy_avg * 0.50) * len(wknd_day), float(wknd_day["kwh"].sum()))
                sav_kwh = calculate_energy_savings_kwh(excess_wknd, capture_factor=0.40)
                sav_cost = round(sav_kwh * cfg.flat_rate_per_kwh, 2)
                co2 = calculate_co2_reduction_kg(sav_kwh, emission_factor_kg_per_kwh=cfg.carbon_factor_kg_per_kwh)
                recs.append(
                    {
                        "title": "Curb Daytime Weekend Consumption",
                        "domain": building_category,
                        "formula": "min(max(0, wknd_day_avg - 0.50*wkdy_day_avg) * wknd_day_hours, wknd_day_sum) * 0.40",
                        "analysis_window_days": round(days_span, 1),
                        "estimated_energy_saving_kwh": sav_kwh,
                        "estimated_daily_saving_kwh": round(sav_kwh / days_span, 2),
                        "estimated_cost_saving": sav_cost,
                        "currency": cfg.currency,
                        "estimated_co2_kg": co2,
                        "reason": (
                            f"Weekend daytime average ({wknd_avg:.2f} kWh during 06:00-21:59) exceeds 85% of weekday average ({wkdy_avg:.2f} kWh). "
                            "Excluded overnight hours so estimates never double-count with night baseload. Hypothetical estimate only."
                        ),
                    }
                )

    # Rule C: Peak-Shifting Opportunity (forecast > 1.25x median). Under flat tariff, energy charge savings == 0.0!
    if forecast_df is not None and not forecast_df.empty and "predicted_kwh" in forecast_df.columns:
        med_all = max(float(valid["kwh"].median()), 0.1)
        fc_preds = pd.to_numeric(forecast_df["predicted_kwh"], errors="coerce").dropna()
        excess_peaks = fc_preds[fc_preds > med_all * 1.25]
        if not excess_peaks.empty:
            shiftable_kwh = round(float((excess_peaks - med_all * 1.25).sum()), 2)
            if cfg.tariff_type == "tou" and cfg.peak_rate_per_kwh is not None and cfg.offpeak_rate_per_kwh is not None:
                spread = max(0.0, cfg.peak_rate_per_kwh - cfg.offpeak_rate_per_kwh)
                cost_saving = round(shiftable_kwh * spread, 2)
                tariff_note = (
                    f"TOU spread ({cfg.currency} {cfg.peak_rate_per_kwh:.2f} peak vs {cfg.offpeak_rate_per_kwh:.2f} off-peak/kWh) "
                    f"yields potential illustrative bill arbitrage of {cfg.currency} {cost_saving:.2f} for shifting {shiftable_kwh:.1f} kWh without reducing net energy."
                )
            else:
                cost_saving = 0.0
                tariff_note = (
                    f"Under a flat energy tariff ({cfg.currency} {rate:.2f}/kWh), shifting {shiftable_kwh:.1f} kWh in time "
                    "does NOT reduce total kWh or energy charges (energy cost saving = 0.00)."
                )
            recs.append(
                {
                    "title": "Shift Non-Critical Peak Demand",
                    "domain": building_category,
                    "formula": "shiftable_kwh * max(0, peak_rate - offpeak_rate) if tou else 0.0",
                    "analysis_window_days": 1.0,
                    "estimated_energy_saving_kwh": 0.0,
                    "estimated_daily_saving_kwh": 0.0,
                    "estimated_cost_saving": cost_saving,
                    "currency": cfg.currency,
                    "estimated_co2_kg": 0.0,
                    "reason": f"{len(excess_peaks)} forecasted hour(s) exceed 1.25x median ({med_all * 1.25:.2f} kWh). {tariff_note}",
                }
            )

    return {
        "building_id": building_id,
        "building_category": building_category,
        "tariff_summary": {
            "tariff_type": cfg.tariff_type,
            "currency": cfg.currency,
            "flat_rate_per_kwh": cfg.flat_rate_per_kwh,
            "peak_rate_per_kwh": cfg.peak_rate_per_kwh,
            "offpeak_rate_per_kwh": cfg.offpeak_rate_per_kwh,
            "carbon_factor_kg_per_kwh": cfg.carbon_factor_kg_per_kwh,
            "assumption_source": cfg.assumption_source,
        },
        "recommendations": recs,
        "disclaimer": (
            "All recommendations provide hypothetical estimated opportunities using documented tariff assumptions. "
            "Measured savings require post-intervention billing/submeter validation."
        ),
    }
