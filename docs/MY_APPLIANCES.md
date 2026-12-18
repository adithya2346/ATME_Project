# My Appliances — Household Inventory Feature Guide

## 1. Overview & Separation from Circuit NILM
**My Appliances** (`/app/myAppliances`, [MyAppliancesPage.tsx](file:///c:/Users/deeks/Downloads/ATME_Project/frontend/src/pages/MyAppliancesPage.tsx)) is a client-side household appliance inventory builder inside the React SPA.

- **My Appliances:** User-managed list of owned household appliances organized across 7 rooms, with optional nameplate wattage and daily hour estimates persisted in the user's browser.
- **Circuit NILM (`/app/appliances`):** Left completely intact for causal Seq2Point CNN whole-home circuit disaggregation (`kitchen_submeter`, `laundry_submeter`, `hvac_water_heater`) on eligible `<=60s` meter data.
- **Independence:** My Appliances does not read or alter BDG2 datasets, facility forecasts, optimization recommendations, or electricity tariff/currency settings.

---

## 2. Implemented Features

### Stage A — Canonical 50-Item Catalogue ([catalogue.ts](file:///c:/Users/deeks/Downloads/ATME_Project/frontend/src/features/myAppliances/catalogue.ts))
- Exactly **50** unique appliances (**30 Basic**, **20 Luxury**) mapped across **7 rooms** in fixed display order:
  1. `Kitchen` (8 Basic, 5 Luxury)
  2. `Drawing Room / Living Room` (4 Basic, 6 Luxury)
  3. `Bedroom` (4 Basic, 4 Luxury)
  4. `Study Room / Home Office` (6 Basic, 3 Luxury)
  5. `Bathroom` (2 Basic, 1 Luxury)
  6. `Balcony / Utility Area` (2 Basic, 0 Luxury)
  7. `Main Entrance / Common Household` (4 Basic, 1 Luxury)
- Each item uses an immutable kebab-case `id`, exact display `name`, `category`, default `roomId`, and a verified `lucide-react` icon (`ApplianceIcon.tsx`) with generic `Plug` fallback. All UI counts (`50`, `30`, `20`, `selected`) are dynamically computed.

### Stage B — Select Your Home Appliances Grid & Strict Validation ([CatalogueBrowser.tsx](file:///c:/Users/deeks/Downloads/ATME_Project/frontend/src/features/myAppliances/components/CatalogueBrowser.tsx), [ConfigurePanel.tsx](file:///c:/Users/deeks/Downloads/ATME_Project/frontend/src/features/myAppliances/components/ConfigurePanel.tsx))
- **Multi-Column Checkbox Layout:** Renders `"Select Your Home Appliances"` with two sections (`Basic Appliances (30)` followed by `Luxury Appliances (20)`) visible through normal page scrolling (3 columns desktop, 2 columns tablet, 1 column mobile) with circular checkboxes, exact names, reference wattages (`referencePowerW`), live counters (`Total appliances`, `Selected`, `Reference load`), `Select All`, and `Clear Selection`. Also embedded inline inside Virtual Smart Meter (`VirtualSmartMeterPage.tsx`) via `Select Appliances (50)`.
- **Confirmation & Customization:** Reference wattages remain estimates (`Ref. est.`) and require explicit user confirmation (`Confirm Reference Wattages` modal) or per-item customization (`Edit`) before applying to inventory kWh calculations and Virtual Smart Meter switches (`Confirmed` / `Custom`).
- **Per-Item Configuration:** Quantity (`1–99` positive integer), editable room (`ROOMS`), optional `ratedPowerW` (`0–100,000 W` with `Use ref` helper and nameplate tooltip), and optional `dailyUsageHours` (`0–24 h/day`).
- **Validation:** Missing optional inputs remain `undefined` (never coerced to `0`); non-integer quantities, negatives, `NaN`, or out-of-range numbers produce inline `aria-describedby` errors without overwriting valid saved state.
- **Clear / Reset:** Protected by an accessible in-app confirmation modal (`role="dialog"`, Escape support; no `window.confirm`).

### Stage C — Browser Storage & Account Isolation ([storage.ts](file:///c:/Users/deeks/Downloads/ATME_Project/frontend/src/features/myAppliances/storage.ts))
- Persisted under `"energix.myAppliances"` (when authenticated via `App.tsx`, scoped per signed-in user as `"energix.myAppliances:<org_id>:<user_id>"` so switching users on a shared browser does not expose another user's household list).
- Schema `{ version: 1, savedAt, items }`, wrapped in `try/catch` to handle disabled storage, malformed JSON, unsupported versions, and tampered items without crashing.

### Stage D — Home Inventory Summary & Conservative Estimates ([InventorySummarySection.tsx](file:///c:/Users/deeks/Downloads/ATME_Project/frontend/src/features/myAppliances/components/InventorySummarySection.tsx))
- Formula applied **only when both `ratedPowerW` and `dailyUsageHours` exist**:
  - `Daily (kWh/day) = (ratedPowerW * quantity * dailyUsageHours) / 1000`
  - `Monthly (kWh/mo, 30-day assumption) = Daily * 30`
  - `Annual (kWh/yr, 365-day assumption) = Daily * 365`
- Items lacking either value display `"needs power and hours"` and are excluded from totals, with exact excluded item counts surfaced in the UI.
- Displays energy in **kWh only** (no invented tariff rates or silent currency conversions) and labels all estimates as user-input based, not measured.

### Stage E — Monitoring Readiness Architecture
- Every selected appliance displays `"Not connected"` alongside read-only readiness state legend (`Selected`, `Not connected`, and future inactive placeholders `Connected`, `Telemetry available`, `Automation supported`).
- Future telemetry fields (`deviceId`, `connectionStatus`, `lastCommunicationAt`, `powerWatts`, `cumulativeKwh`, `telemetryAvailable`, `automationSupported`) exist strictly as nullable TypeScript fields and are never rendered as live numbers, switches, or ON/OFF states.
- Automation/alerts display static notice `"Coming later — requires a connected device and backend integration"`. See [MY_APPLIANCES_BACKEND_CONTRACT.md](MY_APPLIANCES_BACKEND_CONTRACT.md) for the proposed backend schema and API contract.

---

## 3. Current Limitations
1. **Browser-Local Only:** Inventory data is saved only in the user's current browser (`localStorage`), not synced to PostgreSQL or across devices.
2. **Auth Shell Requirement:** Inside the full SPA (`App.tsx`), workspace navigation routes including `/app/myAppliances` require an active signed-in session; standalone rendering requires no backend calls.
3. **Nameplate Estimates Only:** Daily/monthly/annual kWh values assume steady constant use at user-entered wattage over 30-day months and 365-day years — not real smart-plug telemetry or duty-cycle metering.
