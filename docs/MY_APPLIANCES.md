# My Appliances — Household Inventory

**Owner:** Member 3 (frontend, UI/UX, documentation)
**Status:** Implemented — frontend only, session only
**Location in app:** Navigation → *Energy* group → **My Appliances**

> This feature handles **user-entered** values only. Nothing in it is measured, metered,
> verified, inferred or transmitted.

---

## 1. What this feature is

A standalone household appliance inventory that the user maintains by hand. It supports
adding, editing and removing entries. Each entry records what the user chose to type —
never a default the system supplied.

It is reached from a new navigation item, **My Appliances**, registered in the *Energy* group.

## 2. What this feature explicitly is not

| Not | Why it matters |
|---|---|
| Not measured data | Values are typed by the user. Nothing is read from a meter. |
| Not connected to the selected facility | It takes no props and reads no building state. |
| Not connected to BDG2 data, forecasts, model metrics or recommendations | It never calls the API and has no access to those results. |
| Not part of the existing **Circuit NILM** feature | The `appliances` nav key and `AppliancesPage.tsx` are untouched. |
| Not connected to any device | There is no telemetry, no device state, no monitoring and no automation. |
| Not persisted | Entries live in browser memory for the session and are lost on reload. |

## 3. Data model

Every field except the internal `id` is nullable. A field the user leaves blank stays `null`;
it is **never** coerced to `0` or to any assumed value.

| Field | Type | Nullable | Notes |
|---|---|---|---|
| `id` | `string` | No | Generated per entry as `appliance-<n>`; not user-visible. |
| `name` | `string \| null` | Yes | Free text. |
| `category` | `string \| null` | Yes | Free text — no taxonomy is imposed, so no category is invented. |
| `rated_power_w` | `number \| null` | Yes | The user's own figure. No wattage is ever defaulted or pre-filled. |
| `quantity` | `number \| null` | Yes | Whole number, `1` or more when supplied. |
| `notes` | `string \| null` | Yes | Free text. |

## 4. Behaviour

| Action | Result |
|---|---|
| Add | Appends a new entry from the form. An entirely blank entry is allowed rather than fabricating values. |
| Edit | *Edit* loads the row into the form; *Save changes* updates that entry in place and creates no duplicate. |
| Cancel | *Cancel* discards the in-progress edit and clears the form. |
| Remove | Deletes the entry. Removing the entry being edited also clears the form. |
| Blank display | Any `null` field renders as **“Not provided”**. A missing value never appears as `0`. |
| Count | The list heading shows the number of entries, e.g. `Inventory (3)`. |

Range guards use the browser's native constraint validation: the rated-power field carries
`min="0"` and the quantity field carries `min="1" step="1"`. Submission is blocked by the
browser before the handler runs, so no separate duplicate check is implemented.

## 5. Honesty rules enforced by the implementation

- No wattage, default, device state, connection or automation is ever invented.
- Missing values remain missing (`null`) and display as “Not provided”.
- The page carries an on-screen disclosure that the values are user-entered and not measured data.
- The page states that it does not feed forecasts, savings estimates or NILM disaggregation.
- No value is labelled as measured, verified or live.

## 6. Files

| File | Change |
|---|---|
| `frontend/src/pages/MyAppliancesPage.tsx` | **New** — the page component and its entry type. |
| `frontend/src/tests/MyAppliances.test.tsx` | **New** — 7 tests covering the behaviours above. |
| `frontend/src/App.tsx` | **Modified** — minimal registration only: one lazy import, one `PageKey` member, one nav item, one render line (6 insertions, 1 deletion). |

No backend, data, model, NILM, realtime, database or configuration file was modified.
`frontend/src/pages/AppliancesPage.tsx` (Circuit NILM) was not touched.

## 7. Verification

Run from `frontend/`:

```powershell
npm run typecheck
npm run lint
npm test
```

Results actually observed in this session:

| Stage | Baseline (before the feature) | After the feature |
|---|---|---|
| `npm run typecheck` | exit 0 | exit 0 |
| `npm run lint` | exit 0 | exit 0 |
| `npm test` | 22 passed / 7 files | **29 passed / 8 files** |

`npm ci` was run because `frontend/node_modules` was absent (348 packages, 0 vulnerabilities).
No dependency was added, and `package.json` / `package-lock.json` are unchanged.

## 8. Persistence and backend

No backend change was made or is needed. The inventory is deliberately **session-only**, so no
endpoint is required and none has been invented here.

If persistence is required later, it must not modify the existing backend files. Any API
contract for it should be proposed as a document in `docs/` and agreed with the backend owner
before implementation.

## 9. Known limitations

- **Session only.** Reloading or closing the page clears every entry. There is no storage layer.
- **Not shared.** Entries are local to one browser session and one tab; there is no multi-user sync.
- **No search, sort, filter or export.** The list renders in insertion order.
- **No uniqueness checking.** The same appliance can be entered more than once.
- **Only one numeric guard.** Rating and quantity rely on native browser constraints; no
  cross-field or plausibility checks are performed on user-entered figures.
- **Figures are unverified.** Even when the user supplies a rated power, the system does not
  confirm it and must never present it as measured data.

## 10. Related documents

- `docs/ARCHITECTURE.md` — overall system architecture. This feature is intentionally absent
  from it, because it is independent of that pipeline.
- `docs/PART_B_VERIFICATION.md` — the existing **Circuit NILM** feature, which this inventory
  deliberately does not touch or feed.
