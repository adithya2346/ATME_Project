"""Automatic day-ahead local scheduler and missed-run catch-up controller."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from realtime.config import RealtimeConfig
from realtime.inference import InferenceError, generate_forecast_for_building
from realtime.storage import RealtimeStorage
from realtime.time_utils import (
    UnsupportedDSTDayError,
    format_utc,
    latest_eligible_origin,
    scheduled_run_time_utc,
    utc_now,
)

logger = logging.getLogger(__name__)


def evaluate_due_forecasts(
    storage: RealtimeStorage,
    config: RealtimeConfig,
    *,
    mode: str = "live",
    now_fn: Callable[[], datetime] = utc_now,
    lookback_days: int = 7,
    delay_minutes: int = 5,
    trigger_latest: str = "scheduled",
) -> list[dict[str, Any]]:
    """Run all due day-ahead 23:00-local forecast origins (including missed catch-ups) safely.

    Each scheduled origin uses transactional claim locking in SQLite (`scheduler_runs`)
    so repeated scheduler ticks or service restarts never create duplicate runs.
    """
    current_utc = now_fn()
    current_str = format_utc(current_utc)
    results: list[dict[str, Any]] = []

    for building in storage.list_buildings(enabled_only=True):
        if not building["model_applicable"] or not building["model_building_code"]:
            continue

        bid = str(building["building_id"])
        tz_name = str(building["timezone"])
        latest_origin = latest_eligible_origin(current_utc, tz_name, mode=mode)
        candidate_origins = [latest_origin - timedelta(days=offset) for offset in range(lookback_days - 1, -1, -1)]

        for origin_utc in candidate_origins:
            due_utc = scheduled_run_time_utc(origin_utc, tz_name, mode=mode, delay_minutes=delay_minutes)
            if current_utc < due_utc:
                continue

            origin_str = format_utc(origin_utc)
            # Only trigger/catch up for origins where at least one observation had arrived on/before origin.
            if storage.count_readings(building_id=bid, mode=mode, as_of_utc=origin_str) == 0:
                continue

            if not storage.claim_scheduler_run(
                building_id=bid,
                mode=mode,
                scheduled_origin_utc=origin_str,
                now_utc=current_utc,
            ):
                continue

            trigger = trigger_latest if origin_utc == latest_origin else "catchup"
            try:
                res = generate_forecast_for_building(
                    storage,
                    building_id=bid,
                    mode=mode,
                    config=config,
                    origin_utc=origin_utc,
                    trigger=trigger,
                    now_fn=now_fn,
                )
                run_id = res["run"]["run_id"]
                storage.finish_scheduler_run(
                    building_id=bid,
                    mode=mode,
                    scheduled_origin_utc=origin_str,
                    execution_status="completed",
                    run_id=run_id,
                )
                results.append(
                    {
                        "building_id": bid,
                        "origin_utc": origin_str,
                        "status": "completed",
                        "trigger": trigger,
                        "run_id": run_id,
                    }
                )
            except UnsupportedDSTDayError as exc:
                storage.finish_scheduler_run(
                    building_id=bid,
                    mode=mode,
                    scheduled_origin_utc=origin_str,
                    execution_status="skipped",
                    failure_reason=str(exc),
                )
                results.append(
                    {
                        "building_id": bid,
                        "origin_utc": origin_str,
                        "status": "skipped",
                        "trigger": trigger,
                        "reason": str(exc),
                    }
                )
            except (InferenceError, Exception) as exc:  # noqa: BLE001
                logger.warning("Scheduled forecast failed for %s at %s: %s", bid, origin_str, exc)
                storage.finish_scheduler_run(
                    building_id=bid,
                    mode=mode,
                    scheduled_origin_utc=origin_str,
                    execution_status="failed",
                    failure_reason=str(exc),
                )
                results.append(
                    {
                        "building_id": bid,
                        "origin_utc": origin_str,
                        "status": "failed",
                        "trigger": trigger,
                        "reason": str(exc),
                    }
                )

    return results


class DayAheadScheduler:
    """Lightweight daemon scheduler executing `evaluate_due_forecasts` periodically."""

    def __init__(
        self,
        storage: RealtimeStorage,
        config: RealtimeConfig,
        *,
        poll_interval_seconds: float = 60.0,
        now_fn: Callable[[], datetime] = utc_now,
    ) -> None:
        self.storage = storage
        self.config = config
        self.poll_interval_seconds = max(0.5, float(poll_interval_seconds))
        self.now_fn = now_fn
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not self.config.scheduler_enabled:
            logger.info("Automatic scheduler disabled by ENERGIX_SCHEDULER_ENABLED=false.")
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="energix-scheduler", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._thread = None

    def run_once(self) -> list[dict[str, Any]]:
        return evaluate_due_forecasts(self.storage, self.config, mode="live", now_fn=self.now_fn)

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.run_once()
            except Exception as exc:  # noqa: BLE001
                logger.exception("Scheduler loop iteration failed: %s", exc)
            self._stop_event.wait(self.poll_interval_seconds)
