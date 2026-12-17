"""Shared runtime health state tracking DB startup readiness and scheduler status."""

from __future__ import annotations

import threading
from typing import Any

_LOCK = threading.Lock()
_STATE: dict[str, Any] = {
    "database_reachable": None,
    "scheduler_running": False,
    "degraded": False,
    "detail": None,
}


def set_runtime_health(
    *,
    database_reachable: bool | None,
    scheduler_running: bool,
    degraded: bool,
    detail: str | None = None,
) -> None:
    with _LOCK:
        _STATE["database_reachable"] = database_reachable
        _STATE["scheduler_running"] = bool(scheduler_running)
        _STATE["degraded"] = bool(degraded)
        _STATE["detail"] = detail


def get_runtime_health() -> dict[str, Any]:
    with _LOCK:
        return dict(_STATE)
