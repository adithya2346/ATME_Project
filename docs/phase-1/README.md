# Phase 1 · Authentication, navigation and Overview

The redesigned screens use an original contour illustration, a custom line drawing of a metered home, Geist typography and the emerald palette. A setup button opens onboarding. More tools preserves secondary routes. Authentication retains the requested URL, including direct meter links, and sign-out unmounts the simulation.

## Screenshots of the production build

| Viewport | Sign in | Overview |
| --- | --- | --- |
| 1440 × 900 | [Desktop](auth1440.png) | [Desktop](overview1440.png) |
| 1366 × 768 | [Laptop](auth1366.png) | [Laptop](overview1366.png) |
| 768 × 1024 | [Tablet](auth768.png) | [Tablet](overview768.png) |
| 390 × 844 | [Mobile](auth390.png) | [Mobile](overview390.png) |

Additional mobile views include [registration](register390.png) and [navigation](navigation390.png).

Edge used test-only network interception to exercise a signed-out state and an empty workspace called Preview User. No credentials were submitted. The screenshots show the existing simulator’s default capacity. No sample readings or AI results were added to the production bundle.

## Changes under frontend/src

- App.tsx, components/AppShell.tsx and components/AuthScreen.tsx handle protected navigation, sign-in, registration, session lifecycle, profile, setup guide and notifications.
- components/EnergyKit.tsx, home.svg, energy.css, index.css and main.tsx supply visual assets, theme, reusable controls and layouts.
- pages/OverviewPage.tsx uses the existing meter, weather, forecast and building data. Session kWh comes from the simulator's sum of watts over one-second simulation steps divided by 3,600,000.
- lib/apiCore.ts signals authenticated HTTP 401 responses to the workspace.
- tests/App.test.tsx, tests/Workflows.test.tsx and tests/setup.ts cover password visibility, session expiry, direct meter links, explicit onboarding and native dialog behavior in jsdom.

## Verification

From frontend, npm run lint, npx tsc --noEmit and npm run build passed. npm test -- --run passed 60 tests in 20 files. The onboarding test now opens the guide explicitly and allows four seconds for the lazy benchmark, matching other route tests. Edge verified the password toggle, registration mode, Escape dismissal of the mobile drawer and horizontal bounds at each listed viewport.

## Scope and limitations

The reference is the Phase 0 design study. Existing secondary pages keep their internal layouts for later phases. Native controls and dialogs share CSS. The overview chart shows recent simulation ticks. Time filters and improved socket delivery handling remain Phase 3 work. Notifications are session-only. Appliance inventory and simulator state remain separate pending Phase 2. No FastAPI, database or AI model changes were made. No new backend changes are needed for this phase. See the [audit](../frontend-audit.md) for future decisions.

Live authentication, database persistence, WebSocket delivery and model execution were not tested against a running service. The direct meter screen now requires sign-in.

