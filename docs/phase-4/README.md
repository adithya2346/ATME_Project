# Phase 4 · Power limits and notifications

Set a whole-watt limit from Overview, Virtual Smart Meter or Settings. The existing 4,000 W default applies until a limit is saved. Accepted values range from 1 to 100,000 W. The meter marks loads from 80% through 100% as near the limit. Only a load above 100% triggers an overload.

## How alerts behave

- A sustained overload opens a review after 1.5 seconds. The review ranks active groups by current virtual watts and shows the excess. Switch off affects only the selected virtual group. Nothing is automatically turned off.
- Acknowledgement silences that incident. Snooze pauses popups for ten minutes across the current session. The warning remains accessible from the banner and bell. Returning to 97% or lower for 1.5 seconds resets the overload. A recovery between 97% and 100% resets it after 12 seconds. Near-limit alerts rearm at 77%.
- The inbox tracks warnings, recoveries, group limits, socket connections and failures. An unusual-consumption notice requires an affirmative result from the existing live anomaly analysis. Model results with identical event timestamps are deduplicated.
- Capacity, the latest 50 alerts and read status use browser storage scoped to the signed-in organization and user. They do not sync across devices. A storage failure leaves session-only state and a visible warning. No FastAPI, database or model changes were made.

## Screenshots

| Screen | Captures |
| --- | --- |
| Overload review | [1440 × 900](overload1440.png) · [1366 × 768](overload1366.png) · [768 × 1024](overload768.png) · [390 × 844](overload390.png) |
| Power limit | [Edit limit](limit.png) |
| Notifications | [Desktop](inbox.png) · [Mobile during snooze](inbox390.png) |

Edge ran the production frontend with an isolated account fixture, six virtual groups, the existing FastAPI meter router and a temporary readings store. The test disabled automatic analysis. The model alert was tested with a unit fixture. Live model execution and production authentication were outside this check.

The browser rejected a zero limit, accepted 1,200 W and showed the highest load first. Acknowledging and snoozing preserved switch states. Selecting the bedroom AC removed its load while the light stayed on. Marking all read updated the bell. Reloading retained the limit and alert history. All four tested widths fit without horizontal scrolling.

## Implementation

From frontend, npm test -- --run passed all 67 tests in 23 files. npm run lint, npx tsc --noEmit and npm run build each exited successfully. git diff --cached --check also passed.

Files under frontend/src include new alerts.css, components/AlertCenter.tsx, hooks/useMeterAlerts.ts and tests/PowerAlerts.test.tsx. Integration changes cover components/AppShell.tsx, components/MeterAnalytics.tsx, context/VirtualMeterContext.tsx, types/virtualMeter.ts, pages/OverviewPage.tsx, pages/SettingsPage.tsx and pages/EnergyIntelligencePage.tsx.

