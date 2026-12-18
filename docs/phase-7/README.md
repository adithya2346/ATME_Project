# Phase 7 · Energy Intelligence (CSV Mode & Client Data-Quality Validation)

CSV mode in Energy Intelligence (`EnergyIntelligencePage.tsx`) remains isolated from Live Smart Meter mode while adding safe client-side parsing via **Papa Parse** and a dedicated Web Worker for large files.

## Input Contract & Data-Quality Report

- **Upload limits & schema (aligned with `universal/energy_pipeline.py`):** Max `5 MB` file size, max `120,000` data rows, `.csv` extension, at least 2 valid chronological rows, and hourly or finer cadence (`<= 3,600s`).
- **Required columns:** Timestamp (`timestamp_utc`, `timestamp`, `datetime`, `time`, or paired `Date + Time`) and consumption (`energy_kwh`, `kwh`, `consumption_kwh`, `kwh_consumed`, `global_active_power`, `power_kw`, `kw`, `power_w`, `watts`, `w`, `value`). Paired `Date + Time` takes priority over standalone `time`.
- **Web Worker offload:** Files `>= 256 KB` run `analyzeCsvText` inside `src/workers/csvInspect.worker.ts` (built as `csvInspect.worker-*.js`) with cancellation support and automatic main-thread fallback if Web Workers are unavailable.
- **Data-Quality Report & Controls:** Displays `Valid Rows`, `Sampling Interval` (representative lower-middle positive delta so isolated gaps do not misclassify hourly data), `Missing / Invalid`, `Duplicate Timestamps`, `Time Gaps`, UTC span, parser mode (`Papa Parse (Web Worker)` vs `Papa Parse (Direct)`), a 5-row preview table, and a `Clear CSV` reset control. Negative readings and coarse cadences (`> 3,600s`) are blocked before upload.

## Browser Checks & Captures

Verified in headless Microsoft Edge against `vite preview` (production bundle) using a 9,001-row (`306,067` byte) 1-minute CSV with 1 duplicate timestamp and 1 gap to exercise the compiled Web Worker chunk (`Papa Parse (Web Worker)`), while non-CSV workspace metadata endpoints used an isolated CDP fixture. Live server `/api/v1/energy/analyze` model execution requires PostgreSQL and was outside this frontend browser check. Console errors: `0`. Failed requests: `0`. Horizontal overflow (`scrollWidth <= clientWidth`): none at `1440×900`, `1366×768`, `768×1024`, or `390×844`.

| View | Captures |
| --- | --- |
| Upload form & validation badge (`1440 × 900`) | [1440 × 900](csv1440.png) |
| Data-Quality Report & 5-row preview (`1440 × 900`) | [1440 × 900 Quality](csv1440-quality.png) |
| Compact & mobile (`1366 × 768`, `768 × 1024`, `390 × 844`) | [1366 × 768](csv1366.png) · [768 × 1024](csv768.png) · [390 × 844](csv390.png) |

## Verification & Files

- `npm run lint` passed (`0` errors).
- `npm test -- --run` passed `79` tests across `26` files (including 5 new tests in `src/tests/CsvAnalyzer.test.tsx`).
- `npm run build` passed (`5.17s`, emitting dedicated `csvInspect.worker-C-gUKBwK.js` Web Worker chunk) and `npx tsc --noEmit` passed (`0` errors).
- Dependencies added: `papaparse` and `@types/papaparse` (`npm audit` reported 0 vulnerabilities).
- Changed files:
  - `frontend/package.json`, `frontend/package-lock.json`
  - `frontend/src/types/energyAnalysis.ts`, `frontend/src/lib/csvAnalyzer.ts`, `frontend/src/lib/csvPreview.ts`, `frontend/src/workers/csvInspect.worker.ts`
  - `frontend/src/components/energy-intelligence/AnalysisInputForm.tsx`, `frontend/src/pages/EnergyIntelligencePage.tsx`
  - `frontend/src/tests/CsvAnalyzer.test.tsx`
  - `docs/phase-7/README.md` + screenshots
