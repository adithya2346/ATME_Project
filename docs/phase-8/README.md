# Phase 8 · Reports, Settings, Accessibility & Performance Polish

Completed Reports and Settings alongside WCAG 2.2 AA accessibility hardening and React rendering/bundle optimization across the redesigned dark ENERGIX UI.

## Reports & Settings Implemented

- **Reports (`ReportsPage.tsx`):** Added `Appliance Usage & Cost Estimate Breakdown` supporting configurable windows (`1d`, `7d`, `30d`, `session`), explicit ISO currency selection (`INR`, `USD`, `EUR`, `GBP` with locale formatting and zero silent conversion), custom tariff rates, UTC date labels, missing-input exclusion (`Needs power & hours` rather than zeroing), formula-safe CSV breakdown export (`Export Breakdown CSV`), print-clean PDF output (`@media print` hiding rail/toolstrip), and `AbortController` + building-switch cancellation on `Assemble Report`.
- **Settings (`SettingsPage.tsx`, `preferences.ts`, `App.tsx`):** Unified Location & Weather override inside Settings, Power Limit configuration, building-scoped Tariff & Carbon configuration, per-account browser-local `Display Units & Notification Preferences` (`W·kWh` / `kW·kWh` and 4 alert category toggles), Organization API Key issuance with in-flight guard, and honest disclosure of backend auth limitations for self-service password rotation.

## Accessibility & Performance Hardening

- **WCAG 2.2 AA (`a11y-architect` audit fixes):**
  - Added `--control-border: #3F7669` (`> 3:1` non-text contrast against `#07110F`/`#0D1C1B`) on form inputs, selects, and textareas in `index.css`.
  - Fixed visible-label parity across Reports and Settings controls (SC 2.5.3), added `<caption>` and `<th scope="col">` semantics to report and live/CSV tables, replaced `<Eyebrow>` cards with proper `<h2>` headings in `LiveSmartMeterPanel.tsx`, prevented Tab focus landing on hidden `<input type="file">`, and eliminated nested live-region alerts.
- **Performance & Resilience (`performance-optimizer` audit fixes):**
  - Isolated 1-Hz `useOptionalVirtualMeter()` subscriptions inside `LiveModeContainer` (`EnergyIntelligencePage.tsx`) and `ApplianceBreakdownSection` (`ReportsPage.tsx`), and wrapped `ConsumptionPage` and `RechartsEnergyChart` in `React.memo`.
  - Lazy-loaded `LiveSmartMeterPanel`, `ForecastResultSection`, `NilmResultSection`, and `csvAnalyzer` (`EnergyIntelligencePage` initial chunk reduced from `91.57 kB` to `38.99 kB`).
  - Hardened `useLiveAiPipeline.ts` against cancel-then-restart races using monotonic `runIdRef`, moved ref sync out of render into `useEffect`, added `csvInspect.worker.ts` `try/catch` + `onmessageerror` handling, memoized `ForecastResultSection` chart data, and flattened `.glass-panel` shadows on viewports `<= 639px`.

## Browser Checks & Captures

Verified in headless Microsoft Edge against `vite preview` (production bundle) with isolated fixture metadata (`auth/me`, `tariffs`) and seeded `My Appliances` items. Console errors: `0`. Failed requests: `0`. Horizontal overflow (`scrollWidth <= clientWidth`): none across `1440×900`, `1366×768`, `768×1024`, and `390×844`.

| Screen | Captures |
| --- | --- |
| Reports & Appliance Breakdown | [1440 × 900](reports1440.png) · [1366 × 768](reports1366.png) · [768 × 1024](reports768.png) · [390 × 844](reports390.png) |
| Settings & Preferences | [1440 × 900](settings1440.png) · [390 × 844](settings390.png) |

## Verification

- `npm run lint` passed (`0` errors).
- `npm test -- --run` passed `81` tests across `27` files (including 2 new tests in `src/tests/ReportsAndSettings.test.tsx`).
- `npm run build` passed (`6.25s`) and `npx tsc --noEmit` passed (`0` errors).
