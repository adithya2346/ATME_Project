"""Historical BDG2 Simulation Replay engine reusing the real-time storage & inference pipeline."""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from realtime.config import RealtimeConfig
from realtime.inference import generate_forecast_for_building
from realtime.ingestion import ingest_readings_payload
from realtime.storage import RealtimeStorage
from realtime.time_utils import BDG2_HOG_STANDARD_TZ, format_utc, parse_bdg2_naive_timestamp

logger = logging.getLogger(__name__)

CLEAN_CSV_PATH = Path("data/clean.csv")
DEFAULT_REPLAY_START = "2017-12-01"
DEFAULT_REPLAY_END = "2017-12-31"
WARMUP_DAYS = 21  # 504h >= 192h ML lag warmup + >= 7d recommendation window


class ReplayError(ValueError):
    """Raised on invalid replay date bounds or missing source data."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class ReplayController:
    """Thread-safe controller streaming BDG2 readings into isolated `mode='replay'` tables."""

    def __init__(
        self,
        storage: RealtimeStorage,
        config: RealtimeConfig,
        *,
        clean_csv_path: Path = CLEAN_CSV_PATH,
    ) -> None:
        self.storage = storage
        self.config = config
        self.clean_csv_path = Path(clean_csv_path)
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._cached_df: pd.DataFrame | None = None

    def _load_clean_bdg2(self) -> pd.DataFrame:
        if self._cached_df is None:
            if not self.clean_csv_path.exists():
                raise ReplayError(f"BDG2 dataset missing at '{self.clean_csv_path}'.", status_code=503)
            df = pd.read_csv(self.clean_csv_path)
            df["utc_dt"] = [parse_bdg2_naive_timestamp(str(ts), "US/Central") for ts in df["timestamp"]]
            df["utc_str"] = [format_utc(dt) for dt in df["utc_dt"]]
            self._cached_df = df
        return self._cached_df

    def _validate_dates(self, start_date: str | None, end_date: str | None) -> tuple[str, str]:
        s = (start_date or DEFAULT_REPLAY_START).strip()
        e = (end_date or DEFAULT_REPLAY_END).strip()
        try:
            sd = datetime.strptime(s, "%Y-%m-%d").date()
            ed = datetime.strptime(e, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ReplayError(f"Invalid replay date format (expected YYYY-MM-DD): {exc}") from exc
        if ed < sd:
            raise ReplayError("Replay end_date must be >= start_date.")
        if sd.isoformat() < "2017-12-01" or ed.isoformat() > "2017-12-31":
            raise ReplayError(
                "Replay dates before 2017-12-01 overlap the evaluation model training window "
                "(evaluation cutoff 2017-12-01T23:00:00); select dates between 2017-12-01 and 2017-12-31.",
                status_code=400,
            )
        return s, e

    def _ensure_initialized(
        self,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        speed: float | None = None,
    ) -> dict[str, Any]:
        state = self.storage.get_replay_state()
        if state is not None and state["warmup_loaded"]:
            if speed is not None and abs(float(state["speed"]) - float(speed)) > 1e-6:
                state["speed"] = float(speed)
                self.storage.upsert_replay_state(state)
            return state

        s, e = self._validate_dates(start_date, end_date)
        chosen_speed = float(speed if speed is not None else self.config.replay_speed)
        df = self._load_clean_bdg2()

        start_local_dt = datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=BDG2_HOG_STANDARD_TZ)
        end_local_dt = datetime.strptime(e, "%Y-%m-%d").replace(hour=23, tzinfo=BDG2_HOG_STANDARD_TZ)
        start_utc = start_local_dt.astimezone(parse_bdg2_naive_timestamp("2017-12-01T00:00:00").tzinfo)
        end_utc = end_local_dt.astimezone(start_utc.tzinfo)
        total_hours = int((end_utc - start_utc).total_seconds() // 3600) + 1

        warmup_start_utc = start_utc - timedelta(days=WARMUP_DAYS)
        warmup_start_str = format_utc(warmup_start_utc)
        start_str = format_utc(start_utc)

        warmup_rows = df[(df["utc_str"] >= warmup_start_str) & (df["utc_str"] < start_str)]
        raw_items = [
            {
                "building_id": str(row.building_id),
                "timestamp": str(row.utc_str),
                "kwh": float(row.kwh) if pd.notna(row.kwh) else 0.0,
                "temp_c": None if pd.isna(row.temp_c) else float(row.temp_c),
                "available_at_utc": str(row.utc_str),
                "source": "bdg2_warmup",
                "quality_flag": "ok",
            }
            for row in warmup_rows.itertuples(index=False)
            if pd.notna(row.kwh)
        ]
        batch_limit = max(1, int(self.config.max_batch_size))
        for offset in range(0, len(raw_items), batch_limit):
            ingest_readings_payload(
                self.storage,
                raw_items[offset : offset + batch_limit],
                self.config,
                mode="replay",
                allow_replay=True,
                now_fn=lambda dt=start_utc: dt,
                future_tolerance_seconds=365 * 86400,
            )

        initial_sim_utc = format_utc(start_utc - timedelta(hours=1))
        new_state = {
            "session_id": "default",
            "start_date": s,
            "end_date": e,
            "simulated_time_utc": initial_sim_utc,
            "speed": chosen_speed,
            "playback_state": "paused",
            "warmup_loaded": 1,
            "hours_replayed": 0,
            "total_hours": total_hours,
            "last_error": None,
        }
        self.storage.upsert_replay_state(new_state)
        saved = self.storage.get_replay_state()
        assert saved is not None
        return saved

    def status(self) -> dict[str, Any]:
        with self._lock:
            state = self.storage.get_replay_state()
            fc_count = self.storage.count_forecast_runs(mode="replay")
            if state is None:
                return {
                    "session_id": "default",
                    "playback_state": "idle",
                    "start_date": DEFAULT_REPLAY_START,
                    "end_date": DEFAULT_REPLAY_END,
                    "simulated_time": "2017-11-30T23:00:00Z",
                    "speed": self.config.replay_speed,
                    "warmup_loaded": False,
                    "hours_replayed": 0,
                    "total_hours": 31 * 24,
                    "progress_pct": 0.0,
                    "forecast_runs_generated": 0,
                    "last_error": None,
                }
            total = max(1, int(state["total_hours"]))
            progress = round(min(100.0, 100.0 * int(state["hours_replayed"]) / total), 2)
            return {
                "session_id": state["session_id"],
                "playback_state": state["playback_state"],
                "start_date": state["start_date"],
                "end_date": state["end_date"],
                "simulated_time": state["simulated_time_utc"],
                "speed": float(state["speed"]),
                "warmup_loaded": bool(state["warmup_loaded"]),
                "hours_replayed": int(state["hours_replayed"]),
                "total_hours": int(state["total_hours"]),
                "progress_pct": progress,
                "forecast_runs_generated": fc_count,
                "last_error": state["last_error"],
            }

    def step(
        self,
        *,
        steps: int = 1,
        start_date: str | None = None,
        end_date: str | None = None,
        speed: float | None = None,
    ) -> dict[str, Any]:
        """Advance simulation deterministically by `steps` hourly ticks."""
        if not self.config.enable_replay:
            raise ReplayError("Simulation replay is disabled by configuration.", status_code=503)
        with self._lock:
            state = self._ensure_initialized(start_date=start_date, end_date=end_date, speed=speed)
            df = self._load_clean_bdg2()

            sim_dt = datetime.fromisoformat(state["simulated_time_utc"])
            replayed = int(state["hours_replayed"])
            total = int(state["total_hours"])
            playback = str(state["playback_state"])

            if replayed >= total:
                state["playback_state"] = "completed"
                self.storage.upsert_replay_state(state)
                return self.status()

            steps_to_run = min(int(steps), total - replayed)
            buildings = [
                b["building_id"]
                for b in self.storage.list_buildings(enabled_only=True)
                if b["model_applicable"]
            ]

            for _ in range(steps_to_run):
                sim_dt = sim_dt + timedelta(hours=1)
                sim_str = format_utc(sim_dt)
                tick_rows = df[df["utc_str"] == sim_str]

                raw_tick = [
                    {
                        "building_id": str(row.building_id),
                        "timestamp": sim_str,
                        "kwh": float(row.kwh),
                        "temp_c": None if pd.isna(row.temp_c) else float(row.temp_c),
                        "available_at_utc": sim_str,
                        "source": "bdg2_replay",
                        "quality_flag": "ok",
                    }
                    for row in tick_rows.itertuples(index=False)
                    if pd.notna(row.kwh)
                ]
                if raw_tick:
                    ingest_readings_payload(
                        self.storage,
                        raw_tick,
                        self.config,
                        mode="replay",
                        allow_replay=True,
                        now_fn=lambda dt=sim_dt: dt,
                    )

                local_sim = sim_dt.astimezone(BDG2_HOG_STANDARD_TZ)
                if local_sim.hour == 23:
                    for bid in buildings:
                        if self.storage.get_run_by_origin(
                            building_id=bid, mode="replay", forecast_origin_utc=sim_str
                        ) is None:
                            generate_forecast_for_building(
                                self.storage,
                                building_id=bid,
                                mode="replay",
                                config=self.config,
                                origin_utc=sim_dt,
                                trigger="replay",
                                now_fn=lambda dt=sim_dt: dt,
                            )

                replayed += 1

            state["simulated_time_utc"] = format_utc(sim_dt)
            state["hours_replayed"] = replayed
            state["playback_state"] = "completed" if replayed >= total else (playback if playback == "running" else "paused")
            state["last_error"] = None
            self.storage.upsert_replay_state(state)
            return self.status()

    def start(
        self,
        *,
        speed: float | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, Any]:
        if not self.config.enable_replay:
            raise ReplayError("Simulation replay is disabled by configuration.", status_code=503)
        with self._lock:
            state = self._ensure_initialized(start_date=start_date, end_date=end_date, speed=speed)
            if state["playback_state"] == "completed":
                return self.status()
            state["playback_state"] = "running"
            if speed is not None:
                state["speed"] = float(speed)
            self.storage.upsert_replay_state(state)

            if self._thread is None or not self._thread.is_alive():
                self._stop_event.clear()
                self._thread = threading.Thread(target=self._run_loop, name="energix-replay", daemon=True)
                self._thread.start()
            return self.status()

    def pause(self) -> dict[str, Any]:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        with self._lock:
            state = self.storage.get_replay_state()
            if state is not None and state["playback_state"] == "running":
                state["playback_state"] = "paused"
                self.storage.upsert_replay_state(state)
        return self.status()

    def resume(self, *, speed: float | None = None) -> dict[str, Any]:
        return self.start(speed=speed)

    def reset(
        self,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        speed: float | None = None,
    ) -> dict[str, Any]:
        self.pause()
        with self._lock:
            self.storage.delete_mode_data("replay")
            if start_date is not None or end_date is not None:
                self._ensure_initialized(start_date=start_date, end_date=end_date, speed=speed)
            return self.status()

    def stop_background(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                cur = self.status()
                if cur["playback_state"] != "running":
                    break
                self.step(steps=1)
                after = self.status()
                if after["playback_state"] != "running":
                    break
                interval = max(0.02, 1.0 / max(0.1, float(after["speed"])))
                self._stop_event.wait(interval)
            except Exception as exc:  # noqa: BLE001
                logger.exception("Replay background loop failed: %s", exc)
                with self._lock:
                    state = self.storage.get_replay_state()
                    if state is not None:
                        state["playback_state"] = "paused"
                        state["last_error"] = str(exc)
                        self.storage.upsert_replay_state(state)
                break
