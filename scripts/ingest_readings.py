"""CLI helper to submit CSV or explicitly labelled test meter readings to ENERGIX AI."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests


def _generate_synthetic_test_readings(building_id: str, hours: int, anchor_utc: datetime) -> list[dict[str, object]]:
    """Build explicitly labelled synthetic test readings ending at anchor_utc (not real meter data)."""
    start = anchor_utc.replace(minute=0, second=0, microsecond=0) - timedelta(hours=hours - 1)
    rows = []
    for i in range(hours):
        ts = start + timedelta(hours=i)
        base = 420.0 + 90.0 * (1 if 8 <= ts.hour <= 18 else 0) + (i % 7) * 3.5
        rows.append(
            {
                "building_id": building_id,
                "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "kwh": round(base, 2),
                "temp_c": round(12.0 + (i % 12) * 0.4, 2),
                "source": "synthetic_cli_test",
                "quality_flag": "test_data",
            }
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest meter readings or synthetic test feed into ENERGIX AI.")
    parser.add_argument("--api-url", default=os.getenv("ENERGIX_API_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--api-key", default=os.getenv("ENERGIX_API_KEY", ""))
    parser.add_argument("--csv", type=Path, help="Optional CSV file path to upload via POST /readings/csv.")
    parser.add_argument("--building-id", default="Hog_education_Casandra")
    parser.add_argument("--hours", type=int, default=240, help="Synthetic test hours if --csv is omitted.")
    parser.add_argument("--trigger-forecast", action="store_true")
    args = parser.parse_args()

    base = args.api_url.rstrip("/")
    headers: dict[str, str] = {}
    if args.api_key:
        headers["X-API-Key"] = args.api_key

    if args.csv is not None:
        raw = args.csv.read_bytes()
        resp = requests.post(
            f"{base}/readings/csv",
            params={"building_id": args.building_id},
            data=raw,
            headers={**headers, "Content-Type": "text/csv"},
            timeout=30,
        )
    else:
        print(f"NOTE: Generating {args.hours}h of explicitly labelled synthetic test data (not physical meter data).")
        payload = _generate_synthetic_test_readings(args.building_id, args.hours, datetime.now(timezone.utc))
        resp = requests.post(
            f"{base}/readings",
            json={"readings": payload},
            headers={**headers, "Content-Type": "application/json"},
            timeout=30,
        )

    resp.raise_for_status()
    print("Ingest:", resp.json())

    if args.trigger_forecast:
        fc = requests.post(
            f"{base}/forecast/run",
            json={"building_id": args.building_id, "mode": "live"},
            headers={**headers, "Content-Type": "application/json"},
            timeout=30,
        )
        fc.raise_for_status()
        print("Forecast run:", fc.json())
    return 0


if __name__ == "__main__":
    sys.exit(main())
