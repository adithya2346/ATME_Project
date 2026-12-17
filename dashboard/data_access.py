"""Data access layer for the ENERGIX AI Streamlit dashboard (Member 3).

This module isolates every interaction the dashboard has with the outside
world:

* Member 2's FastAPI backend (``/buildings``, ``/forecast``, ``/metrics``,
  ``/recommendations``).
* Member 1's read-only local artifacts (``data/clean.csv``,
  ``data/forecast.csv``, ``data/metrics.json``, ``data/source.json`` and
  ``model/artifacts/evaluation.json``).
* Clearly labelled sample data shipped inside ``dashboard/sample_data``.

It never trains models, never fabricates metrics, recommendations or savings,
and never re-implements the business logic owned by Members 1 and 2.

Fallback hierarchy (highest priority first):

1. Verified backend API data.
2. Local forecast data from ``data/forecast.csv``.
3. Local historical data from ``data/clean.csv``.
4. Clearly labelled ``SAMPLE`` data.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import requests

# ---------------------------------------------------------------------------
# Paths and configuration
# ---------------------------------------------------------------------------

DASHBOARD_DIR = Path(__file__).resolve().parent
REPO_ROOT = DASHBOARD_DIR.parent

DATA_DIR = REPO_ROOT / "data"
CLEAN_CSV = DATA_DIR / "clean.csv"
FORECAST_CSV = DATA_DIR / "forecast.csv"
METRICS_JSON = DATA_DIR / "metrics.json"
SOURCE_JSON = DATA_DIR / "source.json"
EVALUATION_JSON = REPO_ROOT / "model" / "artifacts" / "evaluation.json"

SAMPLE_DIR = DASHBOARD_DIR / "sample_data"
SAMPLE_FORECAST_CSV = SAMPLE_DIR / "forecast_sample.csv"

# The API base URL is configurable so the dashboard can point at a different
# host without a code change. Defaults to the verified local backend.
API_BASE_URL = os.environ.get("ENERGIX_API_BASE_URL", "http://127.0.0.1:8000")
REQUEST_TIMEOUT = float(os.environ.get("ENERGIX_API_TIMEOUT", "10"))

# Data-source status labels used for the authenticity badges.
DATA_SOURCE_REAL = "real"
DATA_SOURCE_OFFLINE = "offline"
DATA_SOURCE_SAMPLE = "sample"
DATA_SOURCE_UNKNOWN = "unknown"

# ---------------------------------------------------------------------------
# Verified domain constants (used for validation, labels and disclosures).
# These are never invented in the dashboard; they mirror Members 1 and 2.
# ---------------------------------------------------------------------------

EXPECTED_HISTORICAL_RECORDS = 720
EXPECTED_FUTURE_RECORDS = 24
EXPECTED_TOTAL_RECORDS = EXPECTED_HISTORICAL_RECORDS + EXPECTED_FUTURE_RECORDS  # 744

RECOMMENDATION_PERIOD_DAYS = 731
RECOMMENDATION_PERIOD_LABEL = "2016-01-01 to 2017-12-31 (731 days)"
ELECTRICITY_TARIFF_INR_PER_KWH = 8.00

FORECAST_DATE = "2018-01-01"
FORECAST_ORIGIN = "2017-12-31T23:00:00"
EVALUATION_PERIOD_LABEL = "December 2-31, 2017"

DATASET_LABEL = "Building Data Genome Project 2 (BDG2)"
DATASET_DETAIL = "Hog site, US/Central, naive local standard time"
DATA_START = "2016-01-01"
DATA_END = "2017-12-31"

FORECAST_COLUMNS = ["timestamp", "actual_kwh", "predicted_kwh"]


class DashboardDataError(Exception):
    """Raised when local dashboard data is present but malformed."""


# ---------------------------------------------------------------------------
# Result containers
# ---------------------------------------------------------------------------


@dataclass
class BuildingsResult:
    """Outcome of a buildings lookup."""

    buildings: list[str] = field(default_factory=list)
    data_source: str = DATA_SOURCE_UNKNOWN
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass
class ForecastResult:
    """Outcome of a forecast lookup."""

    df: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=FORECAST_COLUMNS))
    data_source: str = DATA_SOURCE_UNKNOWN
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass
class MetricsResult:
    """Outcome of a metrics lookup."""

    mape: float | None = None
    baseline_mape: float | None = None
    verified: bool = False
    data_mode: str = DATA_SOURCE_UNKNOWN
    training_status: str = DATA_SOURCE_UNKNOWN
    data_source: str = DATA_SOURCE_UNKNOWN
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass
class RecommendationsResult:
    """Outcome of a recommendations lookup."""

    recommendations: list[dict] = field(default_factory=list)
    data_source: str = DATA_SOURCE_UNKNOWN
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def is_finite_number(value: object) -> bool:
    """Return True when ``value`` is a finite real number (bools excluded)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def data_source_label(source: str) -> str:
    """Map an internal data-source status to a human-readable badge label."""
    return {
        DATA_SOURCE_REAL: "REAL",
        DATA_SOURCE_OFFLINE: "OFFLINE",
        DATA_SOURCE_SAMPLE: "SAMPLE",
    }.get(source, "UNKNOWN")


def compute_error_reduction(mape: float | None, baseline_mape: float | None) -> float | None:
    """Return the forecasting error reduction percentage, or None if invalid.

    ``(baseline_mape - mape) / baseline_mape * 100``. This describes a reduction
    in *forecasting error*, never a reduction in electricity consumption.
    """
    if not is_finite_number(mape) or not is_finite_number(baseline_mape):
        return None
    if float(baseline_mape) <= 0.0:
        return None
    return (float(baseline_mape) - float(mape)) / float(baseline_mape) * 100.0


def compute_daily_average(total_kwh: float | None, days: int = RECOMMENDATION_PERIOD_DAYS) -> float | None:
    """Return the estimated daily average for a two-year total, or None."""
    if not is_finite_number(total_kwh) or days <= 0:
        return None
    return float(total_kwh) / float(days)


def _extract_detail(response: requests.Response) -> str:
    """Best-effort extraction of the ``detail`` field from an error response."""
    try:
        payload = response.json()
    except ValueError:
        text = (response.text or "").strip()
        return text[:200] if text else "No error detail provided."
    if isinstance(payload, dict) and "detail" in payload:
        return str(payload["detail"])
    return "No error detail provided."


def _api_get(path: str, params: dict | None = None) -> tuple[object | None, dict, str | None]:
    """Perform a GET request against the backend.

    Returns ``(payload, headers, error)``. ``payload`` is ``None`` when the
    request failed for any reason; ``error`` then carries a user-safe message.
    No Python traceback is ever surfaced.
    """
    url = API_BASE_URL.rstrip("/") + path
    try:
        response = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
    except requests.exceptions.Timeout:
        return None, {}, f"Request to {url} timed out after {REQUEST_TIMEOUT:g}s."
    except requests.exceptions.ConnectionError:
        return None, {}, f"Could not connect to the backend at {API_BASE_URL}."
    except requests.exceptions.RequestException as exc:  # pragma: no cover - defensive
        return None, {}, f"Request to {url} failed: {exc}"

    headers = {str(k).lower(): str(v) for k, v in response.headers.items()}

    if response.status_code >= 400:
        return None, headers, f"Backend returned HTTP {response.status_code}: {_extract_detail(response)}"

    try:
        return response.json(), headers, None
    except ValueError:
        return None, headers, "Backend returned an invalid JSON response."


# ---------------------------------------------------------------------------
# Local (read-only) artifact readers
# ---------------------------------------------------------------------------


def _read_source_meta() -> dict:
    """Read ``data/source.json`` metadata. Returns {} when unavailable."""
    if not SOURCE_JSON.exists():
        return {}
    try:
        payload = json.loads(SOURCE_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def resolve_forecast_origin() -> str | None:
    """Return the dataset forecast origin (ISO string) if metadata is available."""
    origin = _read_source_meta().get("forecast_origin")
    return str(origin) if origin else None


def _local_building_ids() -> list[str]:
    """Collect sorted unique building IDs from local Member 1 CSVs."""
    ids: set[str] = set()
    for csv_path in (FORECAST_CSV, CLEAN_CSV):
        if not csv_path.exists():
            continue
        try:
            df = pd.read_csv(csv_path, usecols=["building_id"])
        except (OSError, ValueError, pd.errors.EmptyDataError, pd.errors.ParserError):
            continue
        ids.update(b for b in df["building_id"].astype(str).str.strip() if b and b.lower() != "nan")
    return sorted(ids)


def _sample_building_ids() -> list[str]:
    """Collect sorted unique building IDs from the local sample forecast file."""
    if not SAMPLE_FORECAST_CSV.exists():
        return []
    try:
        df = pd.read_csv(SAMPLE_FORECAST_CSV, usecols=["building_id"])
    except (OSError, ValueError, pd.errors.EmptyDataError, pd.errors.ParserError):
        return []
    return sorted({b for b in df["building_id"].astype(str).str.strip() if b and b.lower() != "nan"})


def _parse_forecast_records(payload: object) -> tuple[pd.DataFrame | None, list[str]]:
    """Validate and convert a ``/forecast`` JSON payload into a typed DataFrame.

    Returns ``(dataframe, warnings)``. ``dataframe`` is ``None`` when the payload
    is structurally unusable.
    """
    warnings: list[str] = []
    if not isinstance(payload, list):
        return None, ["Forecast response was not a JSON list."]
    if not payload:
        return None, ["Forecast response contained no records."]

    try:
        df = pd.DataFrame(payload)
    except (ValueError, TypeError):
        return None, ["Forecast records could not be tabulated."]

    missing = [col for col in FORECAST_COLUMNS if col not in df.columns]
    if missing:
        return None, [f"Forecast records are missing required fields: {', '.join(missing)}."]

    df = df[FORECAST_COLUMNS].copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    invalid_ts = int(df["timestamp"].isna().sum())
    if invalid_ts:
        warnings.append(f"Dropped {invalid_ts} forecast row(s) with unparseable timestamps.")
        df = df[df["timestamp"].notna()].copy()

    df["actual_kwh"] = pd.to_numeric(df["actual_kwh"], errors="coerce")
    df["predicted_kwh"] = pd.to_numeric(df["predicted_kwh"], errors="coerce")

    missing_pred = int(df["predicted_kwh"].isna().sum())
    if missing_pred:
        warnings.append(f"Dropped {missing_pred} forecast row(s) missing a predicted value.")
        df = df[df["predicted_kwh"].notna()].copy()

    if df.empty:
        return None, warnings + ["No usable forecast rows remained after validation."]

    return df.sort_values("timestamp").reset_index(drop=True), warnings


def _validate_forecast_shape(df: pd.DataFrame, forecast_origin: str | None) -> list[str]:
    """Return warnings when the record counts diverge from the verified contract."""
    warnings: list[str] = []
    historical, future = split_forecast(df, forecast_origin)
    total = len(df)
    if total != EXPECTED_TOTAL_RECORDS:
        warnings.append(
            f"Expected {EXPECTED_TOTAL_RECORDS} forecast records but received {total}."
        )
    if len(historical) != EXPECTED_HISTORICAL_RECORDS:
        warnings.append(
            f"Expected {EXPECTED_HISTORICAL_RECORDS} historical records but found {len(historical)}."
        )
    if len(future) != EXPECTED_FUTURE_RECORDS:
        warnings.append(
            f"Expected {EXPECTED_FUTURE_RECORDS} forecast records but found {len(future)}."
        )
    return warnings


def _load_local_forecast(building_id: str) -> tuple[pd.DataFrame | None, list[str]]:
    """Read ``data/forecast.csv`` for a building as an offline data source."""
    if not FORECAST_CSV.exists():
        return None, []
    try:
        raw = pd.read_csv(FORECAST_CSV)
    except (OSError, pd.errors.EmptyDataError, pd.errors.ParserError) as exc:
        raise DashboardDataError(f"Failed to read local forecast data: {exc}") from exc

    missing = [c for c in ["timestamp", "building_id", *FORECAST_COLUMNS[1:]] if c not in raw.columns]
    if missing:
        raise DashboardDataError(
            f"Local forecast file is missing required columns: {', '.join(missing)}."
        )

    subset = raw[raw["building_id"].astype(str).str.strip() == building_id][FORECAST_COLUMNS]
    records = subset.to_dict(orient="records")
    return _parse_forecast_records(records)


def _load_sample_forecast(building_id: str) -> tuple[pd.DataFrame | None, list[str]]:
    """Read the clearly labelled sample forecast file as a last resort."""
    if not SAMPLE_FORECAST_CSV.exists():
        return None, []
    try:
        raw = pd.read_csv(SAMPLE_FORECAST_CSV)
    except (OSError, pd.errors.EmptyDataError, pd.errors.ParserError) as exc:
        raise DashboardDataError(f"Failed to read sample forecast data: {exc}") from exc

    subset = raw[raw["building_id"].astype(str).str.strip() == building_id]
    records = subset[FORECAST_COLUMNS].to_dict(orient="records")
    df, warnings = _parse_forecast_records(records)
    if df is not None:
        warnings = ["Using SAMPLE forecast data for illustration only."] + warnings
    return df, warnings


def _load_local_metrics() -> MetricsResult | None:
    """Build a MetricsResult from local Member 1/Member 2 artifacts, if present."""
    source_meta = _read_source_meta()
    verified = source_meta.get("metrics_verified") is True
    mode = str(source_meta.get("mode", DATA_SOURCE_UNKNOWN))
    training_status = str(source_meta.get("training_status", DATA_SOURCE_UNKNOWN))

    mape: float | None = None
    baseline: float | None = None

    if METRICS_JSON.exists():
        try:
            payload = json.loads(METRICS_JSON.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DashboardDataError(f"Failed to read local metrics file: {exc}") from exc
        if isinstance(payload, dict):
            if is_finite_number(payload.get("mape")):
                mape = float(payload["mape"])
            if is_finite_number(payload.get("baseline_mape")):
                baseline = float(payload["baseline_mape"])

    if mape is None and EVALUATION_JSON.exists():
        try:
            payload = json.loads(EVALUATION_JSON.read_text(encoding="utf-8"))
            overall = payload.get("overall", {}) if isinstance(payload, dict) else {}
            pipeline = overall.get("pipeline", {}) if isinstance(overall, dict) else {}
            base = overall.get("baseline", {}) if isinstance(overall, dict) else {}
            if is_finite_number(pipeline.get("mape")):
                mape = float(pipeline["mape"])
            if is_finite_number(base.get("mape")):
                baseline = float(base["mape"])
        except (OSError, json.JSONDecodeError):
            pass

    if mape is None or baseline is None:
        return None

    return MetricsResult(
        mape=mape,
        baseline_mape=baseline,
        verified=verified,
        data_mode=mode,
        training_status=training_status,
        data_source=DATA_SOURCE_OFFLINE,
        warnings=["Metrics loaded from local dataset artifacts (backend unavailable)."],
    )


# ---------------------------------------------------------------------------
# Public data access functions
# ---------------------------------------------------------------------------


def get_buildings() -> BuildingsResult:
    """Return available building IDs, preferring the backend.

    Parses the ``{"buildings": [...], "data_source": "..."}`` object exactly as
    documented; the bare response body is never treated as the building list.
    """
    payload, _headers, error = _api_get("/buildings")

    if payload is not None:
        buildings = payload.get("buildings") if isinstance(payload, dict) else None
        if isinstance(buildings, list) and buildings:
            cleaned = [str(b).strip() for b in buildings if str(b).strip()]
            if cleaned:
                return BuildingsResult(
                    buildings=cleaned,
                    data_source=str(payload.get("data_source", DATA_SOURCE_REAL)),
                )
        error = error or "Backend /buildings response did not contain a usable 'buildings' list."

    warnings = [error] if error else []

    local_ids = _local_building_ids()
    if local_ids:
        warnings.append("Using local dataset building IDs because the backend is unavailable.")
        return BuildingsResult(buildings=local_ids, data_source=DATA_SOURCE_OFFLINE, warnings=warnings)

    sample_ids = _sample_building_ids()
    if sample_ids:
        warnings.append("Using SAMPLE building IDs.")
        return BuildingsResult(
            buildings=sample_ids,
            data_source=DATA_SOURCE_SAMPLE,
            warnings=warnings,
            error=error,
        )

    return BuildingsResult(
        buildings=[],
        data_source=DATA_SOURCE_UNKNOWN,
        warnings=warnings,
        error=error or "No buildings are available from the backend or local data.",
    )


def get_forecast(building_id: str) -> ForecastResult:
    """Return the full 744-record forecast series for a building.

    Falls back to local ``data/forecast.csv`` then to labelled sample data.
    """
    origin = resolve_forecast_origin()
    payload, _headers, error = _api_get("/forecast", {"building_id": building_id})

    if payload is not None:
        df, warnings = _parse_forecast_records(payload)
        if df is not None:
            warnings.extend(_validate_forecast_shape(df, origin))
            return ForecastResult(df=df, data_source=DATA_SOURCE_REAL, warnings=warnings)
        error = warnings[0] if warnings else "Forecast response was invalid."

    warnings = [error] if error else []

    try:
        df, local_warnings = _load_local_forecast(building_id)
    except DashboardDataError as exc:
        df, local_warnings = None, [str(exc)]

    if df is not None and not df.empty:
        local_warnings.append("Showing local forecast data because the backend is unavailable.")
        local_warnings.extend(_validate_forecast_shape(df, origin))
        return ForecastResult(
            df=df,
            data_source=DATA_SOURCE_OFFLINE,
            warnings=warnings + local_warnings,
        )

    # Last resort: clearly labelled sample data.
    try:
        sample_df, sample_warnings = _load_sample_forecast(building_id)
    except DashboardDataError as exc:
        sample_df, sample_warnings = None, [str(exc)]

    if sample_df is not None and not sample_df.empty:
        return ForecastResult(
            df=sample_df,
            data_source=DATA_SOURCE_SAMPLE,
            warnings=warnings + local_warnings + sample_warnings,
            error=error,
        )

    return ForecastResult(
        data_source=DATA_SOURCE_UNKNOWN,
        warnings=warnings + local_warnings + sample_warnings,
        error=error or f"No forecast data is available for '{building_id}'.",
    )


def get_metrics() -> MetricsResult:
    """Return model performance metrics, honouring the verification header.

    Metrics are only marked ``verified`` when the backend's
    ``X-Metrics-Verified`` header (or ``source.json``) confirms it. Unverified
    values are surfaced but flagged so the UI can hide accuracy claims.
    """
    payload, headers, error = _api_get("/metrics")

    if payload is not None and isinstance(payload, dict):
        mape = payload.get("mape")
        baseline = payload.get("baseline_mape")
        if is_finite_number(mape) and is_finite_number(baseline):
            lowered_headers = {str(k).lower(): str(v) for k, v in headers.items()}
            verified = str(lowered_headers.get("x-metrics-verified", "")).strip().lower() == "true"
            return MetricsResult(
                mape=float(mape),
                baseline_mape=float(baseline),
                verified=verified,
                data_mode=lowered_headers.get("x-data-mode", DATA_SOURCE_UNKNOWN),
                training_status=lowered_headers.get("x-training-status", DATA_SOURCE_UNKNOWN),
                data_source=DATA_SOURCE_REAL,
                warnings=[] if verified else ["Backend metrics are not verified."],
            )
        error = "Backend /metrics response was missing 'mape' or 'baseline_mape'."

    warnings = [error] if error else []

    try:
        local = _load_local_metrics()
    except DashboardDataError as exc:
        local = None
        warnings.append(str(exc))

    if local is not None:
        local.warnings = warnings + local.warnings
        return local

    return MetricsResult(
        data_source=DATA_SOURCE_UNKNOWN,
        warnings=warnings,
        error=error or "Model metrics are unavailable.",
    )


def _normalize_recommendation(raw: dict) -> dict | None:
    """Validate a single recommendation and attach the daily-average context."""
    title = str(raw.get("title", "")).strip()
    reason = str(raw.get("reason", "")).strip()
    saving_kwh = raw.get("saving_kwh")
    saving_inr = raw.get("saving_inr")
    if not title or not is_finite_number(saving_kwh) or not is_finite_number(saving_inr):
        return None
    total_kwh = float(saving_kwh)
    return {
        "title": title,
        "reason": reason,
        "saving_kwh": total_kwh,
        "saving_inr": float(saving_inr),
        "daily_kwh": compute_daily_average(total_kwh),
    }


def get_recommendations(building_id: str) -> RecommendationsResult:
    """Return optimization recommendations for a building from the backend.

    Recommendations are never invented in the dashboard. When the backend is
    unavailable the result carries an empty list plus a clear message.
    """
    payload, _headers, error = _api_get("/recommendations", {"building_id": building_id})

    if isinstance(payload, list):
        normalized = [r for r in (_normalize_recommendation(item) for item in payload if isinstance(item, dict)) if r]
        warnings: list[str] = []
        if len(normalized) != len(payload):
            warnings.append("Some recommendation entries were skipped due to missing fields.")
        return RecommendationsResult(
            recommendations=normalized,
            data_source=DATA_SOURCE_REAL,
            warnings=warnings,
        )

    if payload is not None:
        error = "Backend /recommendations response was not a JSON list."

    return RecommendationsResult(
        recommendations=[],
        data_source=DATA_SOURCE_OFFLINE,
        warnings=[error] if error else [],
        error=error or "Recommendations are unavailable.",
    )


# ---------------------------------------------------------------------------
# Derived views
# ---------------------------------------------------------------------------


def split_forecast(df: pd.DataFrame, forecast_origin: str | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split a forecast DataFrame into ``(historical, future)`` periods.

    Preference is given to the dataset forecast origin; when it is unknown the
    presence of a null ``actual_kwh`` marks the future period. Future actuals
    are never treated as zero.
    """
    if df is None or df.empty:
        empty = pd.DataFrame(columns=FORECAST_COLUMNS)
        return empty, empty

    if forecast_origin:
        origin = pd.Timestamp(forecast_origin)
        future = df[df["timestamp"] > origin].copy()
        historical = df[df["timestamp"] <= origin].copy()
    else:
        future = df[df["actual_kwh"].isna()].copy()
        historical = df[df["actual_kwh"].notna()].copy()
    return historical, future


def summarize_next_24h(future_df: pd.DataFrame) -> dict:
    """Summarise the next-24-hour forecast window.

    Returns total predicted kWh, the peak predicted kWh and the timestamp of
    that peak. Empty input yields ``None`` values rather than fabricated zeros.
    """
    summary = {"total_kwh": None, "peak_kwh": None, "peak_timestamp": None, "count": 0}
    if future_df is None or future_df.empty or "predicted_kwh" not in future_df.columns:
        return summary

    valid = future_df[future_df["predicted_kwh"].notna()]
    if valid.empty:
        return summary

    summary["total_kwh"] = float(valid["predicted_kwh"].sum())
    peak_idx = valid["predicted_kwh"].idxmax()
    summary["peak_kwh"] = float(valid.loc[peak_idx, "predicted_kwh"])
    summary["peak_timestamp"] = valid.loc[peak_idx, "timestamp"]
    summary["count"] = int(len(valid))
    return summary


# ---------------------------------------------------------------------------
# Real-time & Simulation Replay API helpers (Mode B and Mode C)
# ---------------------------------------------------------------------------


def _api_post(
    path: str,
    payload: dict | None = None,
    *,
    api_key: str | None = None,
) -> tuple[object | None, str | None]:
    """Perform a POST JSON request against the backend with optional X-API-Key."""
    url = API_BASE_URL.rstrip("/") + path
    headers = {"Content-Type": "application/json"}
    if api_key and api_key.strip():
        headers["X-API-Key"] = api_key.strip()
    try:
        response = requests.post(
            url,
            json=payload if payload is not None else {},
            headers=headers,
            timeout=max(REQUEST_TIMEOUT, 15.0),
        )
    except requests.exceptions.Timeout:
        return None, f"POST {url} timed out."
    except requests.exceptions.ConnectionError:
        return None, f"Could not connect to the backend at {API_BASE_URL}."
    except requests.exceptions.RequestException as exc:  # pragma: no cover - defensive
        return None, f"POST {url} failed: {exc}"

    if response.status_code >= 400:
        return None, f"Backend returned HTTP {response.status_code}: {_extract_detail(response)}"
    try:
        return response.json(), None
    except ValueError:
        return None, "Backend returned an invalid JSON response."


def get_system_status(mode: str = "live") -> tuple[dict | None, str | None]:
    """Fetch `/status?mode=...` without any silent sample fallback."""
    payload, _, error = _api_get("/status", params={"mode": mode})
    if error:
        return None, error
    if not isinstance(payload, dict):
        return None, "Invalid /status response payload."
    return payload, None


def get_latest_readings_api(
    building_id: str, mode: str = "live", limit: int = 168
) -> tuple[dict | None, str | None]:
    payload, _, error = _api_get(
        "/readings/latest", params={"building_id": building_id, "mode": mode, "limit": limit}
    )
    if error:
        return None, error
    return (payload if isinstance(payload, dict) else None), (None if isinstance(payload, dict) else "Invalid /readings/latest response.")


def get_latest_forecast_api(building_id: str, mode: str = "live") -> tuple[dict | None, str | None]:
    payload, _, error = _api_get("/forecast/latest", params={"building_id": building_id, "mode": mode})
    if error:
        return None, error
    return (payload if isinstance(payload, dict) else None), (None if isinstance(payload, dict) else "Invalid /forecast/latest response.")


def get_forecast_history_api(
    building_id: str, mode: str = "live", limit: int = 20
) -> tuple[dict | None, str | None]:
    payload, _, error = _api_get(
        "/forecast/history", params={"building_id": building_id, "mode": mode, "limit": limit}
    )
    if error:
        return None, error
    return (payload if isinstance(payload, dict) else None), (None if isinstance(payload, dict) else "Invalid /forecast/history response.")


def get_rolling_metrics_api(
    mode: str = "replay", building_id: str | None = None
) -> tuple[dict | None, str | None]:
    params: dict[str, object] = {"mode": mode}
    if building_id:
        params["building_id"] = building_id
    payload, _, error = _api_get("/metrics/rolling", params=params)
    if error:
        return None, error
    return (payload if isinstance(payload, dict) else None), (None if isinstance(payload, dict) else "Invalid /metrics/rolling response.")


def get_dynamic_recommendations_api(
    building_id: str, mode: str = "live"
) -> tuple[dict | None, str | None]:
    payload, _, error = _api_get(
        "/recommendations/latest", params={"building_id": building_id, "mode": mode}
    )
    if error:
        return None, error
    return (payload if isinstance(payload, dict) else None), (None if isinstance(payload, dict) else "Invalid /recommendations/latest response.")


def get_replay_status_api() -> tuple[dict | None, str | None]:
    payload, _, error = _api_get("/replay/status")
    if error:
        return None, error
    return (payload if isinstance(payload, dict) else None), (None if isinstance(payload, dict) else "Invalid /replay/status response.")


def post_replay_action(
    action: str, payload: dict | None = None, *, api_key: str | None = None
) -> tuple[dict | None, str | None]:
    if action not in {"start", "pause", "resume", "step", "reset"}:
        return None, f"Unsupported replay action '{action}'."
    data, error = _api_post(f"/replay/{action}", payload=payload, api_key=api_key)
    if error:
        return None, error
    return (data if isinstance(data, dict) else None), (None if isinstance(data, dict) else "Invalid replay response.")


def post_forecast_run_api(
    building_id: str | None, mode: str, *, api_key: str | None = None
) -> tuple[dict | None, str | None]:
    body: dict[str, object] = {"mode": mode}
    if building_id:
        body["building_id"] = building_id
    data, error = _api_post("/forecast/run", payload=body, api_key=api_key)
    if error:
        return None, error
    return (data if isinstance(data, dict) else None), (None if isinstance(data, dict) else "Invalid /forecast/run response.")
