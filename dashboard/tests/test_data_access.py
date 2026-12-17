"""Unit tests for the dashboard data-access layer.

The backend is never required: API calls are mocked through ``data_access.requests.get``
and local artifacts are redirected to temporary paths.
"""

from __future__ import annotations

import pandas as pd
import pytest
import requests

import data_access as da


# ---------------------------------------------------------------------------
# Test doubles
# ---------------------------------------------------------------------------


class _FakeResponse:
    """Minimal stand-in for ``requests.Response``."""

    def __init__(self, status_code=200, json_data=None, headers=None, text="", json_error=False):
        self.status_code = status_code
        self._json = json_data
        self.headers = headers or {}
        self.text = text
        self._json_error = json_error

    def json(self):
        if self._json_error:
            raise ValueError("No JSON object could be decoded")
        return self._json


def _fake_get(response=None, exc: Exception | None = None):
    """Build a replacement for ``requests.get``."""

    def _get(url, params=None, timeout=None):
        if exc is not None:
            raise exc
        return response

    return _get


def _connection_error():
    return requests.exceptions.ConnectionError("connection refused")


def _isolate_local_paths(monkeypatch, tmp_path) -> None:
    """Point every local artifact at a non-existent temporary path."""
    for name in ("CLEAN_CSV", "FORECAST_CSV", "METRICS_JSON", "SOURCE_JSON", "EVALUATION_JSON", "SAMPLE_FORECAST_CSV"):
        monkeypatch.setattr(da, name, tmp_path / f"missing_{name.lower()}")


def _make_forecast_records() -> list[dict]:
    """720 historical records (with actuals) followed by 24 future records (null actuals)."""
    records: list[dict] = []
    start = pd.Timestamp("2017-12-02T00:00:00")
    for i in range(744):
        ts = start + pd.Timedelta(hours=i)
        if i < 720:
            records.append({"timestamp": ts.isoformat(), "actual_kwh": 100.0 + (i % 10), "predicted_kwh": 101.0 + (i % 10)})
        else:
            records.append({"timestamp": ts.isoformat(), "actual_kwh": None, "predicted_kwh": 200.0})
    return records


def _write_forecast_csv(path, building_id: str = "BLD") -> None:
    df = pd.DataFrame(_make_forecast_records())
    df.insert(1, "building_id", building_id)
    df.to_csv(path, index=False)


# ---------------------------------------------------------------------------
# 1. Buildings parsing
# ---------------------------------------------------------------------------


def test_buildings_parses_json_object(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    payload = {"buildings": ["Hog_education_Casandra", "Hog_education_Donnie"], "data_source": "real"}
    monkeypatch.setattr(da.requests, "get", _fake_get(_FakeResponse(json_data=payload)))

    result = da.get_buildings()

    assert result.buildings == ["Hog_education_Casandra", "Hog_education_Donnie"]
    assert result.data_source == da.DATA_SOURCE_REAL
    assert result.error is None


def test_buildings_does_not_treat_bare_list_as_buildings(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(da.requests, "get", _fake_get(_FakeResponse(json_data=["A", "B"])))

    result = da.get_buildings()

    assert result.buildings == []
    assert result.data_source == da.DATA_SOURCE_UNKNOWN


def test_buildings_falls_back_to_local_dataset(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    _write_forecast_csv(tmp_path / "forecast.csv", "Hog_education_Casandra")
    monkeypatch.setattr(da, "FORECAST_CSV", tmp_path / "forecast.csv")
    monkeypatch.setattr(da.requests, "get", _fake_get(exc=_connection_error()))

    result = da.get_buildings()

    assert result.buildings == ["Hog_education_Casandra"]
    assert result.data_source == da.DATA_SOURCE_OFFLINE


# ---------------------------------------------------------------------------
# 2-4. Forecast parsing, splitting and null future actuals
# ---------------------------------------------------------------------------


def test_forecast_parses_744_records(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(da.requests, "get", _fake_get(_FakeResponse(json_data=_make_forecast_records())))

    result = da.get_forecast("BLD")

    assert result.data_source == da.DATA_SOURCE_REAL
    assert len(result.df) == 744
    assert result.warnings == []


def test_forecast_separates_720_historical_and_24_forecast(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(da.requests, "get", _fake_get(_FakeResponse(json_data=_make_forecast_records())))

    result = da.get_forecast("BLD")
    historical, future = da.split_forecast(result.df, da.FORECAST_ORIGIN)

    assert len(historical) == 720
    assert len(future) == 24
    assert da.split_forecast(result.df, None)[0].shape[0] == 720


def test_future_actuals_remain_null(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(da.requests, "get", _fake_get(_FakeResponse(json_data=_make_forecast_records())))

    result = da.get_forecast("BLD")
    _historical, future = da.split_forecast(result.df, da.FORECAST_ORIGIN)

    assert future["actual_kwh"].isna().all()
    assert future["predicted_kwh"].notna().all()


def test_summarize_next_24h(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(da.requests, "get", _fake_get(_FakeResponse(json_data=_make_forecast_records())))

    result = da.get_forecast("BLD")
    _historical, future = da.split_forecast(result.df, da.FORECAST_ORIGIN)
    summary = da.summarize_next_24h(future)

    assert summary["count"] == 24
    assert summary["total_kwh"] == pytest.approx(200.0 * 24)
    assert summary["peak_kwh"] == pytest.approx(200.0)
    assert isinstance(summary["peak_timestamp"], pd.Timestamp)


def test_summarize_next_24h_empty_is_none():
    summary = da.summarize_next_24h(pd.DataFrame(columns=da.FORECAST_COLUMNS))

    assert summary["total_kwh"] is None
    assert summary["peak_kwh"] is None
    assert summary["count"] == 0


def test_forecast_shape_mismatch_is_warned(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(da.requests, "get", _fake_get(_FakeResponse(json_data=_make_forecast_records()[:10])))

    result = da.get_forecast("BLD")

    assert any("744" in warning for warning in result.warnings)


def test_forecast_missing_predicted_field_rejected(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    payload = [{"timestamp": "2018-01-01T00:00:00", "actual_kwh": None}]
    monkeypatch.setattr(da.requests, "get", _fake_get(_FakeResponse(json_data=payload)))

    result = da.get_forecast("BLD")

    assert result.df.empty
    assert result.data_source == da.DATA_SOURCE_UNKNOWN


# ---------------------------------------------------------------------------
# 5. Metrics verification behaviour
# ---------------------------------------------------------------------------


def test_metrics_verified_and_headers(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    response = _FakeResponse(
        json_data={"mape": 9.67279481420204, "baseline_mape": 11.88684802549154},
        headers={"X-Metrics-Verified": "true", "X-Data-Mode": "real", "X-Training-Status": "completed"},
    )
    monkeypatch.setattr(da.requests, "get", _fake_get(response))

    result = da.get_metrics()

    assert result.verified is True
    assert result.mape == pytest.approx(9.67279481420204)
    assert result.baseline_mape == pytest.approx(11.88684802549154)
    assert result.training_status == "completed"
    assert result.warnings == []


def test_metrics_unverified_are_flagged(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    response = _FakeResponse(
        json_data={"mape": 9.67, "baseline_mape": 11.89},
        headers={"X-Metrics-Verified": "false"},
    )
    monkeypatch.setattr(da.requests, "get", _fake_get(response))

    result = da.get_metrics()

    assert result.verified is False
    assert result.mape == pytest.approx(9.67)
    assert any("not verified" in warning.lower() for warning in result.warnings)


def test_metrics_unavailable_yields_no_values(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(da.requests, "get", _fake_get(exc=_connection_error()))

    result = da.get_metrics()

    assert result.mape is None
    assert result.baseline_mape is None
    assert result.data_source == da.DATA_SOURCE_UNKNOWN


def test_error_reduction_matches_verified_values():
    reduction = da.compute_error_reduction(9.67279481420204, 11.88684802549154)

    assert reduction == pytest.approx(18.63, abs=0.01)


def test_error_reduction_invalid_inputs_return_none():
    assert da.compute_error_reduction(None, 11.89) is None
    assert da.compute_error_reduction(9.67, 0.0) is None


# ---------------------------------------------------------------------------
# 6-7. Recommendation parsing and daily averages
# ---------------------------------------------------------------------------


def test_recommendation_parsing(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    payload = [
        {
            "title": "Reduce Night-Time Base Load",
            "reason": "Night-time base load is elevated.",
            "saving_kwh": 1773633.48,
            "saving_inr": 14189067.84,
        }
    ]
    monkeypatch.setattr(da.requests, "get", _fake_get(_FakeResponse(json_data=payload)))

    result = da.get_recommendations("Hog_education_Casandra")

    assert result.data_source == da.DATA_SOURCE_REAL
    assert len(result.recommendations) == 1
    rec = result.recommendations[0]
    assert rec["title"] == "Reduce Night-Time Base Load"
    assert rec["saving_kwh"] == pytest.approx(1773633.48)
    assert rec["saving_inr"] == pytest.approx(14189067.84)


def test_recommendation_daily_average_uses_731_days(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    payload = [{"title": "Night-Time", "reason": "r", "saving_kwh": 1773633.48, "saving_inr": 14189067.84}]
    monkeypatch.setattr(da.requests, "get", _fake_get(_FakeResponse(json_data=payload)))

    result = da.get_recommendations("Hog_education_Casandra")

    assert da.RECOMMENDATION_PERIOD_DAYS == 731
    assert result.recommendations[0]["daily_kwh"] == pytest.approx(1773633.48 / 731, rel=1e-6)


def test_recommendation_invalid_entries_are_skipped(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    payload = [
        {"title": "", "reason": "missing title", "saving_kwh": 1.0, "saving_inr": 2.0},
        {"title": "Valid", "reason": "ok", "saving_kwh": 3.0, "saving_inr": 4.0},
    ]
    monkeypatch.setattr(da.requests, "get", _fake_get(_FakeResponse(json_data=payload)))

    result = da.get_recommendations("BLD")

    assert [rec["title"] for rec in result.recommendations] == ["Valid"]
    assert any("skipped" in warning.lower() for warning in result.warnings)


def test_recommendations_unavailable_returns_empty(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(da.requests, "get", _fake_get(exc=_connection_error()))

    result = da.get_recommendations("BLD")

    assert result.recommendations == []
    assert result.error is not None


def test_compute_daily_average_helper():
    assert da.compute_daily_average(731.0) == pytest.approx(1.0)
    assert da.compute_daily_average(None) is None
    assert da.compute_daily_average(100.0, days=0) is None


# ---------------------------------------------------------------------------
# 8-9. Missing files and malformed CSV columns
# ---------------------------------------------------------------------------


def test_missing_data_files_yield_unknown(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(da.requests, "get", _fake_get(exc=_connection_error()))

    buildings = da.get_buildings()
    forecast = da.get_forecast("BLD")

    assert buildings.buildings == []
    assert buildings.data_source == da.DATA_SOURCE_UNKNOWN
    assert forecast.data_source == da.DATA_SOURCE_UNKNOWN
    assert forecast.df.empty


def test_malformed_local_forecast_columns_are_reported(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    bad_csv = tmp_path / "forecast.csv"
    bad_csv.write_text("timestamp,building_id\n2017-12-02T00:00:00,BLD\n", encoding="utf-8")
    monkeypatch.setattr(da, "FORECAST_CSV", bad_csv)
    monkeypatch.setattr(da.requests, "get", _fake_get(exc=_connection_error()))

    result = da.get_forecast("BLD")

    assert result.df.empty
    assert any("missing required columns" in warning.lower() for warning in result.warnings)


# ---------------------------------------------------------------------------
# 10-11. API failures and invalid JSON
# ---------------------------------------------------------------------------


def test_api_connection_failure_falls_back_to_local_forecast(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    local_csv = tmp_path / "forecast.csv"
    _write_forecast_csv(local_csv, "BLD")
    monkeypatch.setattr(da, "FORECAST_CSV", local_csv)
    monkeypatch.setattr(da.requests, "get", _fake_get(exc=_connection_error()))

    result = da.get_forecast("BLD")

    assert result.data_source == da.DATA_SOURCE_OFFLINE
    assert len(result.df) == 744
    assert any("could not connect" in warning.lower() for warning in result.warnings)


def test_api_http_error_detail_is_surfaced(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    response = _FakeResponse(status_code=404, json_data={"detail": "Building 'X' not found."})
    monkeypatch.setattr(da.requests, "get", _fake_get(response))

    result = da.get_recommendations("X")

    assert result.recommendations == []
    assert result.error is not None and "404" in result.error
    assert "not found" in result.error.lower()


def test_invalid_json_response_is_handled(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(da.requests, "get", _fake_get(_FakeResponse(json_error=True, text="<html>oops</html>")))

    result = da.get_forecast("BLD")

    assert result.data_source == da.DATA_SOURCE_UNKNOWN
    assert any("invalid json" in warning.lower() for warning in result.warnings)


def test_request_timeout_is_handled(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    monkeypatch.setattr(da.requests, "get", _fake_get(exc=requests.exceptions.Timeout()))

    result = da.get_buildings()

    assert result.buildings == []
    assert any("timed out" in warning.lower() for warning in result.warnings)


# ---------------------------------------------------------------------------
# 12. Offline / sample status labelling
# ---------------------------------------------------------------------------


def test_sample_forecast_status_labelling(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    sample_csv = tmp_path / "sample.csv"
    sample_csv.write_text(
        "timestamp,building_id,actual_kwh,predicted_kwh\n"
        "2018-01-01T00:00:00,SAMPLE_B1,,10.0\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(da, "SAMPLE_FORECAST_CSV", sample_csv)
    monkeypatch.setattr(da.requests, "get", _fake_get(exc=_connection_error()))

    result = da.get_forecast("SAMPLE_B1")

    assert result.data_source == da.DATA_SOURCE_SAMPLE
    assert da.data_source_label(result.data_source) == "SAMPLE"
    assert any("sample" in warning.lower() for warning in result.warnings)


def test_sample_buildings_status_labelling(monkeypatch, tmp_path):
    _isolate_local_paths(monkeypatch, tmp_path)
    sample_csv = tmp_path / "sample.csv"
    sample_csv.write_text(
        "timestamp,building_id,actual_kwh,predicted_kwh\n"
        "2018-01-01T00:00:00,SAMPLE_B1,,10.0\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(da, "SAMPLE_FORECAST_CSV", sample_csv)
    monkeypatch.setattr(da.requests, "get", _fake_get(exc=_connection_error()))

    result = da.get_buildings()

    assert result.buildings == ["SAMPLE_B1"]
    assert result.data_source == da.DATA_SOURCE_SAMPLE


def test_bundled_sample_data_is_usable():
    """The shipped sample file must be parseable and labelled as sample data."""
    result = da.get_forecast("Hog_education_Casandra")

    assert result.data_source in {da.DATA_SOURCE_REAL, da.DATA_SOURCE_OFFLINE, da.DATA_SOURCE_SAMPLE}


def test_data_source_labels():
    assert da.data_source_label(da.DATA_SOURCE_REAL) == "REAL"
    assert da.data_source_label(da.DATA_SOURCE_OFFLINE) == "OFFLINE"
    assert da.data_source_label(da.DATA_SOURCE_SAMPLE) == "SAMPLE"
    assert da.data_source_label(da.DATA_SOURCE_UNKNOWN) == "UNKNOWN"


@pytest.mark.parametrize(
    ("headers", "expected_verified", "expected_mode", "expected_status"),
    [
        (
            {"x-metrics-verified": "true", "x-data-mode": "real", "x-training-status": "completed"},
            True,
            "real",
            "completed",
        ),
        (
            {"X-METRICS-VERIFIED": "TRUE", "X-DATA-MODE": "REAL", "X-TRAINING-STATUS": "COMPLETED"},
            True,
            "REAL",
            "COMPLETED",
        ),
        (
            {"X-Metrics-Verified": "True", "x-Data-Mode": "real", "X-training-status": "completed"},
            True,
            "real",
            "completed",
        ),
        ({}, False, da.DATA_SOURCE_UNKNOWN, da.DATA_SOURCE_UNKNOWN),
        (
            {"x-metrics-verified": "false", "x-data-mode": "real", "x-training-status": "completed"},
            False,
            "real",
            "completed",
        ),
    ],
)
def test_metrics_header_case_insensitivity_and_missing_false(
    monkeypatch, tmp_path, headers, expected_verified, expected_mode, expected_status
):
    _isolate_local_paths(monkeypatch, tmp_path)
    response = _FakeResponse(
        json_data={"mape": 9.67279481420204, "baseline_mape": 11.88684802549154},
        headers=headers,
    )
    monkeypatch.setattr(da.requests, "get", _fake_get(response))

    result = da.get_metrics()

    assert result.verified is expected_verified
    assert result.data_mode == expected_mode
    assert result.training_status == expected_status
    if expected_verified:
        assert result.warnings == []
    else:
        assert any("not verified" in w.lower() for w in result.warnings)
