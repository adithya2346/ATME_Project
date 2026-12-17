"""Phase B1: Authentic NILM dataset acquisition, registry, and honest access reporting."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
EXTERNAL_DIR = PROJECT_ROOT / "data" / "external"
REGISTRY_DIR = PROJECT_ROOT / "data" / "registry"
NILM_REGISTRY_PATH = REGISTRY_DIR / "nilm_dataset_registry.json"

UCI_HOUSEHOLD_RAW_TXT = EXTERNAL_DIR / "household_power_consumption.txt"
UCI_HOUSEHOLD_1MIN_CSV_GZ = PROCESSED_DIR / "uci_household_1min.csv.gz"

# Circuit definitions match UCI Machine Learning Repository ID 235 metadata verbatim.
UCI_SUBMETERS: dict[str, dict[str, Any]] = {
    "kitchen_submeter": {
        "column": "Sub_metering_1",
        "appliance_type_code": "kitchen_submeter",
        "display_name": "Kitchen Circuit (Dishwasher / Oven / Microwave)",
        "category": "kitchen_circuit",
        "unit": "Wh/min",
        "watts_conversion": "value * 60.0",
        "on_threshold_watts": 120.0,
        "applicable_domains": ["residential"],
    },
    "laundry_submeter": {
        "column": "Sub_metering_2",
        "appliance_type_code": "laundry_submeter",
        "display_name": "Laundry & Fridge Circuit (Washer / Dryer / Fridge / Light)",
        "category": "laundry_circuit",
        "unit": "Wh/min",
        "watts_conversion": "value * 60.0",
        "on_threshold_watts": 100.0,
        "applicable_domains": ["residential"],
    },
    "hvac_water_heater": {
        "column": "Sub_metering_3",
        "appliance_type_code": "hvac_water_heater",
        "display_name": "Electric Water Heater & Air Conditioner",
        "category": "hvac_water_heating",
        "unit": "Wh/min",
        "watts_conversion": "value * 60.0",
        "on_threshold_watts": 150.0,
        "applicable_domains": ["residential"],
    },
}

BLOCKED_EXTERNAL_NILM_SOURCES: list[dict[str, Any]] = [
    {
        "dataset_id": "uk_dale",
        "dataset_name": "UK Domestic Appliance-Level Electricity (UK-DALE)",
        "source_url": "https://data.ceda.ac.uk/bdc/ukdale",
        "license": "CC BY 4.0 (requires CEDA Archive registration/login)",
        "status": "BLOCKED",
        "access_probe_result": (
            "HTTP 401 Unauthorized on README API endpoint and redirect to CEDA EDC "
            "login portal (https://data.ceda.ac.uk/edc) on archive zip endpoints."
        ),
        "scope_impact": (
            "Cross-house UK-DALE generalization and appliance-level plug labels "
            "(kettle, fridge-only, TV, desktop PC) cannot be trained or claimed."
        ),
    },
    {
        "dataset_id": "redd",
        "dataset_name": "Reference Energy Disaggregation Data Set (REDD)",
        "source_url": "http://redd.csail.mit.edu/",
        "license": "MIT REDD academic license (requires credentials / archive mirror)",
        "status": "BLOCKED",
        "access_probe_result": (
            "http://redd.csail.mit.edu/ timed out; Zenodo direct mirror returned "
            "HTTP 403 Forbidden."
        ),
        "scope_impact": (
            "Cross-house US REDD generalization cannot be trained or claimed."
        ),
    },
    {
        "dataset_id": "refit",
        "dataset_name": "REFIT: Electrical Load Measurements (Cleaned)",
        "source_url": "https://zenodo.org/records/5063428",
        "secondary_url": "https://pureportal.strath.ac.uk/en/datasets/refit-electrical-load-measurements-cleaned/",
        "license": "CC BY 4.0",
        "status": "BLOCKED",
        "access_probe_result": (
            "Strathclyde PurePortal returned HTTP 403 Forbidden; Zenodo record 5063428 metadata "
            "resolved (CC BY 4.0) but CSV archive transfers stalled at 0 bytes after TLS renegotiation "
            "(curl exit 28 Operation timed out after 45009 ms)."
        ),
        "manual_import_supported": True,
        "manual_import_instructions": (
            "Download CLEAN_House1.csv, CLEAN_House2.csv, CLEAN_House3.csv manually from "
            "https://zenodo.org/records/5063428 into data/external/refit/ and invoke nilm.refit."
        ),
        "scope_impact": "20-house UK REFIT individual-appliance cross-home evaluation awaits manual archive placement.",
    },
]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_nilm_dataset_registry(
    source_csv_gz: Path = UCI_HOUSEHOLD_1MIN_CSV_GZ,
    registry_path: Path = NILM_REGISTRY_PATH,
) -> dict[str, Any]:
    """Verify local authentic high-frequency NILM dataset(s) and write registry JSON."""
    if not source_csv_gz.exists():
        raise FileNotFoundError(
            f"High-frequency NILM dataset not found at {source_csv_gz}. Run Phase A2 preprocessing first."
        )

    df = pd.read_csv(source_csv_gz, usecols=["timestamp_utc", "Global_active_power", "Sub_metering_1", "Sub_metering_2", "Sub_metering_3"])
    valid_mask = df["Global_active_power"].notna() & df["Sub_metering_1"].notna() & df["Sub_metering_2"].notna() & df["Sub_metering_3"].notna()
    ts_min = str(df["timestamp_utc"].iloc[0])
    ts_max = str(df["timestamp_utc"].iloc[-1])

    registry: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "verified_datasets": [
            {
                "dataset_id": "uci_household_power_nilm",
                "dataset_name": "Individual Household Electric Power Consumption (UCI ID 235) — 1-Minute Submeter Stream",
                "source_url": "https://archive.ics.uci.edu/static/public/235/individual+household+electric+power+consumption.zip",
                "license": "CC BY 4.0 (UCI Machine Learning Repository)",
                "citation": (
                    "Hebrail, G., & Berard, A. (2006). Individual Household Electric Power Consumption. "
                    "UCI Machine Learning Repository. https://doi.org/10.24432/C58K54"
                ),
                "status": "VERIFIED",
                "local_processed_file": str(source_csv_gz.relative_to(PROJECT_ROOT)).replace("\\", "/"),
                "processed_sha256": _sha256_file(source_csv_gz),
                "raw_sha256": _sha256_file(UCI_HOUSEHOLD_RAW_TXT) if UCI_HOUSEHOLD_RAW_TXT.exists() else None,
                "sampling_interval_seconds": 60,
                "sampling_frequency": "1min",
                "house_count": 1,
                "total_rows": int(len(df)),
                "valid_submetered_rows": int(valid_mask.sum()),
                "missing_rows": int((~valid_mask).sum()),
                "date_range_utc": {"start": ts_min, "end": ts_max},
                "aggregate_unit": "kW (converted to W via * 1000 and Wh/min via * 1000 / 60)",
                "submeter_unit": "Wh/min (converted to mean W over interval via * 60)",
                "submeters": UCI_SUBMETERS,
                "residual_definition": "unallocated_residual_w = max(0.0, aggregate_w - (sub1_w + sub2_w + sub3_w))",
                "known_limitations": [
                    "Single residential French household (Sceaux); cross-house NILM generalization is NOT claimed.",
                    "Ground truth represents three circuit-level submeters plus unallocated residual rather than single plug-level smart plugs.",
                    "Do not apply trained residential circuit disaggregation models to industrial, commercial, or >60s hourly data.",
                ],
            }
        ],
        "blocked_datasets": BLOCKED_EXTERNAL_NILM_SOURCES,
    }

    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(json.dumps(registry, indent=2), encoding="utf-8")
    return registry


if __name__ == "__main__":
    reg = build_nilm_dataset_registry()
    ds = reg["verified_datasets"][0]
    print(
        f"NILM Registry verified: {ds['dataset_id']} | rows={ds['total_rows']} | "
        f"valid={ds['valid_submetered_rows']} | range={ds['date_range_utc']['start']}..{ds['date_range_utc']['end']}"
    )
    print("Blocked external sources:", [b["dataset_id"] for b in reg["blocked_datasets"]])
