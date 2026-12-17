# ENERGIX AI 3.0 — Part B (Appliance Intelligence / NILM) Verification & Release Gate

**Status:** PASSED (with documented external dataset blocks)  
**Date:** 2026-12-17  
**Branch:** `feat/energix-universal-intelligence`  

---

## 1. NILM Dataset Acquisition & Honest Access Status (Phase B1)

| Dataset | License | Access Status | Observed Result |
|---|---|---|---|
| `uci_household_power_nilm` (UCI ID 235) | CC BY 4.0 | **VERIFIED** | `2,075,259` 1-minute rows (`2,049,280` valid submeter rows), `2006-12-16T16:24:00Z` to `2010-11-26T20:02:00Z`, 3 physical circuit submeters (`Sub_metering_1` Kitchen, `Sub_metering_2` Laundry/Fridge, `Sub_metering_3` Electric Water Heater & AC) + aggregate `Global_active_power`. |
| `uk_dale` (UK-DALE) | CC BY 4.0 (CEDA Login Required) | **BLOCKED** | `HTTP 401 Unauthorized` on API README; archive URLs redirect to CEDA EDC login portal (`https://data.ceda.ac.uk/edc`). No credentials available; zero auth bypass attempted. |
| `redd` (MIT REDD) | MIT REDD Academic | **BLOCKED** | `http://redd.csail.mit.edu/` timed out; Zenodo direct mirror returned `HTTP 403 Forbidden`. |
| `refit` (REFIT Clean) | CC BY 4.0 | **BLOCKED** | Direct Strathclyde CSV file URL returned `HTTP 403 Forbidden`. |

---

## 2. Signal Preprocessing & Leakage Controls (Phase B2)

- Unit standardization verified across `W`, `kW`, `Wh/min`, and `kWh/min`.
- Resolution guard (`normalize_high_freq_series`) explicitly rejects sampling intervals `> 60s` with `InsufficientResolutionError("INSUFFICIENT_RESOLUTION: ...")`.
- Chronological split enforces a 120-minute boundary exclusion gap (`2 * window_size`):
  - Train: `1,452,681` rows (`2006-12-16` to `2009-09-20`) — scaler (`mean=1086.4939W`, `std=1090.5434W`) fitted strictly on train split.
  - Validation: `311,169` rows (`2009-09-20` to `2010-04-24`).
  - Test: `311,169` rows (`2010-04-24` to `2010-11-26`).
- Causal windowing (`window_size=60`, `causal_lookahead_minutes=0`) verified by future-mutation unit test (`test_chronological_nilm_split_has_gap_and_strictly_causal_windows`).

---

## 3. Model Training & Out-of-Sample Evaluation (Phase B3)

All results below are measured strictly on `298,642` valid contiguous 1-minute points in the untouched chronological test split (`nilm/artifacts/nilm_evaluation.json`):

| Circuit / Aggregate Metric | Empirical Baseline | CausalSeq2PointCNN (`nilm_seq2point_cnn_v1`) |
|---|---:|---:|
| Macro MAE (W) | `103.4138 W` | **`70.7554 W`** (-31.6% error) |
| Macro ON/OFF F1 | `0.5174` | **`0.5335`** |
| `hvac_water_heater` MAE / F1 / SAE | `177.0416 W` / `0.8284` / `0.1274` | **`111.3010 W` / `0.8998` / `0.000518`** |
| `kitchen_submeter` MAE / F1 / SAE | `58.4587 W` / `0.4971` / `0.3239` | **`42.1825 W` / `0.5200` / `0.4285`** |
| `laundry_submeter` MAE / F1 / SAE | `74.7412 W` / `0.2265` / `0.0577` | `58.7829 W` / `0.1807` / `0.6925` |
| Energy Conservation Violations | `0` | **`0`** |
| Mean Unallocated Residual Share | `0.5529` | **`0.5490`** |
| CPU Inference Latency (ms / 1k pts) | `1.5848 ms` | `10.2531 ms` |

**Honest Limitations Disclosed:**
1. Trained and evaluated chronologically on 1 residential household (UCI ID 235); cross-house generalization is unverified because UK-DALE, REDD, and REFIT were inaccessible.
2. `laundry_submeter` exhibits low recall (`0.1112`) and `F1` (`0.1807`) at 1-minute resolution without plug-level training data and should be interpreted strictly as a coarse circuit signal.
3. All predictions carry `is_measured = false` and report explicit `unallocated_residual_w = max(0, aggregate_w - sum(submeters_w))`.

---

## 4. PostgreSQL Schema, API & Frontend Integration (Phases B4–B7)

- **Alembic Migration:** `0002_part_b_nilm` applied cleanly on `0001_initial_part_a` (`appliance_types`, `appliances`, `nilm_model_versions`, `nilm_inference_runs`, `appliance_predictions`, `appliance_events`).
- **Automated Tests:** `tests/test_nilm_part_b.py` -> **7/7 passed** against live PostgreSQL 16 (unit conversions, causality, float64 physical energy conservation, resolution guard `422 INSUFFICIENT_RESOLUTION`, domain applicability guard, cross-org `403` isolation, and full NILM inference + persistence).
- **Live Browser Verification (Chrome DevTools):**
  - Hourly Education building (`QA_EDU_HOURLY`, 3600s) displays `INSUFFICIENT_RESOLUTION` block banner with Run action disabled.
  - Residential 1-Minute building (`QA_RES_1MIN`, 60s meter) transitioned to `ELIGIBLE`, registered appliance (`POST /api/v1/appliances` `201`), ran `CausalSeq2PointCNN` on authentic 180-minute UCI ID 235 benchmark slice (`POST /api/v1/nilm/inference` `201`), persisted `121` 1-min predictions & events, rendered KPIs (`2.5495 kWh` aggregate / `1.246 kWh` disaggregated / `1.3035 kWh` unallocated residual), `NILM ESTIMATE (is_measured=false)` badge, circuit chart (`W`), and recommendations cleanly.
