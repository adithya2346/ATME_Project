# Proposed Backend Integration Contract — My Appliances Household Inventory (Stage E)

> **Status:** Architecture Proposal Only (No backend routes, ORM models, or database migrations were modified in Stage E).
> **Separation Contract:** Existing **Circuit NILM** (`api/nilm_routes.py`, `db.models.Appliance`, `NilmInferenceRun`, `AppliancePrediction`, `ApplianceEvent`) and `supported_appliance_catalog()` (`nilm/personalization.py`) remain untouched.

---

## 1. Existing Architecture Grounding
- **Authentication & Multi-Tenancy (`api/v1_routes.py`):** Browser sessions authenticate via `HttpOnly` cookie (`energix_session`) + `X-CSRF-Token` (`energix_csrf`), or `Authorization: Bearer` / `X-API-Key` for programmatic clients. `require_auth` returns `AuthContext(actor_id, org_id, role, credential_type, scopes)`. Scoped mutations enforce `require_scope(ctx, "ingest")` (denying `viewer` role) and organization checks via `_get_org_building(session, building_id, ctx)`.
- **Existing `appliances` Table (`db/models.py` lines 312–324):** Stores NILM circuit registrations (`id`, `building_id`, `organization_id`, `appliance_type_code` tied to `UCI_SUBMETERS` / `TARGET_CIRCUITS`, `name`, `rated_power_w`, `confirmed_by_user`, `created_at_utc`).
- **Gateway Connectors (`universal/connectors.py`):** Smart-plug / broker / meter probes already use SSRF-hardened DNS resolution, pinned IP sockets with original Host/SNI/TLS verification, disabled redirects, and explicit empty-by-default `ENERGIX_GATEWAY_LAN_ALLOWLIST`.

---

## 2. Household Appliance Inventory Data Model (Proposed)
Do **not** overload `appliances` (which is coupled to residential 1-min NILM circuits). Introduce a separate table `household_appliance_items`:

| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | `String(64)` PK | Server-issued `happ_<uuid_hex[:12]>` |
| `organization_id` | `String(64)` FK -> `organizations.id` (`CASCADE`) | Tenant isolation boundary |
| `user_id` | `String(64)` FK -> `users.id` (`CASCADE`) | Creator / personal household owner within org |
| `building_id` | `String(64)` FK -> `buildings.building_id` (`CASCADE`, nullable) | Optional site binding (`null` = personal/unassigned home profile) |
| `catalogue_id` | `String(64)` NOT NULL | Canonical immutable slug from `APPLIANCE_CATALOGUE` (50 items) |
| `room_id` | `String(32)` NOT NULL | Canonical room ID (`kitchen`, `drawing-room`, `bedroom`, `study-room`, `bathroom`, `balcony-utility`, `main-entrance`) |
| `quantity` | `Integer` NOT NULL | Check constraint: `1 <= quantity <= 99` |
| `rated_power_w` | `Float` NULLABLE | Check constraint: `0 <= rated_power_w <= 100000` (optional; never coerced to `0`) |
| `daily_usage_hours` | `Float` NULLABLE | Check constraint: `0 <= daily_usage_hours <= 24` (optional; never coerced to `0`) |
| `device_id` | `String(64)` NULLABLE | Future hardware/smart-plug mapping (`null` until paired) |
| `connection_status` | `String(32)` NOT NULL | Enum: `not_connected` (default), `connected`, `offline`, `error` |
| `last_communication_at_utc` | `DateTime(timezone=True)` NULLABLE | Always `null` until real telemetry heartbeat received |
| `telemetry_available` | `Boolean` NOT NULL | Default `false` |
| `automation_supported` | `Boolean` NOT NULL | Default `false` |
| `updated_at_utc` | `DateTime(timezone=True)` NOT NULL | Server UTC timestamp |

Uniqueness rule (if scoped per user + optional building): `UNIQUE (organization_id, user_id, building_id, catalogue_id)` (or dedicated `(user_id, catalogue_id)` when `building_id IS NULL` via partial unique index in PostgreSQL).

---

## 3. User & Building Ownership + Stable Identifiers
- **Tenant & User Isolation:** Every query must filter by `organization_id == ctx.org_id` AND `user_id == ctx.actor_id` (unless an `owner`/`admin` explicitly queries a shared building's inventory). Cross-org IDs return `HTTP 404` (or matching tenant `403`/`404` per Task 3 pattern) so item existence is never leaked.
- **Stable Catalogue Identifiers:** `catalogue_id` uses immutable kebab-case slugs defined in `frontend/src/features/myAppliances/catalogue.ts` (e.g., `basic-refrigerator`, `luxury-air-conditioner`). Display names and category metadata are resolved canonically on both server and client so UI copy refinements never break stored records.

---

## 4. Proposed API Endpoints (`/api/v1/my-appliances`)

| Method & Path | Scope Required | Purpose |
| :--- | :--- | :--- |
| `GET /api/v1/my-appliances` | `read` (`viewer`+) | List user/org inventory (`?building_id=` optional). Returns items + server-computed conservative estimate summary. |
| `PUT /api/v1/my-appliances/{catalogue_id}` | `ingest` (`member`+) | Upsert single appliance configuration (`room_id`, `quantity`, optional `rated_power_w`, `daily_usage_hours`, optional `building_id`). |
| `DELETE /api/v1/my-appliances/{catalogue_id}` | `ingest` (`member`+) | Remove a single item from inventory. |
| `POST /api/v1/my-appliances/import-local` | `ingest` (`member`+) | One-time migration endpoint accepting browser `"energix.myAppliances"` `{version: 1, items}` payload with conflict mode (`merge` / `skip_existing`). |
| `DELETE /api/v1/my-appliances` | `ingest` (`member`+) | Clear inventory for the current user (optionally scoped by `?building_id=`). |
| `POST /api/v1/my-appliances/{catalogue_id}/device-link` *(Future)* | `admin` / `owner` | Bind a verified hardware smart-plug/gateway `device_id` (must pass `universal/connectors.py` SSRF & LAN allowlist validation before probing). |
| `POST /api/v1/my-appliances/telemetry` *(Future)* | `ingest` | Ingest timestamped `power_watts` / `cumulative_kwh` readings with strict `is_measured = true`, source provenance, and monotonic timestamps. |
| `POST /api/v1/my-appliances/{catalogue_id}/commands` *(Future)* | `operator` / `owner` | Safe remote schedule/command dispatch — requires `automation_supported == true`, explicit hardware capability attestation, and `AuditEvent` logging. |

---

## 5. Request & Response Schemas (Pydantic v2)

### Upsert Request (`PUT /api/v1/my-appliances/{catalogue_id}`)
```json
{
  "building_id": null,
  "room_id": "kitchen",
  "quantity": 1,
  "rated_power_w": 180.0,
  "daily_usage_hours": 24.0
}
```

### Inventory Item Response
```json
{
  "id": "happ_91a4c3e2b012",
  "catalogue_id": "basic-refrigerator",
  "building_id": null,
  "room_id": "kitchen",
  "quantity": 1,
  "rated_power_w": 180.0,
  "daily_usage_hours": 24.0,
  "estimated_daily_kwh": 4.32,
  "estimate_status": "estimated_from_user_inputs",
  "is_measured": false,
  "readiness": {
    "device_id": null,
    "connection_status": "not_connected",
    "last_communication_at_utc": null,
    "power_watts": null,
    "cumulative_kwh": null,
    "telemetry_available": false,
    "automation_supported": false
  },
  "updated_at_utc": "2026-12-18T00:00:00+00:00"
}
```

---

## 6. Server-Side Validation Rules
- Reject unknown `catalogue_id` or `room_id` with `HTTP 422`.
- Enforce finite values (`math.isfinite`) across `rated_power_w` (`0.0 <= x <= 100000.0`) and `daily_usage_hours` (`0.0 <= x <= 24.0`). Reject `NaN`, `Inf`, or negatives; keep omitted/`null` fields `None` (never coerce missing to `0`).
- Enforce integer `1 <= quantity <= 99`.
- Validate optional `building_id` via `_get_org_building(session, building_id, ctx)`.

---

## 7. Database Migration & Local Storage Sync Strategy
1. **Alembic Migration (`0006_household_appliances`):** Create `household_appliance_items` cleanly with downgrade dropping the table (`alembic upgrade head` + rollback verified on disposable PostgreSQL 16 test DB).
2. **Local Browser Migration (`energix.myAppliances` -> Backend):**
   - When signed in, if `GET /api/v1/my-appliances` returns empty AND browser `localStorage` (`energix.myAppliances:<org_id>:<user_id>`) has validated items, UI can offer an explicit one-click **"Sync local browser list to account"** confirmation (never automatic silent upload across accounts).
   - `POST /api/v1/my-appliances/import-local` validates each entry identically to `PUT`, skips duplicates safely, records an `AuditEvent`, and returns per-item import counts (`imported`, `skipped`, `rejected`).

---

## 8. Potential NILM Integration (Non-Breaking)
- **Estimated vs Measured Separation:** User-entered inventory estimates (`is_measured = false`, computed as `ratedPowerW * quantity * dailyUsageHours / 1000`) **must never** be merged with or presented as whole-building meter readings (`EnergyReading`) or Circuit NILM predictions (`AppliancePrediction`).
- **Optional Future Cross-Reference Only:** If the user binds `household_appliance_items` to a residential building with 1-minute smart-meter data (`nilmEligibility.eligible === true`), NILM circuit groups (`kitchen_submeter`, `laundry_submeter`, `hvac_water_heater`) may display related user-confirmed room appliances alongside NILM estimates while explicitly preserving both provenance labels (`user_inventory_estimate` vs `nilm_seq2point_cnn_estimate`).

---

## 9. Monitoring Availability, Data Freshness & Error Handling
- **No Simulated Telemetry:** Until `telemetry_available == true` and real hardware timestamps exist, `power_watts` and `cumulative_kwh` remain `null`, and UI renders `"Not connected"`.
- **Data Freshness:** Future telemetry endpoints must track `last_communication_at_utc`; readings older than a configured staleness threshold (e.g., 15 minutes) must surface `"stale"` rather than masquerading as live ON/OFF state.
- **Error Handling & Backward Compatibility:** Return consistent `{ "detail": "..." }` HTTP errors (`400`/`401`/`403`/`404`/`422`/`503`) matching `api/main.py` exception handlers, redact internal stack traces with `request_id` on `500`, and keep `/api/v1/appliances` and all `/api/v1/nilm/*` contracts unchanged.
