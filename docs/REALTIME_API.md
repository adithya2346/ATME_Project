# ENERGIX AI — Real-Time & Replay API Reference

All historical read-only endpoints (`/`, `/buildings`, `/forecast`, `/metrics`, `/recommendations`, `/summary`) remain backward compatible.

## Authentication & Request Safety

Protected write/control endpoints require header `X-API-Key: <ENERGIX_API_KEY>`:
- Returns `503 Service Unavailable` when `ENERGIX_API_KEY` is unconfigured and `ENERGIX_LOCAL_DEV_OVERRIDE` is `false`.
- Returns `401 Unauthorized` when missing or mismatched.
- API-key authentication alone is intended for controlled deployments behind TLS/reverse proxies and is **not** a full multi-tenant production identity architecture.

CORS allows `GET`, `POST`, and `OPTIONS` for configured local origins (`ENERGIX_ALLOWED_ORIGINS` / `ENERGIX_CORS_ORIGINS`, rejecting wildcard `*`).

## Endpoints

### `POST /readings` (Auth required)
Content-Type: `application/json`. Accepts `{"readings": [...]}`, `[...]`, or single object:
```json
{
  "readings": [
    {
      "building_id": "Hog_education_Casandra",
      "timestamp": "2026-12-17T10:00:00Z",
      "kwh": 642.5,
      "temp_c": 11.2,
      "source": "synthetic_cli_test",
      "quality_flag": "test_data"
    }
  ]
}
```
Response (`200 OK`):
```json
{"mode": "live", "received": 1, "inserted": 1, "updated": 0, "duplicates": 0, "rejected": 0, "buildings": ["Hog_education_Casandra"], "warnings": []}
```

### `POST /readings/csv?building_id=<optional>` (Auth required)
Content-Type: `text/csv`, `application/csv`, or `text/plain`. Required CSV columns: `timestamp,kwh` (plus `building_id` unless passed as query parameter). Optional: `temp_c,source,quality_flag`.

### `GET /readings/latest?building_id=...&mode=live|replay&limit=168`
Returns latest persisted readings with both `timestamp_utc` and `timestamp_local`, `revision`, `received_at_utc`, `available_at_utc`, and `source`.

### `POST /forecast/run` (Auth required)
Triggers immutable versioned day-ahead forecast generation for a specified `building_id` (or all applicable buildings) and `mode` (`live` | `replay`). Optional `origin` ISO UTC/offset string; defaults to latest eligible `23:00` local origin. Returns `409 Conflict` if no telemetry arrived before `origin_utc`.

### `GET /forecast/latest?building_id=...&mode=live|replay`
Returns `{mode, building_id, run, points}` (24 hourly predictions with matched `actual_kwh` when observed). Returns `404` when no forecast run has been issued yet in that mode.

### `GET /forecast/history?building_id=...&mode=live|replay&limit=50`
Returns versioned run audit history (`run_id`, `version`, `forecast_origin_local`, `target_date_local`, `input_fingerprint`, `model_artifact`, `model_training_cutoff`, `degraded`, `status`, `trigger`).

### `GET /status?mode=live|replay`
Returns database health, model load status (`model_loaded`, `evaluation_model_loaded`), `simulated_time_utc`, `overall_health`, and per-building freshness (`health_state`, `freshness_minutes`, `history_hours`, `data_source`, `degraded_reason`).

### `GET /metrics/rolling?mode=replay|live&building_id=<optional>`
Returns dynamically matched accuracy (`evaluated_points`, `mape_points`, `mae`, `rmse`, `mape`, `baseline_mae`, `baseline_rmse`, `baseline_mape`, `relative_mape_reduction_pct`, `is_out_of_sample`, `model_artifact`, `note`). Zero-valued actuals are excluded from MAPE denominators (`mape_points`).

### `GET /recommendations/latest?building_id=...&mode=live|replay`
Dynamically runs the four optimization rules over the latest 30-day DB window + latest forecast run, reporting analysis timestamps, illustrative tariff/carbon factors (`₹8.00/kWh`, `0.71 kg CO2/kWh`), and `0.0 kWh / ₹0.00` for flat-tariff peak shifting.

### Replay Controls (`/replay/...`)
- `GET /replay/status` (Read-only)
- `POST /replay/start` (Auth required): `{"speed": 24.0, "start_date": "2017-12-01", "end_date": "2017-12-31"}`
- `POST /replay/pause` (Auth required)
- `POST /replay/resume` (Auth required)
- `POST /replay/step` (Auth required): `{"steps": 24, "speed": 24.0}`
- `POST /replay/reset` (Auth required)
