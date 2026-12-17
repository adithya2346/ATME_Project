"""Explicit UTC, building-local, BDG2 standard-time, and DST-safe timestamp helpers."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# BDG2 cleaned electricity dataset uses contiguous naive local standard time (DST ignored).
# For site 'Hog' (US/Central standard time), that corresponds to fixed UTC-06:00.
BDG2_HOG_STANDARD_TZ = timezone(timedelta(hours=-6), name="BDG2-CST")
UTC = timezone.utc

DEFAULT_FUTURE_TOLERANCE_SECONDS = 300


class TimestampValidationError(ValueError):
    """Raised when an input timestamp fails parsing, awareness, alignment, or clock checks."""


class UnsupportedDSTDayError(ValueError):
    """Raised when a DST transition produces a non-24-hour local calendar day."""


def utc_now() -> datetime:
    """Return current UTC datetime."""
    return datetime.now(UTC)


def format_utc(dt: datetime) -> str:
    """Serialize any aware datetime as canonical sorted ISO-8601 UTC ending in Z."""
    if dt.tzinfo is None:
        raise TimestampValidationError("Cannot format naive datetime as UTC.")
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def format_local(dt_utc: datetime, tz: tzinfo) -> str:
    """Convert an aware datetime to building-local ISO-8601 string with offset."""
    if dt_utc.tzinfo is None:
        raise TimestampValidationError("Cannot format naive datetime as local time.")
    return dt_utc.astimezone(tz).isoformat(timespec="seconds")


def resolve_timezone(tz_name: str, *, mode: str = "live") -> tzinfo:
    """Resolve building timezone respecting BDG2 standard-time semantics in replay mode."""
    normalized = tz_name.strip()
    if mode == "replay" and normalized in {"US/Central", "America/Chicago", "BDG2-CST", "Etc/GMT+6"}:
        return BDG2_HOG_STANDARD_TZ
    if normalized == "BDG2-CST":
        return BDG2_HOG_STANDARD_TZ
    try:
        return ZoneInfo(normalized)
    except ZoneInfoNotFoundError as exc:
        raise TimestampValidationError(f"Unknown IANA timezone '{tz_name}'.") from exc


def parse_live_timestamp(
    raw: str,
    building_tz: str,
    *,
    now_fn: Callable[[], datetime] = utc_now,
    future_tolerance_seconds: int = DEFAULT_FUTURE_TOLERANCE_SECONDS,
) -> datetime:
    """Parse and validate a live meter timestamp (aware ISO-8601, local-hour aligned, not future-dated)."""
    if not isinstance(raw, str) or not raw.strip():
        raise TimestampValidationError("Timestamp must be a non-empty ISO-8601 string.")
    text = raw.strip()
    # Accept both Z and +00:00 via Python 3.11 fromisoformat, but require explicit offset.
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise TimestampValidationError(f"Invalid ISO-8601 timestamp '{raw}': {exc}") from exc

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise TimestampValidationError(
            f"Timestamp '{raw}' must include an explicit timezone offset (e.g. 'Z', '+05:30', or '-06:00')."
        )

    tz = resolve_timezone(building_tz, mode="live")
    as_local = parsed.astimezone(tz)
    if as_local.minute != 0 or as_local.second != 0 or as_local.microsecond != 0:
        raise TimestampValidationError(
            f"Timestamp '{raw}' must align to an exact hour in timezone '{building_tz}' (got {as_local.isoformat()})."
        )

    as_utc = parsed.astimezone(UTC)
    current_utc = now_fn().astimezone(UTC)
    if as_utc > current_utc + timedelta(seconds=future_tolerance_seconds):
        raise TimestampValidationError(
            f"Timestamp '{format_utc(as_utc)}' exceeds current UTC time '{format_utc(current_utc)}' "
            f"beyond tolerance ({future_tolerance_seconds}s)."
        )
    return as_utc


def parse_utc_iso(raw: str) -> datetime:
    """Parse a stored canonical UTC timestamp."""
    if not isinstance(raw, str) or not raw.strip():
        raise TimestampValidationError("UTC timestamp string cannot be empty.")
    try:
        parsed = datetime.fromisoformat(raw.strip())
    except ValueError as exc:
        raise TimestampValidationError(f"Invalid UTC timestamp '{raw}': {exc}") from exc
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def parse_bdg2_naive_timestamp(raw: str, building_tz: str = "US/Central") -> datetime:
    """Interpret a naive BDG2 timestamp as contiguous local standard time and return UTC."""
    text = raw.strip()
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise TimestampValidationError(f"Invalid BDG2 timestamp '{raw}': {exc}") from exc
    std_tz = resolve_timezone(building_tz, mode="replay")
    if parsed.tzinfo is None:
        local_dt = parsed.replace(tzinfo=std_tz)
    else:
        local_dt = parsed.astimezone(std_tz)
    return local_dt.astimezone(UTC)


def latest_eligible_origin(reference_utc: datetime, tz_name: str, *, mode: str = "live") -> datetime:
    """Return the latest 23:00 building-local forecast origin <= reference_utc, returned in UTC.

    Daily day-ahead forecast batches are issued at 23:00 local time covering the next local date.
    If local time is >= 23:00 on day D, origin is D 23:00. Otherwise origin is (D - 1 day) 23:00.
    """
    tz = resolve_timezone(tz_name, mode=mode)
    local_ref = reference_utc.astimezone(tz)
    candidate_date = local_ref.date() if local_ref.hour >= 23 else local_ref.date() - timedelta(days=1)
    origin_local = datetime(candidate_date.year, candidate_date.month, candidate_date.day, 23, 0, 0, tzinfo=tz)
    return origin_local.astimezone(UTC)


def validate_origin_and_build_targets(
    origin_utc: datetime,
    tz_name: str,
    *,
    mode: str = "live",
) -> tuple[date, list[datetime]]:
    """Verify origin is 23:00 local and build the exact 24 hourly UTC targets for the next local day.

    Raises:
        TimestampValidationError: if origin is not 23:00 local in the configured timezone.
        UnsupportedDSTDayError: if a DST spring-forward or fall-back makes next local day != 24 hours.
    """
    tz = resolve_timezone(tz_name, mode=mode)
    origin_local = origin_utc.astimezone(tz)
    if origin_local.hour != 23 or origin_local.minute != 0 or origin_local.second != 0:
        raise TimestampValidationError(
            f"Forecast origin '{origin_local.isoformat()}' must be 23:00:00 in timezone '{tz_name}'."
        )

    target_date = origin_local.date() + timedelta(days=1)
    day_start_local = datetime(target_date.year, target_date.month, target_date.day, 0, 0, 0, tzinfo=tz)
    next_day_local = day_start_local + timedelta(days=1)
    span_hours = (next_day_local.astimezone(UTC) - day_start_local.astimezone(UTC)).total_seconds() / 3600.0
    if abs(span_hours - 24.0) > 1e-9:
        raise UnsupportedDSTDayError(
            f"Target local day {target_date.isoformat()} in timezone '{tz_name}' spans {span_hours:g} hours "
            "due to a DST transition; the 24-hour day-ahead model explicitly rejects non-24-hour DST days."
        )

    start_utc = day_start_local.astimezone(UTC)
    expected_first = origin_utc.astimezone(UTC) + timedelta(hours=1)
    if start_utc != expected_first:
        raise UnsupportedDSTDayError(
            f"Target day start '{format_utc(start_utc)}' is not 1 hour after origin '{format_utc(origin_utc)}' "
            f"in timezone '{tz_name}'."
        )

    targets = [start_utc + timedelta(hours=h) for h in range(24)]
    return target_date, targets


def scheduled_run_time_utc(origin_utc: datetime, tz_name: str, *, mode: str = "live", delay_minutes: int = 5) -> datetime:
    """Return scheduled wall-clock trigger time (origin + 5 minutes, ~23:05 local)."""
    tz = resolve_timezone(tz_name, mode=mode)
    _ = origin_utc.astimezone(tz)
    return origin_utc.astimezone(UTC) + timedelta(minutes=delay_minutes)
