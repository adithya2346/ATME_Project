# My Appliances — Catalogue, Estimation and Persistence

**Feature owner:** Member 3 (frontend, UI/UX, docs)

This document describes the **current** state of the "My Appliances" household inventory feature.

> `docs/MY_APPLIANCES.md` documents the earlier, smaller version of this feature (a five-field
> manual list held in memory only). It has been left untouched for historical reference. Where the
> two disagree, this document is the accurate description of the current implementation.

---

## 1. What the feature does

A household appliance inventory the user maintains themselves. It is a **decision-support record**,
not a monitoring system. Nothing is connected, metered or controlled.

| Capability | Status |
|---|---|
| 50-appliance catalogue (30 Basic / 20 Luxury) with 8 specified rooms | Implemented |
| Search by appliance name | Implemented |
| Filter by room and by Basic/Luxury tier | Implemented |
| Picker: add a chosen appliance to the inventory | Implemented |
| Manual add, edit, remove | Implemented |
| Optional quantity, rated power, daily usage hours | Implemented |
| Estimated daily kWh (`W × quantity × hours ÷ 1000`) | Implemented |
| Inventory summary and room-wise distribution | Implemented |
| Persistence across navigation, refresh, browser restart | Implemented (`localStorage`) |
| Truthful save-failure reporting | Implemented |
| Device connection, ON/OFF state, telemetry, automation | **Not implemented — and not claimed** |

---

## 2. The catalogue

Defined in `frontend/src/lib/applianceCatalog.ts`. An automated test asserts the exact names, the
tier split, the room distribution and the absence of any extra room.

### Basic — 30

| Room | Count | Appliances |
|---|---|---|
| Kitchen | 8 | Refrigerator, Mixer Grinder, Water Purifier (RO), Electric Rice Cooker, Induction Cooktop, Electric Kettle, Toaster, Wet Grinder |
| Drawing Room / Living Room | 4 | Television, Ceiling Fan, Wi-Fi Router, Set-Top Box |
| Bedroom | 4 | Bedside Lamp, Digital Alarm Clock, Mobile Charger, Emergency Light |
| Study Room / Home Office | 6 | Laptop, Desktop Computer, Computer Monitor, Printer, UPS, Headphones |
| Bathroom | 2 | Electric Water Heater (Geyser), Exhaust Fan |
| Balcony / Utility Area | 2 | Washing Machine, Water Pump Motor |
| Main Entrance / Common Household | 4 | Electric Doorbell, Home Inverter, Extension Board, Voltage Stabilizer |

### Luxury — 20

| Room | Count | Appliances |
|---|---|---|
| Kitchen | 5 | Dishwasher, Microwave Oven, Built-in Electric Oven, Automatic Coffee Machine, Smart Cooking Hob |
| Drawing Room / Living Room | 6 | Home Theatre System, Soundbar, Gaming Console, Projector with Projection Screen, Air Purifier, Smart Home Automation Hub |
| Bedroom | 4 | Air Conditioner, Smart Curtains, Smart Mirror, Smart Lighting Control System |
| Study Room / Home Office | 3 | 3D Printer, Network Attached Storage (NAS), Professional Video Conferencing System |
| Bathroom | 1 | Smart Toilet |
| Main Entrance | 1 | Digital Door Lock |

**The catalogue stores no rated wattage and no usage-hour default.** Each entry holds only
`id`, `name`, `tier` and `room`, and the test suite asserts exactly that. Wattage and usage remain
the user's own input.

---

## 3. Estimate, not measurement

Daily estimated energy is computed **only when rated power, quantity and usage hours are all
present**:

```
daily kWh = rated power (W) × quantity × usage hours ÷ 1000
```

- A missing input yields `null`, which the UI shows as `—`. It is never treated as `0`.
- A genuine usage of 0 hours yields `0`, which is a real statement rather than a missing value.
- The figure is labelled on screen as an estimate derived from the user's own inputs. It is not
  metered consumption and it feeds no forecast, savings figure or NILM output.

---

## 4. Storage model

| Property | Behaviour |
|---|---|
| Mechanism | `window.localStorage`, no backend and no database |
| Key | `energix_my_appliances_v1` (versioned) |
| Survives navigation | Yes |
| Survives page refresh | Yes |
| Survives browser restart | Yes |
| Survives clearing site data | No — entries are removed with the browser data |
| Private mode / storage disabled | Read falls back to an empty list; a failed write is reported on screen |

Malformed JSON, a non-array payload and individually invalid entries all degrade safely, with valid
entries retained. Because a failed write is detected, the page never reports a save that did not
happen.

---

## 5. Independence

The page takes **no props** and imports **no API client**. It is independent of the authenticated
session, the selected building, BDG2 data, forecasts, model metrics, recommendations, and the
separate **Circuit NILM** feature (`AppliancesPage.tsx`, navigation key `appliances`).

No backend change was required. Had one been needed, the contract would be recorded here rather
than implemented against another member's files.

---

## 6. Tests

| File | Tests | Covers |
|---|---|---|
| `frontend/src/tests/MyAppliances.test.tsx` | 7 | Original manual CRUD behaviour, unchanged |
| `frontend/src/tests/MyAppliancesCatalogue.test.tsx` | 11 | Catalogue picker, search, room/tier filters, estimation, persistence, save-failure |
| `frontend/src/tests/applianceCatalog.test.ts` | 15 | Exact names, 30/20 split, room distribution, no extra rooms, no stored wattage |
| `frontend/src/tests/applianceInventory.test.ts` | 24 | Formula, null handling, input validation, storage round-trip and recovery, summaries |

Run with `npm test` from `frontend/`. `frontend/src/tests/MyAppliances.test.tsx` clears
`localStorage` between tests, because the page now persists and tests must stay independent.
