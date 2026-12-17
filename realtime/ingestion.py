"""Validated JSON and CSV meter reading ingestion for Live and Replay modes."""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Callable
from datetime import datetime

from pydantic import ValidationError

from realtime.config import RealtimeConfig
from realtime.security import sanitize_identifier, strip_control_chars
from realtime.storage import ReadingWriteItem, RealtimeStorage
from realtime import time_utils
from realtime.time_utils import (
    DEFAULT_FUTURE_TOLERANCE_SECONDS,
    TimestampValidationError,
    format_utc,
    parse_live_timestamp,
)


class IngestionError(ValueError):
    """Raised when an ingestion payload fails validation or building lookup."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _validate_finite(value: float | None, name: str, *, allow_none: bool = False, min_val: float | None = None, max_val: float | None = None) -> float | None:
    if value is None:
        if allow_none:
            return None
        raise IngestionError(f"Field '{name}' cannot be null.")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise IngestionError(f"Field '{name}' must be numeric.")
    num = float(value)
    if not math.isfinite(num):
        raise IngestionError(f"Field '{name}' must be finite.")
    if min_val is not None and num < min_val:
        raise IngestionError(f"Field '{name}' ({num}) must be >= {min_val}.")
    if max_val is not None and num > max_val:
        raise IngestionError(f"Field '{name}' ({num}) must be <= {max_val}.")
    return num


def ingest_readings_payload(
    storage: RealtimeStorage,
    raw_readings: list[dict[str, object]],
    config: RealtimeConfig,
    *,
    mode: str = "live",
    allow_replay: bool = False,
    now_fn: Callable[[], datetime] | None = None,
    future_tolerance_seconds: int = DEFAULT_FUTURE_TOLERANCE_SECONDS,
) -> dict[str, object]:
    """Validate and atomically ingest a batch of hourly readings.

    All rows are validated in memory before any write occurs so invalid batches
    never leave partially committed state. In live mode, server assigns `received_at_utc`
    and `available_at_utc` so clients cannot backdate availability. ReplayController may
    call with `mode='replay', allow_replay=True` so historical replay rows still pass full validation.
    """
    if mode != "live" and not (allow_replay and mode == "replay"):
        raise IngestionError(f"Public ingestion supports mode='live' only (got '{mode}').")
    if mode == "live" and not config.enable_live_ingestion:
        raise IngestionError("Live ingestion is disabled by configuration.", status_code=503)
    if mode == "replay" and not config.enable_replay:
        raise IngestionError("Simulation replay is disabled by configuration.", status_code=503)
    if not raw_readings:
        raise IngestionError("Request must include at least one reading.")
    if len(raw_readings) > config.max_batch_size:
        raise IngestionError(
            f"Batch size {len(raw_readings)} exceeds maximum allowed {config.max_batch_size}.",
            status_code=413,
        )

    buildings_map = {b["building_id"]: b for b in storage.list_buildings(enabled_only=True)}
    received_utc = (now_fn or time_utils.utc_now)()
    received_str = format_utc(received_utc)

    write_items: list[ReadingWriteItem] = []
    touched_buildings: list[str] = []
    seen_buildings: set[str] = set()
    warnings: list[str] = []

    for idx, row in enumerate(raw_readings):
        if not isinstance(row, dict):
            raise IngestionError(f"Row {idx}: expected JSON object.")
        raw_bid = row.get("building_id")
        if not isinstance(raw_bid, str):
            raise IngestionError(f"Row {idx}: missing or invalid building_id.")
        try:
            building_id = sanitize_identifier(raw_bid, "building_id")
        except ValueError as exc:
            raise IngestionError(f"Row {idx}: {exc}") from exc

        building = buildings_map.get(building_id)
        if building is None:
            raise IngestionError(
                f"Row {idx}: building '{building_id}' is not registered or is disabled.",
                status_code=404,
            )

        raw_ts = row.get("timestamp")
        if not isinstance(raw_ts, str):
            raise IngestionError(f"Row {idx}: timestamp must be a timezone-aware ISO-8601 string.")
        try:
            ts_utc = parse_live_timestamp(
                raw_ts,
                building["timezone"],
                now_fn=lambda: received_utc,
                future_tolerance_seconds=future_tolerance_seconds,
            )
        except TimestampValidationError as exc:
            raise IngestionError(f"Row {idx}: {exc}") from exc

        try:
            kwh = _validate_finite(row.get("kwh"), "kwh", min_val=0.0, max_val=1_000_000.0)  # type: ignore[arg-type]
        except IngestionError as exc:
            raise IngestionError(f"Row {idx}: {exc}") from exc
        assert kwh is not None

        raw_temp = row.get("temp_c")
        if isinstance(raw_temp, str) and not raw_temp.strip():
            raw_temp = None
        try:
            temp_c = _validate_finite(raw_temp, "temp_c", allow_none=True, min_val=-60.0, max_val=65.0)  # type: ignore[arg-type]
        except IngestionError as exc:
            raise IngestionError(f"Row {idx}: {exc}") from exc

        source_raw = str(row.get("source") or "meter_api")
        quality_raw = str(row.get("quality_flag") or "ok")
        source = strip_control_chars(source_raw)[:64] or "meter_api"
        quality_flag = strip_control_chars(quality_raw)[:32] or "ok"

        if source.lower() in {"synthetic", "test", "simulated"} and "test" not in quality_flag.lower():
            warnings.append(f"Row {idx}: test/synthetic source '{source}' accepted and explicitly labelled.")

        raw_avail = row.get("available_at_utc") if (allow_replay and mode == "replay") else None
        avail_str = str(raw_avail) if isinstance(raw_avail, str) and raw_avail.strip() else received_str
        write_items.append(
            ReadingWriteItem(
                building_id=building_id,
                mode=mode,
                timestamp_utc=format_utc(ts_utc),
                kwh=kwh,
                temp_c=temp_c,
                received_at_utc=avail_str,
                available_at_utc=avail_str,
                source=source,
                quality_flag=quality_flag,
            )
        )
        if building_id not in seen_buildings:
            seen_buildings.add(building_id)
            touched_buildings.append(building_id)

    counts = storage.ingest_readings(write_items)
    return {
        "mode": mode,
        "received": len(write_items),
        "inserted": counts["inserted"],
        "updated": counts["updated"],
        "duplicates": counts["duplicates"],
        "rejected": 0,
        "buildings": touched_buildings,
        "warnings": sorted(set(warnings)),
    }


def ingest_csv_payload(
    storage: RealtimeStorage,
    csv_bytes: bytes,
    config: RealtimeConfig,
    *,
    building_id_override: str | None = None,
    default_source: str = "csv_upload",
    now_fn: Callable[[], datetime] | None = None,
) -> dict[str, object]:
    """Safely parse UTF-8 CSV bytes via stdlib csv.DictReader and ingest atomically."""
    if not config.enable_live_ingestion:
        raise IngestionError("Live ingestion is disabled by configuration.", status_code=503)
    if len(csv_bytes) > config.max_request_bytes:
        raise IngestionError(
            f"CSV payload ({len(csv_bytes)} bytes) exceeds max_request_bytes ({config.max_request_bytes}).",
            status_code=413,
        )
    try:
        text = csv_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise IngestionError(f"CSV payload must be valid UTF-8: {exc}") from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise IngestionError("CSV payload has no header row.")
    normalized_headers = {h.strip(): h for h in reader.fieldnames if h is not None}
    required_cols = {"timestamp", "kwh"}
    if not building_id_override:
        required_cols.add("building_id")
    missing = sorted(col for col in required_cols if col not in normalized_headers)
    if missing:
        raise IngestionError(f"CSV missing required columns: {', '.join(missing)}.")

    records: list[dict[str, object]] = []
    for idx, raw_row in enumerate(reader):
        if len(records) >= config.max_batch_size:
            raise IngestionError(
                f"CSV row count exceeds maximum allowed batch size ({config.max_batch_size}).",
                status_code=413,
            )
        # Skip completely empty trailing lines.
        if all((v is None or not str(v).strip()) for v in raw_row.values()):
            continue
        clean_row = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in raw_row.items() if k is not None}
        bid = building_id_override.strip() if building_id_override else clean_row.get("building_id")
        try:
            kwh_val = float(clean_row["kwh"])
        except (KeyError, TypeError, ValueError) as exc:
            raise IngestionError(f"CSV row {idx + 1}: invalid kwh value '{clean_row.get('kwh')}'.") from exc

        temp_val: float | None = None
        raw_temp = clean_row.get("temp_c")
        if raw_temp is not None and str(raw_temp) != "":
            try:
                temp_val = float(raw_temp)
            except ValueError as exc:
                raise IngestionError(f"CSV row {idx + 1}: invalid temp_c value '{raw_temp}'.") from exc

        records.append(
            {
                "building_id": bid,
                "timestamp": clean_row.get("timestamp"),
                "kwh": kwh_val,
                "temp_c": temp_val,
                "source": clean_row.get("source") or default_source,
                "quality_flag": clean_row.get("quality_flag") or "ok",
            }
        )

    if not records:
        raise IngestionError("CSV payload contains no data rows.")

    try:
        return ingest_readings_payload(storage, records, config, mode="live", now_fn=now_fn)
    except ValidationError as exc:
        raise IngestionError(f"CSV validation failed: {exc}") from exc
