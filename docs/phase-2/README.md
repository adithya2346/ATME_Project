# Phase 2 · My Appliances

A single account-scoped VirtualMeterProvider now owns each group's configuration, power state and session energy. My Appliances, the virtual meter and Overview read that same state. No preset appliances are injected. The original room catalogue and usage estimates are available under Room catalogue and energy estimates.

## Interaction and assumptions

- Add, edit, filter and remove virtual appliances. Switches affect only simulation. An amber warning appears when the configured group limit is exceeded. No automatic shutoff occurs.
- The existing storage format supports one group per catalogue type. Set the quantity for identical appliances. The group shares one room, name and switch. Rated watts and optional limits are entered per unit and multiplied by quantity.
- Names, ratings, limits, rooms, quantities and optional daily usage are stored in this browser by organization and user. Configuration survives reload. New sessions start with switches off. The room catalogue can still save an incomplete estimate. Add a positive rating to enable its switch.
- The simulator starts when the meter opens. Paused switches show nominal load. Running loads vary around the rating within a five percent range. Session energy sums each one-second simulated reading in Wh. This is separate from usage estimates and physical telemetry.
- Group ratings in the editor are capped at 100,000 W. Readings outside the API's supported power or current range are skipped. This phase does not change the backend, AI models or WebSocket protocol.

## Files

Under frontend/src, App.tsx and components/AppShell.tsx connect the account and navigation. context/VirtualMeterContext.tsx and types/virtualMeter.ts hold the shared state. The myAppliances feature adds components/DeviceControls.tsx and components/devices.css and updates catalogue.ts, types.ts, validation.ts, storage.ts and components/InventorySummarySection.tsx. MyAppliancesPage, VirtualSmartMeterPage and OverviewPage consume the shared data. Tests cover the existing room guide, a seeded virtual meter and the new SharedMeter workflow.

## Verification

From frontend, npm run lint, npx tsc --noEmit and npm run build passed. npm test -- --run passed all 61 tests across 21 files. Edge confirmed no horizontal overflow at the four listed widths, a warning without automatic shutoff, [session energy on the meter](meter390.png), a switch change reflected on return to inventory and five groups restored after deleting one of six and reloading.

## Screenshots

The browser test used an isolated account fixture and entered six example groups through the UI. No sample data ships in production. Captures show [empty inventory](empty.png), [1440 × 900](devices1440.png), [1366 × 768](devices1366.png), [768 × 1024](devices768.png), [390 × 844](devices390.png) and [the mobile editor](edit390.png). Inventory captures include the full page. Real server acknowledgement and reconnect behavior remain for Phase 3.

