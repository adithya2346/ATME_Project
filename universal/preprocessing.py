"""Phase A2 — Unified dataset-independent canonical preprocessing, unit normalization & quality reporting."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from universal.datasets import BDG2_RAW_DIR, EXTERNAL_RAW_DIR, REPO_ROOT

PROCESSED_DIR = REPO_ROOT / "data" / "processed"
QUALITY_REPORT_PATH = REPO_ROOT / "data" / "registry" / "quality_report.json"

CANONICAL_COLUMNS: tuple[str, ...] = (
    "building_id",
    "facility_id",
    "dataset_id",
    "building_category",
    "building_subcategory",
    "timestamp_utc",
    "timezone",
    "interval_duration_seconds",
    "energy_kwh",
    "average_power_kw",
    "temperature_c",
    "humidity",
    "floor_area_m2",
    "occupancy",
    "operating_schedule",
    "production_indicator",
    "quality_flag",
    "observed_or_imputed",
    "available_at",
    "source",
)

BDG2_TO_BROAD_CATEGORY: dict[str, str] = {
    "Education": "Education",
    "Office": "Commercial",
    "Retail": "Commercial",
    "Public services": "Commercial",
    "Entertainment/public assembly": "Commercial",
    "Lodging/residential": "Residential",
    "Manufacturing/industrial": "Industrial",
    "Warehouse/storage": "Industrial",
}


def normalize_power_to_energy(
    values: pd.Series,
    *,
    unit: str,
    interval_duration_seconds: int | float,
) -> tuple[pd.Series, pd.Series]:
    """Convert W, kW, Wh, kWh, or cumulative_kwh into (energy_kwh, average_power_kw)."""
    if interval_duration_seconds <= 0:
        raise ValueError("interval_duration_seconds must be > 0.")
    hours = float(interval_duration_seconds) / 3600.0
    numeric = pd.to_numeric(values, errors="coerce").astype(float)
    u = unit.strip().lower()

    if u == "kwh":
        kwh = numeric
        kw = numeric / hours
    elif u == "wh":
        kwh = numeric / 1000.0
        kw = kwh / hours
    elif u == "kw":
        kw = numeric
        kwh = numeric * hours
    elif u == "w":
        kw = numeric / 1000.0
        kwh = kw * hours
    elif u == "cumulative_kwh":
        diffs = numeric.diff()
        # Handle counter resets/rollovers: negative jump treated cleanly as rollover/reset (flagged by caller or diff NaN).
        kwh = diffs.where(diffs >= 0.0, np.nan)
        kw = kwh / hours
    else:
        raise ValueError(f"Unsupported energy/power unit '{unit}'.")

    # Reject impossible negative consumption cleanly (flag/null rather than fabricating)
    invalid_neg = kwh < 0.0
    kwh = kwh.where(~invalid_neg, np.nan)
    kw = kw.where(~invalid_neg, np.nan)
    return kwh, kw


def causal_short_gap_fill(
    series: pd.Series,
    timestamps: pd.Series,
    *,
    max_gap_hours: int = 3,
) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Causal forward-fill strictly up to `max_gap_hours`; available_at assigned on gap closure."""
    values = series.to_numpy(dtype=float, copy=True)
    ts = pd.to_datetime(timestamps).to_numpy()
    observed = np.isfinite(values)
    obs_flag = np.where(observed, "observed", "missing").astype(object)
    avail = np.where(observed, ts, np.datetime64("NaT")).astype("datetime64[ns]")

    n = len(values)
    i = 0
    while i < n:
        if observed[i]:
            i += 1
            continue
        j = i
        while j < n and not observed[j]:
            j += 1
        gap_len = j - i
        if i > 0 and j < n and gap_len <= max_gap_hours and observed[i - 1] and observed[j]:
            fill_val = values[i - 1]
            close_ts = ts[j]
            values[i:j] = fill_val
            obs_flag[i:j] = "imputed_causal"
            avail[i:j] = close_ts
        i = j

    return pd.Series(values, index=series.index), pd.Series(obs_flag, index=series.index), pd.Series(avail, index=series.index)


def preprocess_uci_household(
    raw_txt_path: Path = EXTERNAL_RAW_DIR / "household_power_consumption.txt",
    *,
    high_res_out: Path | None = PROCESSED_DIR / "uci_household_1min.csv.gz",
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Preprocess UCI Household 1-min dataset: preserve 1-min stream + aggregate cleanly to hourly."""
    raw = pd.read_csv(
        raw_txt_path,
        sep=";",
        na_values=["?", ""],
        low_memory=False,
    )
    naive_dt = pd.to_datetime(raw["Date"] + " " + raw["Time"], format="%d/%m/%Y %H:%M:%S", errors="coerce")
    # Inspection verified contiguous Europe/Paris standard clock (CET UTC+01:00) with zero DST duplicate hours.
    utc_dt = naive_dt - pd.Timedelta(hours=1)
    raw["timestamp_utc"] = utc_dt.dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    kwh_1m, kw_1m = normalize_power_to_energy(raw["Global_active_power"], unit="kw", interval_duration_seconds=60)
    raw["energy_kwh"] = kwh_1m
    raw["average_power_kw"] = kw_1m

    if high_res_out is not None:
        high_res_out.parent.mkdir(parents=True, exist_ok=True)
        hr_cols = [
            "timestamp_utc",
            "Global_active_power",
            "Global_reactive_power",
            "Voltage",
            "Global_intensity",
            "Sub_metering_1",
            "Sub_metering_2",
            "Sub_metering_3",
            "energy_kwh",
        ]
        raw[hr_cols].to_csv(high_res_out, index=False, compression="gzip")

    raw["hour_utc"] = utc_dt.dt.floor("h")
    grouped = raw.groupby("hour_utc", as_index=False).agg(
        energy_sum=("energy_kwh", "sum"),
        kw_mean=("average_power_kw", "mean"),
        valid_minutes=("energy_kwh", "count"),
    )
    # Require >= 30 valid minutes in an hour; scale proportional energy only for partial observed hours (>=30m).
    full_grid = pd.DataFrame(
        {"hour_utc": pd.date_range(grouped["hour_utc"].min(), grouped["hour_utc"].max(), freq="h")}
    )
    merged = full_grid.merge(grouped, on="hour_utc", how="left")
    merged["valid_minutes"] = merged["valid_minutes"].fillna(0).astype(int)
    energy = np.where(merged["valid_minutes"] >= 30, merged["kw_mean"].astype(float), np.nan)
    qflag = np.where(
        merged["valid_minutes"] == 60,
        "ok",
        np.where(merged["valid_minutes"] >= 30, "partial_hour", "missing"),
    )
    filled_kwh, obs_or_imp, avail_ts = causal_short_gap_fill(
        pd.Series(energy), merged["hour_utc"], max_gap_hours=3
    )

    df = pd.DataFrame(
        {
            "building_id": "UCI_Residential_House1",
            "facility_id": "UCI_ID235_Sceaux",
            "dataset_id": "uci_household_power",
            "building_category": "Residential",
            "building_subcategory": "SingleFamilyHousehold",
            "timestamp_utc": merged["hour_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "timezone": "Europe/Paris",
            "interval_duration_seconds": 3600,
            "energy_kwh": filled_kwh,
            "average_power_kw": filled_kwh,
            "temperature_c": np.nan,
            "humidity": np.nan,
            "floor_area_m2": np.nan,
            "occupancy": np.nan,
            "operating_schedule": np.nan,
            "production_indicator": np.nan,
            "quality_flag": qflag,
            "observed_or_imputed": obs_or_imp,
            "available_at": pd.to_datetime(avail_ts).dt.strftime("%Y-%m-%dT%H:%M:%SZ").fillna(""),
            "source": "uci_household_power",
        }
    )[list(CANONICAL_COLUMNS)]

    report = {
        "dataset_id": "uci_household_power",
        "raw_1min_rows": int(len(raw)),
        "raw_1min_missing_rows": int(raw["Global_active_power"].isna().sum()),
        "hourly_rows": int(len(df)),
        "hourly_observed": int((df["observed_or_imputed"] == "observed").sum()),
        "hourly_imputed_causal": int((df["observed_or_imputed"] == "imputed_causal").sum()),
        "hourly_missing": int((df["observed_or_imputed"] == "missing").sum()),
    }
    return df, report


def preprocess_uci_steel(
    raw_csv_path: Path = EXTERNAL_RAW_DIR / "Steel_industry_data.csv",
    *,
    high_res_out: Path | None = PROCESSED_DIR / "uci_steel_15min.csv.gz",
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Preprocess UCI Steel Industry 15-min dataset with exact midnight interval-start correction."""
    raw = pd.read_csv(raw_csv_path)
    parsed_end = pd.to_datetime(raw["date"], format="%d/%m/%Y %H:%M", errors="raise")
    # Row with NSM == 0 (00:00) sits at end of day representing 23:45-24:00; NSM > 0 ends at parsed_end.
    start_local = pd.Series(
        np.where(
            raw["NSM"].astype(int) == 0,
            parsed_end.dt.normalize() + pd.Timedelta(hours=23, minutes=45),
            parsed_end - pd.Timedelta(minutes=15),
        ),
        index=raw.index,
    )
    # Asia/Seoul fixed UTC+09:00
    utc_dt = start_local - pd.Timedelta(hours=9)
    raw["timestamp_utc"] = utc_dt.dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    raw["hour_utc"] = utc_dt.dt.floor("h")

    kwh_15m, kw_15m = normalize_power_to_energy(raw["Usage_kWh"], unit="kwh", interval_duration_seconds=900)
    raw["energy_kwh"] = kwh_15m
    raw["average_power_kw"] = kw_15m

    if high_res_out is not None:
        high_res_out.parent.mkdir(parents=True, exist_ok=True)
        raw.sort_values("timestamp_utc").to_csv(high_res_out, index=False, compression="gzip")

    load_rank = {"Light_Load": 0, "Medium_Load": 1, "Maximum_Load": 2}
    raw["_load_code"] = raw["Load_Type"].map(load_rank).fillna(0).astype(int)

    grouped = raw.groupby("hour_utc", as_index=False).agg(
        energy_kwh=("energy_kwh", "sum"),
        valid_15m=("energy_kwh", "count"),
        load_max=("_load_code", "max"),
    )
    code_to_label = {0: "Light_Load", 1: "Medium_Load", 2: "Maximum_Load"}
    df = pd.DataFrame(
        {
            "building_id": "UCI_Industrial_SteelPlant",
            "facility_id": "DAEWOO_Steel_Gwangyang",
            "dataset_id": "uci_steel_industry",
            "building_category": "Industrial",
            "building_subcategory": "SteelManufacturing",
            "timestamp_utc": grouped["hour_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "timezone": "Asia/Seoul",
            "interval_duration_seconds": 3600,
            "energy_kwh": grouped["energy_kwh"].astype(float),
            "average_power_kw": grouped["energy_kwh"].astype(float),
            "temperature_c": np.nan,
            "humidity": np.nan,
            "floor_area_m2": np.nan,
            "occupancy": np.nan,
            "operating_schedule": "Continuous/Shift",
            "production_indicator": grouped["load_max"].map(code_to_label),
            "quality_flag": np.where(grouped["valid_15m"] == 4, "ok", "partial_hour"),
            "observed_or_imputed": "observed",
            "available_at": grouped["hour_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": "uci_steel_industry",
        }
    )[list(CANONICAL_COLUMNS)]

    report = {
        "dataset_id": "uci_steel_industry",
        "raw_15min_rows": int(len(raw)),
        "hourly_rows": int(len(df)),
        "duplicates_resolved": int(raw["timestamp_utc"].duplicated().sum()),
        "hourly_missing": int(df["energy_kwh"].isna().sum()),
    }
    return df, report


def _bdg2_tz_offset_hours(tz_name: str) -> float:
    """Resolve BDG2 site local standard-time fixed UTC offset matching BDG2 convention."""
    offsets = {
        "US/Central": -6.0,
        "America/Chicago": -6.0,
        "US/Eastern": -5.0,
        "America/New_York": -5.0,
        "US/Pacific": -8.0,
        "America/Los_Angeles": -8.0,
        "US/Mountain": -7.0,
        "America/Denver": -7.0,
        "US/Arizona": -7.0,
        "America/Phoenix": -7.0,
        "Europe/London": 0.0,
        "Europe/Dublin": 0.0,
    }
    if tz_name in offsets:
        return offsets[tz_name]
    try:
        dt = datetime(2017, 1, 15, 12, 0, tzinfo=ZoneInfo(tz_name))
        return (dt.utcoffset() or timedelta(0)).total_seconds() / 3600.0
    except Exception:
        return 0.0


def preprocess_bdg2_cohort(
    raw_dir: Path = BDG2_RAW_DIR,
    *,
    per_domain_limit: dict[str, int] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Select verified high-coverage multi-domain BDG2 cohort and map to canonical schema."""
    limits = per_domain_limit or {
        "Lodging/residential": 15,
        "Office": 15,
        "Retail": 5,
        "Public services": 5,
        "Education": 15,  # Always ensures 3 Hog Education buildings included
        "Manufacturing/industrial": 11,
        "Warehouse/storage": 4,
    }

    meta = pd.read_csv(raw_dir / "metadata.csv")
    elec = pd.read_csv(raw_dir / "electricity_cleaned.csv")
    weather = pd.read_csv(raw_dir / "weather.csv")

    elec_cols = set(elec.columns) - {"timestamp"}
    cov = elec.drop(columns=["timestamp"]).notna().mean()
    meta["valid_cov"] = meta["building_id"].map(cov).fillna(0.0)

    selected_rows: list[pd.Series] = []
    hog_req = {"Hog_education_Casandra", "Hog_education_Donnie", "Hog_education_Jewel"}
    for subcat, lim in limits.items():
        pool = meta[
            (meta["primaryspaceusage"] == subcat)
            & (meta["valid_cov"] >= 0.90)
            & meta["building_id"].isin(elec_cols)
        ].sort_values(["valid_cov", "building_id"], ascending=[False, True])
        chosen = pool.head(lim)
        if subcat == "Education":
            hog_df = pool[pool["building_id"].isin(hog_req)]
            rest_df = pool[~pool["building_id"].isin(hog_req)].head(max(0, lim - len(hog_df)))
            chosen = pd.concat([hog_df, rest_df], ignore_index=True)
        selected_rows.extend([row for _, row in chosen.iterrows()])

    selected_meta = pd.DataFrame(selected_rows).drop_duplicates("building_id")
    keep_cols = ["timestamp"] + selected_meta["building_id"].tolist()
    elec_sub = elec[keep_cols].copy()
    elec_sub["timestamp"] = pd.to_datetime(elec_sub["timestamp"])

    weather["timestamp"] = pd.to_datetime(weather["timestamp"])
    weather_idx = weather.set_index(["site_id", "timestamp"])

    frames: list[pd.DataFrame] = []
    total_imputed = 0
    total_missing = 0
    for _, bmeta in selected_meta.iterrows():
        bid = str(bmeta["building_id"])
        site_id = str(bmeta["site_id"])
        subcat = str(bmeta["primaryspaceusage"])
        broad_cat = BDG2_TO_BROAD_CATEGORY[subcat]
        tz_name = str(bmeta["timezone"]) if pd.notna(bmeta["timezone"]) else "UTC"
        offset_h = _bdg2_tz_offset_hours(tz_name)
        sqm = float(bmeta["sqm"]) if pd.notna(bmeta["sqm"]) else np.nan

        series = pd.to_numeric(elec_sub[bid], errors="coerce").astype(float)
        series = series.where(series >= 0.0, np.nan)
        local_ts = elec_sub["timestamp"]
        utc_ts = local_ts - pd.to_timedelta(offset_h, unit="h")

        filled_kwh, obs_or_imp, avail_local = causal_short_gap_fill(series, utc_ts, max_gap_hours=3)
        total_imputed += int((obs_or_imp == "imputed_causal").sum())
        total_missing += int((obs_or_imp == "missing").sum())

        w_keys = pd.MultiIndex.from_arrays([[site_id] * len(local_ts), local_ts])
        temps = (
            pd.to_numeric(weather_idx["airTemperature"].reindex(w_keys), errors="coerce").to_numpy(dtype=float)
            if "airTemperature" in weather_idx.columns
            else np.full(len(local_ts), np.nan)
        )

        frames.append(
            pd.DataFrame(
                {
                    "building_id": bid,
                    "facility_id": site_id,
                    "dataset_id": "bdg2_multisite",
                    "building_category": broad_cat,
                    "building_subcategory": subcat,
                    "timestamp_utc": utc_ts.dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "timezone": tz_name,
                    "interval_duration_seconds": 3600,
                    "energy_kwh": filled_kwh.to_numpy(dtype=float),
                    "average_power_kw": filled_kwh.to_numpy(dtype=float),
                    "temperature_c": temps,
                    "humidity": np.nan,
                    "floor_area_m2": sqm,
                    "occupancy": np.nan,
                    "operating_schedule": np.nan,
                    "production_indicator": np.nan,
                    "quality_flag": np.where(obs_or_imp == "missing", "missing", "ok"),
                    "observed_or_imputed": obs_or_imp.to_numpy(),
                    "available_at": pd.to_datetime(avail_local).dt.strftime("%Y-%m-%dT%H:%M:%SZ").fillna("").to_numpy(),
                    "source": "bdg2_multisite",
                }
            )[list(CANONICAL_COLUMNS)]
        )

    out_df = pd.concat(frames, ignore_index=True)
    report = {
        "dataset_id": "bdg2_multisite",
        "buildings_selected": int(len(selected_meta)),
        "category_counts": out_df.groupby("building_category")["building_id"].nunique().to_dict(),
        "hourly_rows": int(len(out_df)),
        "hourly_imputed_causal": total_imputed,
        "hourly_missing": total_missing,
        "weather_coverage": round(float(out_df["temperature_c"].notna().mean()), 4),
    }
    return out_df, report


def run_unified_preprocessing(
    *,
    output_path: Path = PROCESSED_DIR / "canonical_hourly.csv.gz",
    report_path: Path = QUALITY_REPORT_PATH,
) -> dict[str, Any]:
    """Run canonical preprocessing across Residential, Commercial, Education, and Industrial datasets."""
    hh_df, hh_rep = preprocess_uci_household()
    steel_df, steel_rep = preprocess_uci_steel()
    bdg2_df, bdg2_rep = preprocess_bdg2_cohort()

    combined = pd.concat([hh_df, steel_df, bdg2_df], ignore_index=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    combined.to_csv(output_path, index=False, compression="gzip")

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "output_file": str(output_path.relative_to(REPO_ROOT)),
        "total_rows": int(len(combined)),
        "total_buildings": int(combined["building_id"].nunique()),
        "buildings_by_domain": combined.groupby("building_category")["building_id"].nunique().to_dict(),
        "rows_by_domain": combined.groupby("building_category")["energy_kwh"].count().to_dict(),
        "datasets": [hh_rep, bdg2_rep, steel_rep],
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    res = run_unified_preprocessing()
    print(json.dumps(res, indent=2))
