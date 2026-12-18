# Phase 6 · Energy Intelligence (Live Smart Meter Sequential AI)

Live Smart Meter mode and CSV mode remain isolated with separate state in Energy Intelligence (`EnergyIntelligencePage.tsx`). Switching between modes preserves each mode's state without mixing inputs, step statuses, or outputs.

## Sequential Pipeline Contract

- **Order:** `Forecasting -> NILM -> Anomaly`. Step 2 starts only after Step 1 completes; Step 3 starts only after Step 2 completes.
- **Additive per-step endpoints:** `POST /api/v1/virtual-meter/analyze/{step}` (`forecasting`, `nilm`, `anomaly`) refactored out of `analyze_virtual_meter_readings` in `universal/virtual_meter.py` and `api/virtual_meter_routes.py`. Existing `POST /api/v1/virtual-meter/analyze` and `/api/v1/virtual-meter/ws` callers remain intact.
- **Minimum window:** `10` buffered readings (`min_window_readings` reported by `GET /api/v1/virtual-meter/health`). Execution stays blocked with guidance until the buffered window reaches 10 readings.
- **Cadence & concurrency:** Manual execution or optional fixed `60` second auto-cadence (never per-reading). A client-side in-flight ref prevents overlapping runs.
- **Timeout & cancel:** `25` second per-step `AbortController` timeout. Cancelling stops client waiting, resets the active `running` step to `waiting`, preserves earlier completed outputs, and discloses that in-flight backend work may finish on the server.
- **Failure policy:** Stop pipeline on step failure, mark only the failing step `Failed` with error details, leave downstream steps `Waiting for data`, and preserve earlier completed step cards.
- **Step states:** `Waiting for data`, `Running...`, `Completed`, and `Failed`, each paired with icon + text, UTC update timestamp, and buffered point count. NILM predictions remain clearly badged `Estimated (non-measured)`.

## Browser Checks & Captures

Verified in headless Microsoft Edge against `vite preview` (production bundle) proxying live `/api/v1/virtual-meter/*` requests to Uvicorn FastAPI (`12` seeded readings) with non-meter workspace metadata (`/api/v1/auth/me`, `/buildings`, `/meters`, `/datasets`, `/models`, `/tariffs`, `/health`) fulfilled by an isolated CDP session fixture because local PostgreSQL was offline. Console errors: `0`. Failed network requests: `0`. Horizontal overflow (`scrollWidth <= clientWidth`): none across all four widths.

| Viewport / View | Captures |
| --- | --- |
| Live input & window summary (`1440 × 900`) | [1440 × 900](live1440.png) |
| Sequential Step 1–3 outputs (`1440 × 900`) | [1440 × 900 Results](live1440-results.png) |
| Compact & mobile (`1366 × 768`, `768 × 1024`, `390 × 844`) | [1366 × 768](live1366.png) · [768 × 1024](live768.png) · [390 × 844](live390.png) |

## Verification Commands & Files

- Backend: `model\.venv\Scripts\python.exe -m pytest tests/test_virtual_smart_meter.py -q` — `3 passed` (including sequential step order and `< 10` reading `422` enforcement). Full PostgreSQL suite was not run (PostgreSQL stopped).
- Frontend: `npm run lint` passed, `npm test -- --run` passed `74` tests across `25` files (including `src/tests/LiveEnergyIntelligence.test.tsx`), `npm run build` passed, and `npx tsc --noEmit` passed.
- Changed files:
  - Backend (additive): `universal/virtual_meter.py`, `api/virtual_meter_routes.py`, `tests/test_virtual_smart_meter.py`
  - Frontend: `frontend/src/types/virtualMeter.ts`, `frontend/src/hooks/useLiveAiPipeline.ts`, `frontend/src/components/energy-intelligence/LiveSmartMeterPanel.tsx`, `frontend/src/pages/EnergyIntelligencePage.tsx`, `frontend/src/components/RechartsEnergyChart.tsx`, `frontend/src/tests/LiveEnergyIntelligence.test.tsx`
  - Docs: `docs/phase-6/README.md` + screenshots
