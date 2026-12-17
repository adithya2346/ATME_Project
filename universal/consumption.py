"""Observed interval-energy summaries; no imputation or equipment diagnosis."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np


def _normalize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized = []
    seen = set()
    for row in rows:
        try:
            ts = datetime.fromisoformat(str(row["timestamp_utc"]).replace("Z", "+00:00"))
            energy = float(row["energy_kwh"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Each reading requires a valid timestamp_utc and energy_kwh.") from exc
        if ts.tzinfo is None or not math.isfinite(energy) or energy < 0:
            raise ValueError("Readings require timezone-aware timestamps and finite non-negative kWh.")
        ts = ts.astimezone(timezone.utc)
        if ts in seen:
            raise ValueError("Duplicate reading timestamp; reconcile meters before analysis.")
        seen.add(ts)
        normalized.append({"timestamp_utc": ts.isoformat().replace("+00:00", "Z"), "energy_kwh": energy})
    return sorted(normalized, key=lambda row: row["timestamp_utc"])


def analyze_consumption(
    rows: list[dict[str, Any]], reference_rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Summarize observed energy and compare the latest interval to prior hours.

    Caller must provide authorized readings for one building and consistent
    interval durations. Reference history must precede the entire report window.
    Missing readings are never manufactured. A high percentile is not a fault.
    """
    readings = _normalize(rows)
    reference = _normalize(reference_rows or [])
    if readings and reference and reference[-1]["timestamp_utc"] >= readings[0]["timestamp_utc"]:
        raise ValueError("Reference observations must precede the reporting window without overlap.")
    severity: dict[str, Any] = {
        "level": "UNCLASSIFIED", "method": "prior_hourly_percentiles",
        "reason": "At least 168 consecutive prior hourly observations and a current observation are required.",
        "reference_count": len(reference),
    }
    times = [datetime.fromisoformat(row["timestamp_utc"].replace("Z", "+00:00")) for row in reference]
    hourly_reference = len(times) >= 168 and all(b-a == timedelta(hours=1) for a, b in zip(times, times[1:]))
    explicit_intervals = [row.get("interval_duration_seconds", 3600) for row in rows + (reference_rows or [])]
    compatible_intervals = all(interval == 3600 for interval in explicit_intervals)
    report_times = [datetime.fromisoformat(row["timestamp_utc"].replace("Z", "+00:00")) for row in readings]
    # Gaps can be shown honestly, but sub-hourly report energy is incomparable
    # to hourly percentiles without aggregation.
    compatible_report = all(b-a >= timedelta(hours=1) for a, b in zip(report_times, report_times[1:]))
    if readings and hourly_reference and compatible_intervals and compatible_report:
        q10, q90, q99 = [float(v) for v in np.percentile([r["energy_kwh"] for r in reference], [10, 90, 99])]
        current = readings[-1]["energy_kwh"]
        level = "LOW" if current < q10 else "NORMAL" if current <= q90 else "HIGH" if current <= q99 else "CRITICAL"
        severity.update({
            "level": level, "current_kwh": current,
            "expected_range_kwh": {"lower": q10, "upper": q90},
            "critical_threshold_kwh": q99,
            "reference_start": reference[0]["timestamp_utc"],
            "reference_end": reference[-1]["timestamp_utc"],
            "reason": f"Latest observed interval is {current:g} kWh; prior hourly 10th–90th percentile range is {q10:g}–{q90:g} kWh. High usage is not a verified equipment fault.",
        })
    total = math.fsum(row["energy_kwh"] for row in readings)
    if not math.isfinite(total):
        raise ValueError("Total energy exceeds the supported numeric range.")
    return {
        "count": len(readings), "total_kwh": total,
        "average_interval_kwh": total / len(readings) if readings else None,
        "peak_interval": max(readings, key=lambda row: row["energy_kwh"]) if readings else None,
        "readings": readings, "severity": severity,
    }
