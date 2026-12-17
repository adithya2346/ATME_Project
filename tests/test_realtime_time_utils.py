"""Tests for UTC storage, local timezones, BDG2 standard time, and DST policy."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from realtime.time_utils import (
    TimestampValidationError,
    UnsupportedDSTDayError,
    format_utc,
    latest_eligible_origin,
    parse_bdg2_naive_timestamp,
    parse_live_timestamp,
    validate_origin_and_build_targets,
)


def test_parse_live_timestamp_enforces_awareness_alignment_and_clock() -> None:
    fixed_now = lambda: datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)

    parsed = parse_live_timestamp("2026-12-17T10:00:00Z", "US/Central", now_fn=fixed_now)
    assert format_utc(parsed) == "2026-12-17T10:00:00Z"

    # Asia/Kolkata (+05:30) hourly reading aligns at :30 UTC (e.g. 04:30 UTC == 10:00 IST)
    ist = parse_live_timestamp("2026-12-17T10:00:00+05:30", "Asia/Kolkata", now_fn=fixed_now)
    assert format_utc(ist) == "2026-12-17T04:30:00Z"

    # Reject naive timestamps
    with pytest.raises(TimestampValidationError, match="explicit timezone"):
        parse_live_timestamp("2026-12-17T10:00:00", "US/Central", now_fn=fixed_now)

    # Reject sub-hourly alignment
    with pytest.raises(TimestampValidationError, match="exact hour"):
        parse_live_timestamp("2026-12-17T10:15:00Z", "US/Central", now_fn=fixed_now)

    # Reject future-dated timestamp beyond tolerance
    with pytest.raises(TimestampValidationError, match="exceeds current UTC"):
        parse_live_timestamp("2026-12-17T14:00:00Z", "US/Central", now_fn=fixed_now)


def test_bdg2_standard_time_and_dst_transition_policy() -> None:
    # BDG2 replay maps naive local standard time continuously at fixed UTC-06:00
    utc_dt = parse_bdg2_naive_timestamp("2017-11-05T01:00:00", "US/Central")
    assert format_utc(utc_dt) == "2017-11-05T07:00:00Z"

    # Live America/Chicago DST fall-back day (2026-11-01 has 25 hours) is explicitly rejected
    origin_dst_fallback = datetime(2026, 11, 1, 4, 0, 0, tzinfo=timezone.utc)  # 2026-10-31 23:00 CDT
    with pytest.raises(UnsupportedDSTDayError, match="25 hours"):
        validate_origin_and_build_targets(origin_dst_fallback, "America/Chicago", mode="live")

    # Standard December day produces exact 24 targets
    origin_ok = datetime(2017, 12, 31, 23, 0, 0)
    origin_ok_utc = parse_bdg2_naive_timestamp("2017-12-31T23:00:00", "US/Central")
    target_date, targets = validate_origin_and_build_targets(origin_ok_utc, "US/Central", mode="replay")
    assert target_date.isoformat() == "2018-01-01"
    assert len(targets) == 24
    assert format_utc(targets[0]) == "2018-01-01T06:00:00Z"

    # Eligible origin selection around 23:00 local boundary
    before_23 = parse_bdg2_naive_timestamp("2017-12-31T22:00:00", "US/Central")
    at_2305 = parse_bdg2_naive_timestamp("2017-12-31T23:05:00", "US/Central")
    assert format_utc(latest_eligible_origin(before_23, "US/Central", mode="replay")) == "2017-12-31T05:00:00Z"
    assert format_utc(latest_eligible_origin(at_2305, "US/Central", mode="replay")) == "2018-01-01T05:00:00Z"
