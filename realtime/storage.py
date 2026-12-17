"""SQLite persistence layer with WAL mode, foreign keys, revisions, and strict mode isolation."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from realtime.time_utils import format_utc, parse_utc_iso, utc_now

SCHEMA_VERSION = 1

DEFAULT_BUILDINGS: tuple[dict[str, Any], ...] = (
    {
        "building_id": "Hog_education_Casandra",
        "display_name": "Hog Education — Casandra",
        "timezone": "US/Central",
        "model_building_code": "Hog_education_Casandra",
        "model_applicable": 1,
        "proxy_source": None,
        "enabled": 1,
    },
    {
        "building_id": "Hog_education_Donnie",
        "display_name": "Hog Education — Donnie",
        "timezone": "US/Central",
        "model_building_code": "Hog_education_Donnie",
        "model_applicable": 1,
        "proxy_source": None,
        "enabled": 1,
    },
    {
        "building_id": "Hog_education_Jewel",
        "display_name": "Hog Education — Jewel",
        "timezone": "US/Central",
        "model_building_code": "Hog_education_Jewel",
        "model_applicable": 1,
        "proxy_source": None,
        "enabled": 1,
    },
)


@dataclass(frozen=True)
class ReadingWriteItem:
    """Validated reading record ready for idempotent persistence."""

    building_id: str
    mode: str
    timestamp_utc: str
    kwh: float
    temp_c: float | None
    received_at_utc: str
    available_at_utc: str
    source: str
    quality_flag: str


class RealtimeStorage:
    """Thread-safe SQLite repository separating live, replay, and historical artifacts."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    @contextmanager
    def _connect(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=30.0,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout = 10000;")
            conn.execute("PRAGMA foreign_keys = ON;")
            if write:
                conn.execute("PRAGMA synchronous = NORMAL;")
                conn.execute("BEGIN IMMEDIATE;")
            yield conn
            if write and conn.in_transaction:
                conn.execute("COMMIT;")
        except Exception:
            if write and conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        """Create schema, indexes, schema version entry, and default trained buildings."""
        with self._connect(write=False) as conn:
            conn.execute("PRAGMA journal_mode = WAL;")
        with self._connect(write=True) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS schema_meta (
                    version INTEGER PRIMARY KEY,
                    applied_at_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS buildings (
                    building_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    timezone TEXT NOT NULL,
                    model_building_code TEXT,
                    model_applicable INTEGER NOT NULL CHECK(model_applicable IN (0, 1)),
                    proxy_source TEXT,
                    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0, 1)),
                    created_at_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS readings (
                    reading_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    building_id TEXT NOT NULL REFERENCES buildings(building_id) ON DELETE RESTRICT,
                    mode TEXT NOT NULL CHECK(mode IN ('replay', 'live')),
                    timestamp_utc TEXT NOT NULL,
                    kwh REAL NOT NULL CHECK(kwh >= 0.0),
                    temp_c REAL,
                    received_at_utc TEXT NOT NULL,
                    available_at_utc TEXT NOT NULL,
                    source TEXT NOT NULL,
                    quality_flag TEXT NOT NULL,
                    revision INTEGER NOT NULL DEFAULT 1 CHECK(revision >= 1),
                    is_latest INTEGER NOT NULL DEFAULT 1 CHECK(is_latest IN (0, 1)),
                    UNIQUE(building_id, mode, timestamp_utc, revision)
                );

                CREATE UNIQUE INDEX IF NOT EXISTS idx_readings_latest
                    ON readings(building_id, mode, timestamp_utc)
                    WHERE is_latest = 1;

                CREATE INDEX IF NOT EXISTS idx_readings_availability
                    ON readings(building_id, mode, available_at_utc, timestamp_utc);

                CREATE TABLE IF NOT EXISTS forecast_runs (
                    run_id TEXT PRIMARY KEY,
                    building_id TEXT NOT NULL REFERENCES buildings(building_id) ON DELETE RESTRICT,
                    mode TEXT NOT NULL CHECK(mode IN ('replay', 'live')),
                    version INTEGER NOT NULL CHECK(version >= 1),
                    forecast_origin_utc TEXT NOT NULL,
                    forecast_origin_local TEXT NOT NULL,
                    target_date_local TEXT NOT NULL,
                    generated_at_utc TEXT NOT NULL,
                    data_as_of_utc TEXT,
                    model_artifact TEXT NOT NULL,
                    model_training_cutoff TEXT NOT NULL,
                    input_fingerprint TEXT NOT NULL,
                    history_hours INTEGER NOT NULL CHECK(history_hours >= 0),
                    degraded INTEGER NOT NULL DEFAULT 0 CHECK(degraded IN (0, 1)),
                    status TEXT NOT NULL CHECK(status IN ('completed', 'degraded', 'failed')),
                    trigger TEXT NOT NULL CHECK(trigger IN ('manual', 'scheduled', 'catchup', 'replay')),
                    notes TEXT,
                    UNIQUE(building_id, mode, forecast_origin_utc, version)
                );

                CREATE INDEX IF NOT EXISTS idx_forecast_runs_latest
                    ON forecast_runs(building_id, mode, generated_at_utc DESC);

                CREATE TABLE IF NOT EXISTS forecast_points (
                    run_id TEXT NOT NULL REFERENCES forecast_runs(run_id) ON DELETE CASCADE,
                    target_timestamp_utc TEXT NOT NULL,
                    target_timestamp_local TEXT NOT NULL,
                    predicted_kwh REAL NOT NULL CHECK(predicted_kwh >= 0.0),
                    method TEXT NOT NULL,
                    clipped INTEGER NOT NULL DEFAULT 0 CHECK(clipped IN (0, 1)),
                    baseline_kwh REAL,
                    PRIMARY KEY (run_id, target_timestamp_utc)
                );

                CREATE INDEX IF NOT EXISTS idx_forecast_points_ts
                    ON forecast_points(target_timestamp_utc);

                CREATE TABLE IF NOT EXISTS scheduler_runs (
                    building_id TEXT NOT NULL REFERENCES buildings(building_id) ON DELETE RESTRICT,
                    mode TEXT NOT NULL CHECK(mode IN ('replay', 'live')),
                    scheduled_origin_utc TEXT NOT NULL,
                    execution_status TEXT NOT NULL CHECK(execution_status IN ('claimed', 'completed', 'skipped', 'failed')),
                    attempt_count INTEGER NOT NULL DEFAULT 1,
                    last_execution_utc TEXT NOT NULL,
                    run_id TEXT,
                    failure_reason TEXT,
                    PRIMARY KEY (building_id, mode, scheduled_origin_utc)
                );

                CREATE TABLE IF NOT EXISTS replay_state (
                    session_id TEXT PRIMARY KEY,
                    start_date TEXT NOT NULL,
                    end_date TEXT NOT NULL,
                    simulated_time_utc TEXT NOT NULL,
                    speed REAL NOT NULL CHECK(speed > 0),
                    playback_state TEXT NOT NULL CHECK(playback_state IN ('idle', 'running', 'paused', 'completed')),
                    warmup_loaded INTEGER NOT NULL DEFAULT 0 CHECK(warmup_loaded IN (0, 1)),
                    hours_replayed INTEGER NOT NULL DEFAULT 0,
                    total_hours INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            now_str = format_utc(utc_now())
            conn.execute(
                "INSERT OR IGNORE INTO schema_meta (version, applied_at_utc) VALUES (?, ?);",
                (SCHEMA_VERSION, now_str),
            )
            for item in DEFAULT_BUILDINGS:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO buildings (
                        building_id, display_name, timezone, model_building_code,
                        model_applicable, proxy_source, enabled, created_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        item["building_id"],
                        item["display_name"],
                        item["timezone"],
                        item["model_building_code"],
                        item["model_applicable"],
                        item["proxy_source"],
                        item["enabled"],
                        now_str,
                    ),
                )

    def schema_version(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT MAX(version) AS version FROM schema_meta;").fetchone()
        return int(row["version"]) if row and row["version"] is not None else 0

    def health_check(self) -> bool:
        try:
            with self._connect() as conn:
                conn.execute("SELECT 1;").fetchone()
            return True
        except sqlite3.Error:
            return False

    # ------------------------------------------------------------------
    # Buildings Registry
    # ------------------------------------------------------------------
    def list_buildings(self, *, enabled_only: bool = True) -> list[dict[str, Any]]:
        query = "SELECT * FROM buildings"
        if enabled_only:
            query += " WHERE enabled = 1"
        query += " ORDER BY building_id ASC;"
        with self._connect() as conn:
            rows = conn.execute(query).fetchall()
        return [dict(r) for r in rows]

    def get_building(self, building_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM buildings WHERE building_id = ?;",
                (building_id,),
            ).fetchone()
        return dict(row) if row else None

    def upsert_building(
        self,
        *,
        building_id: str,
        display_name: str,
        timezone: str,
        model_building_code: str | None = None,
        model_applicable: bool = False,
        proxy_source: str | None = None,
        enabled: bool = True,
    ) -> dict[str, Any]:
        now_str = format_utc(utc_now())
        with self._connect(write=True) as conn:
            conn.execute(
                """
                INSERT INTO buildings (
                    building_id, display_name, timezone, model_building_code,
                    model_applicable, proxy_source, enabled, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(building_id) DO UPDATE SET
                    display_name = excluded.display_name,
                    timezone = excluded.timezone,
                    model_building_code = excluded.model_building_code,
                    model_applicable = excluded.model_applicable,
                    proxy_source = excluded.proxy_source,
                    enabled = excluded.enabled;
                """,
                (
                    building_id,
                    display_name,
                    timezone,
                    model_building_code,
                    1 if model_applicable else 0,
                    proxy_source,
                    1 if enabled else 0,
                    now_str,
                ),
            )
        record = self.get_building(building_id)
        assert record is not None
        return record

    # ------------------------------------------------------------------
    # Readings Ingestion & Retrieval (Revision-aware, Mode-isolated)
    # ------------------------------------------------------------------
    def ingest_readings(self, items: list[ReadingWriteItem]) -> dict[str, int]:
        """Insert/update readings idempotently inside one transaction preserving revisions."""
        inserted = 0
        updated = 0
        duplicates = 0
        if not items:
            return {"inserted": 0, "updated": 0, "duplicates": 0}

        with self._connect(write=True) as conn:
            for item in items:
                existing = conn.execute(
                    """
                    SELECT reading_id, kwh, temp_c, source, quality_flag, revision
                    FROM readings
                    WHERE building_id = ? AND mode = ? AND timestamp_utc = ? AND is_latest = 1;
                    """,
                    (item.building_id, item.mode, item.timestamp_utc),
                ).fetchone()

                if existing is None:
                    conn.execute(
                        """
                        INSERT INTO readings (
                            building_id, mode, timestamp_utc, kwh, temp_c,
                            received_at_utc, available_at_utc, source, quality_flag,
                            revision, is_latest
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1);
                        """,
                        (
                            item.building_id,
                            item.mode,
                            item.timestamp_utc,
                            float(item.kwh),
                            None if item.temp_c is None else float(item.temp_c),
                            item.received_at_utc,
                            item.available_at_utc,
                            item.source,
                            item.quality_flag,
                        ),
                    )
                    inserted += 1
                    continue

                same_kwh = abs(float(existing["kwh"]) - float(item.kwh)) <= 1e-9
                old_temp = existing["temp_c"]
                new_temp = item.temp_c
                same_temp = (
                    (old_temp is None and new_temp is None)
                    or (old_temp is not None and new_temp is not None and abs(float(old_temp) - float(new_temp)) <= 1e-9)
                )
                same_meta = existing["source"] == item.source and existing["quality_flag"] == item.quality_flag
                if same_kwh and same_temp and same_meta:
                    duplicates += 1
                    continue

                next_rev = int(existing["revision"]) + 1
                conn.execute(
                    "UPDATE readings SET is_latest = 0 WHERE reading_id = ?;",
                    (existing["reading_id"],),
                )
                conn.execute(
                    """
                    INSERT INTO readings (
                        building_id, mode, timestamp_utc, kwh, temp_c,
                        received_at_utc, available_at_utc, source, quality_flag,
                        revision, is_latest
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1);
                    """,
                    (
                        item.building_id,
                        item.mode,
                        item.timestamp_utc,
                        float(item.kwh),
                        None if item.temp_c is None else float(item.temp_c),
                        item.received_at_utc,
                        item.available_at_utc,
                        item.source,
                        item.quality_flag,
                        next_rev,
                    ),
                )
                updated += 1

        return {"inserted": inserted, "updated": updated, "duplicates": duplicates}

    def get_readings_as_of(
        self,
        *,
        building_id: str,
        mode: str,
        as_of_utc: str | None = None,
        since_utc: str | None = None,
        until_utc: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch latest revision per timestamp known at or before `as_of_utc`."""
        clauses = ["building_id = ?", "mode = ?"]
        params: list[Any] = [building_id, mode]

        if as_of_utc is not None:
            # Reconstruct exact knowledge available at forecast origin using historical revisions.
            clauses.append("available_at_utc <= ?")
            params.append(as_of_utc)
            if since_utc is not None:
                clauses.append("timestamp_utc >= ?")
                params.append(since_utc)
            if until_utc is not None:
                clauses.append("timestamp_utc <= ?")
                params.append(until_utc)
            where_sql = " AND ".join(clauses)
            sql = f"""
                SELECT r.*
                FROM readings r
                INNER JOIN (
                    SELECT timestamp_utc, MAX(revision) AS max_rev
                    FROM readings
                    WHERE {where_sql}
                    GROUP BY timestamp_utc
                ) latest
                ON r.building_id = ? AND r.mode = ? AND r.timestamp_utc = latest.timestamp_utc AND r.revision = latest.max_rev
                ORDER BY r.timestamp_utc ASC
            """
            params_all = params + [building_id, mode]
            if limit is not None:
                sql = f"SELECT * FROM ({sql}) ORDER BY timestamp_utc DESC LIMIT ?"
                params_all.append(int(limit))
                with self._connect() as conn:
                    rows = conn.execute(sql, params_all).fetchall()
                return [dict(r) for r in reversed(rows)]
            with self._connect() as conn:
                rows = conn.execute(sql + ";", params_all).fetchall()
            return [dict(r) for r in rows]

        clauses.append("is_latest = 1")
        if since_utc is not None:
            clauses.append("timestamp_utc >= ?")
            params.append(since_utc)
        if until_utc is not None:
            clauses.append("timestamp_utc <= ?")
            params.append(until_utc)
        where_sql = " AND ".join(clauses)
        if limit is not None:
            sql = f"SELECT * FROM readings WHERE {where_sql} ORDER BY timestamp_utc DESC LIMIT ?;"
            params.append(int(limit))
            with self._connect() as conn:
                rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in reversed(rows)]
        with self._connect() as conn:
            rows = conn.execute(f"SELECT * FROM readings WHERE {where_sql} ORDER BY timestamp_utc ASC;", params).fetchall()
        return [dict(r) for r in rows]

    def get_latest_reading(self, *, building_id: str, mode: str, as_of_utc: str | None = None) -> dict[str, Any] | None:
        rows = self.get_readings_as_of(building_id=building_id, mode=mode, as_of_utc=as_of_utc, limit=1)
        return rows[-1] if rows else None

    def count_readings(self, *, building_id: str, mode: str, as_of_utc: str | None = None) -> int:
        if as_of_utc is not None:
            sql = """
                SELECT COUNT(DISTINCT timestamp_utc) AS cnt
                FROM readings
                WHERE building_id = ? AND mode = ? AND available_at_utc <= ?;
            """
            params = (building_id, mode, as_of_utc)
        else:
            sql = "SELECT COUNT(*) AS cnt FROM readings WHERE building_id = ? AND mode = ? AND is_latest = 1;"
            params = (building_id, mode)
        with self._connect() as conn:
            row = conn.execute(sql, params).fetchone()
        return int(row["cnt"]) if row else 0

    def delete_mode_data(self, mode: str) -> None:
        """Delete all readings, forecasts, and scheduler state strictly within a single mode (used by replay reset)."""
        if mode not in {"replay", "live"}:
            raise ValueError(f"Unsupported mode reset '{mode}'.")
        with self._connect(write=True) as conn:
            conn.execute("DELETE FROM forecast_runs WHERE mode = ?;", (mode,))
            conn.execute("DELETE FROM readings WHERE mode = ?;", (mode,))
            conn.execute("DELETE FROM scheduler_runs WHERE mode = ?;", (mode,))
            if mode == "replay":
                conn.execute("DELETE FROM replay_state;")

    # ------------------------------------------------------------------
    # Forecast Runs & Points (Immutable Versioned Audit Trail)
    # ------------------------------------------------------------------
    def next_forecast_version(self, *, building_id: str, mode: str, forecast_origin_utc: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT MAX(version) AS max_ver
                FROM forecast_runs
                WHERE building_id = ? AND mode = ? AND forecast_origin_utc = ?;
                """,
                (building_id, mode, forecast_origin_utc),
            ).fetchone()
        return (int(row["max_ver"]) + 1) if row and row["max_ver"] is not None else 1

    def get_run_by_origin(
        self, *, building_id: str, mode: str, forecast_origin_utc: str
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM forecast_runs
                WHERE building_id = ? AND mode = ? AND forecast_origin_utc = ?
                ORDER BY version DESC LIMIT 1;
                """,
                (building_id, mode, forecast_origin_utc),
            ).fetchone()
        return dict(row) if row else None

    def save_forecast_run(
        self, run: dict[str, Any], points: list[dict[str, Any]], *, auto_version: bool = False
    ) -> int:
        """Persist a new immutable forecast run and its points inside one write lock."""
        with self._connect(write=True) as conn:
            if auto_version:
                row = conn.execute(
                    """
                    SELECT COALESCE(MAX(version), 0) + 1 AS next_ver
                    FROM forecast_runs
                    WHERE building_id = ? AND mode = ? AND forecast_origin_utc = ?;
                    """,
                    (run["building_id"], run["mode"], run["forecast_origin_utc"]),
                ).fetchone()
                assigned_version = int(row["next_ver"])
            else:
                assigned_version = int(run["version"])
            conn.execute(
                """
                INSERT INTO forecast_runs (
                    run_id, building_id, mode, version,
                    forecast_origin_utc, forecast_origin_local, target_date_local,
                    generated_at_utc, data_as_of_utc, model_artifact,
                    model_training_cutoff, input_fingerprint, history_hours,
                    degraded, status, trigger, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    run["run_id"],
                    run["building_id"],
                    run["mode"],
                    assigned_version,
                    run["forecast_origin_utc"],
                    run["forecast_origin_local"],
                    run["target_date_local"],
                    run["generated_at_utc"],
                    run.get("data_as_of_utc"),
                    run["model_artifact"],
                    run["model_training_cutoff"],
                    run["input_fingerprint"],
                    int(run["history_hours"]),
                    1 if run.get("degraded") else 0,
                    run["status"],
                    run["trigger"],
                    run.get("notes"),
                ),
            )
            conn.executemany(
                """
                INSERT INTO forecast_points (
                    run_id, target_timestamp_utc, target_timestamp_local,
                    predicted_kwh, method, clipped, baseline_kwh
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                [
                    (
                        run["run_id"],
                        pt["target_timestamp_utc"],
                        pt["target_timestamp_local"],
                        float(pt["predicted_kwh"]),
                        pt["method"],
                        1 if pt.get("clipped") else 0,
                        None if pt.get("baseline_kwh") is None else float(pt["baseline_kwh"]),
                    )
                    for pt in points
                ],
            )
        return assigned_version

    def get_forecast_by_run_id(self, run_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
        """Fetch a specific immutable forecast run and its points by exact run_id."""
        with self._connect() as conn:
            run_row = conn.execute("SELECT * FROM forecast_runs WHERE run_id = ?;", (run_id,)).fetchone()
            if run_row is None:
                return None
            pts = conn.execute(
                """
                SELECT fp.*, r.kwh AS actual_kwh
                FROM forecast_points fp
                LEFT JOIN readings r
                  ON r.building_id = ?
                 AND r.mode = ?
                 AND r.timestamp_utc = fp.target_timestamp_utc
                 AND r.is_latest = 1
                WHERE fp.run_id = ?
                ORDER BY fp.target_timestamp_utc ASC;
                """,
                (run_row["building_id"], run_row["mode"], run_id),
            ).fetchall()
        return dict(run_row), [dict(p) for p in pts]

    def get_latest_forecast(
        self, *, building_id: str, mode: str
    ) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
        with self._connect() as conn:
            run_row = conn.execute(
                """
                SELECT * FROM forecast_runs
                WHERE building_id = ? AND mode = ?
                ORDER BY forecast_origin_utc DESC, version DESC, generated_at_utc DESC
                LIMIT 1;
                """,
                (building_id, mode),
            ).fetchone()
            if run_row is None:
                return None
            pts = conn.execute(
                """
                SELECT fp.*, r.kwh AS actual_kwh
                FROM forecast_points fp
                LEFT JOIN readings r
                  ON r.building_id = ?
                 AND r.mode = ?
                 AND r.timestamp_utc = fp.target_timestamp_utc
                 AND r.is_latest = 1
                WHERE fp.run_id = ?
                ORDER BY fp.target_timestamp_utc ASC;
                """,
                (building_id, mode, run_row["run_id"]),
            ).fetchall()
        return dict(run_row), [dict(p) for p in pts]

    def list_forecast_history(
        self, *, building_id: str, mode: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM forecast_runs
                WHERE building_id = ? AND mode = ?
                ORDER BY forecast_origin_utc DESC, version DESC, generated_at_utc DESC
                LIMIT ?;
                """,
                (building_id, mode, int(limit)),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_evaluated_forecast_points(
        self, *, mode: str, building_id: str | None = None
    ) -> list[dict[str, Any]]:
        """Return latest-version forecast points per (building, target_timestamp) matched with actuals."""
        clauses = ["fr.mode = ?", "fr.status != 'failed'"]
        params: list[Any] = [mode]
        if building_id is not None:
            clauses.append("fr.building_id = ?")
            params.append(building_id)
        where_sql = " AND ".join(clauses)

        sql = f"""
            WITH ranked_runs AS (
                SELECT
                    run_id,
                    building_id,
                    forecast_origin_utc,
                    model_artifact,
                    ROW_NUMBER() OVER (
                        PARTITION BY building_id, forecast_origin_utc
                        ORDER BY version DESC, generated_at_utc DESC
                    ) AS rn
                FROM forecast_runs fr
                WHERE {where_sql}
            )
            SELECT
                rr.building_id,
                rr.forecast_origin_utc,
                rr.model_artifact,
                fp.target_timestamp_utc,
                fp.predicted_kwh,
                fp.baseline_kwh,
                fp.method,
                r.kwh AS actual_kwh
            FROM ranked_runs rr
            INNER JOIN forecast_points fp ON fp.run_id = rr.run_id
            INNER JOIN readings r
              ON r.building_id = rr.building_id
             AND r.mode = ?
             AND r.timestamp_utc = fp.target_timestamp_utc
             AND r.is_latest = 1
            WHERE rr.rn = 1
            ORDER BY fp.target_timestamp_utc ASC, rr.building_id ASC;
        """
        with self._connect() as conn:
            rows = conn.execute(sql, params + [mode]).fetchall()
        return [dict(r) for r in rows]

    def count_forecast_runs(self, *, mode: str) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM forecast_runs WHERE mode = ?;", (mode,)).fetchone()
        return int(row["cnt"]) if row else 0

    # ------------------------------------------------------------------
    # Scheduler Idempotent State
    # ------------------------------------------------------------------
    def claim_scheduler_run(
        self,
        *,
        building_id: str,
        mode: str,
        scheduled_origin_utc: str,
        now_utc: Any | None = None,
        stale_claim_seconds: int = 300,
    ) -> bool:
        """Atomically claim a scheduled origin run; recover stale 'claimed' locks after TTL."""
        ref_now = now_utc or utc_now()
        now_str = format_utc(ref_now)
        with self._connect(write=True) as conn:
            existing = conn.execute(
                """
                SELECT execution_status, last_execution_utc
                FROM scheduler_runs
                WHERE building_id = ? AND mode = ? AND scheduled_origin_utc = ?;
                """,
                (building_id, mode, scheduled_origin_utc),
            ).fetchone()
            if existing is not None:
                status_val = str(existing["execution_status"])
                if status_val in {"completed", "skipped"}:
                    return False
                if status_val == "claimed":
                    age = (ref_now - parse_utc_iso(str(existing["last_execution_utc"]))).total_seconds()
                    if age < stale_claim_seconds:
                        return False
                    reclaim_note = "Reclaimed stale claimed run"
                else:
                    reclaim_note = None
                conn.execute(
                    """
                    UPDATE scheduler_runs
                    SET execution_status = 'claimed',
                        attempt_count = attempt_count + 1,
                        last_execution_utc = ?,
                        failure_reason = ?
                    WHERE building_id = ? AND mode = ? AND scheduled_origin_utc = ?;
                    """,
                    (now_str, reclaim_note, building_id, mode, scheduled_origin_utc),
                )
                return True

            conn.execute(
                """
                INSERT INTO scheduler_runs (
                    building_id, mode, scheduled_origin_utc, execution_status,
                    attempt_count, last_execution_utc
                ) VALUES (?, ?, ?, 'claimed', 1, ?);
                """,
                (building_id, mode, scheduled_origin_utc, now_str),
            )
            return True

    def backup_to(self, destination_path: Path | str) -> Path:
        """Create a consistent SQLite online backup (WAL-safe) at `destination_path`."""
        dest = Path(destination_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as src:
            dst = sqlite3.connect(str(dest))
            try:
                src.backup(dst)
            finally:
                dst.close()
        return dest

    def finish_scheduler_run(
        self,
        *,
        building_id: str,
        mode: str,
        scheduled_origin_utc: str,
        execution_status: str,
        run_id: str | None = None,
        failure_reason: str | None = None,
    ) -> None:
        now_str = format_utc(utc_now())
        with self._connect(write=True) as conn:
            conn.execute(
                """
                UPDATE scheduler_runs
                SET execution_status = ?,
                    last_execution_utc = ?,
                    run_id = ?,
                    failure_reason = ?
                WHERE building_id = ? AND mode = ? AND scheduled_origin_utc = ?;
                """,
                (
                    execution_status,
                    now_str,
                    run_id,
                    failure_reason,
                    building_id,
                    mode,
                    scheduled_origin_utc,
                ),
            )

    def list_scheduler_runs(self, *, mode: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM scheduler_runs
                WHERE mode = ?
                ORDER BY scheduled_origin_utc DESC
                LIMIT ?;
                """,
                (mode, int(limit)),
            ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Replay Session State
    # ------------------------------------------------------------------
    def get_replay_state(self, session_id: str = "default") -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM replay_state WHERE session_id = ?;",
                (session_id,),
            ).fetchone()
        return dict(row) if row else None

    def upsert_replay_state(self, state: dict[str, Any]) -> None:
        now_str = format_utc(utc_now())
        with self._connect(write=True) as conn:
            conn.execute(
                """
                INSERT INTO replay_state (
                    session_id, start_date, end_date, simulated_time_utc, speed,
                    playback_state, warmup_loaded, hours_replayed, total_hours,
                    last_error, updated_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    start_date = excluded.start_date,
                    end_date = excluded.end_date,
                    simulated_time_utc = excluded.simulated_time_utc,
                    speed = excluded.speed,
                    playback_state = excluded.playback_state,
                    warmup_loaded = excluded.warmup_loaded,
                    hours_replayed = excluded.hours_replayed,
                    total_hours = excluded.total_hours,
                    last_error = excluded.last_error,
                    updated_at_utc = excluded.updated_at_utc;
                """,
                (
                    state.get("session_id", "default"),
                    state["start_date"],
                    state["end_date"],
                    state["simulated_time_utc"],
                    float(state["speed"]),
                    state["playback_state"],
                    1 if state.get("warmup_loaded") else 0,
                    int(state.get("hours_replayed", 0)),
                    int(state.get("total_hours", 0)),
                    state.get("last_error"),
                    now_str,
                ),
            )
