/**
 * Inventory model, calculation and versioned local persistence for "My Appliances".
 *
 * Independence: this module never imports the API client, never reads a session, a
 * building id or any forecast/metrics value. It is storage-only and calculation-only.
 *
 * Honesty contract enforced here:
 * - Missing inputs stay `null`. They are never coerced to 0.
 * - `dailyEnergyKwh` returns `null` unless every required input is present.
 * - `saveInventory` reports whether the write actually succeeded, so callers can avoid
 *   claiming that data was saved when it was not.
 */

import type { Tier } from "./applianceCatalog";

/** Versioned key. Changing the schema must introduce a new version rather than mutate this one. */
export const STORAGE_KEY = "energix_my_appliances_v1";

export interface InventoryItem {
  /** Stable per-entry identifier generated at add time. */
  id: string;
  /** Null when the user recorded an entry without naming it. Never invented. */
  name: string | null;
  /** Room / category label, as suggested by the catalogue and freely editable by the user. */
  category: string | null;
  tier: Tier | null;
  catalog_id: string | null;
  rated_power_w: number | null;
  quantity: number | null;
  usage_hours: number | null;
  notes: string | null;
}

/**
 * Daily estimated energy in kWh.
 *
 * Formula: rated power (W) x quantity x usage hours / 1000.
 *
 * Returns `null` when any required input is missing or non-finite. A zero-hour usage is a
 * valid user statement and yields `0`, unlike a missing value which yields `null`.
 */
export function dailyEnergyKwh(item: {
  rated_power_w: number | null;
  quantity: number | null;
  usage_hours: number | null;
}): number | null {
  const { rated_power_w: watts, quantity, usage_hours: hours } = item;
  if (watts === null || quantity === null || hours === null) return null;
  if (!Number.isFinite(watts) || !Number.isFinite(quantity) || !Number.isFinite(hours)) return null;
  return (watts * quantity * hours) / 1000;
}

/**
 * Input parsers.
 *
 * Convention: a blank field returns `null` (the value is simply missing). Text that is present
 * but invalid returns `NaN`, so callers can distinguish "not provided" from "wrong".
 */

/** Whole number of 1 or more, or null when blank. NaN when present but invalid. */
export function parseQuantityInput(value: string): number | null {
  const trimmed = value.trim();
  if (trimmed === "") return null;
  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed) || !Number.isInteger(parsed) || parsed < 1) return NaN;
  return parsed;
}

/** Number greater than 0 and at most 24, or null when blank. NaN when present but invalid. */
export function parseUsageHoursInput(value: string): number | null {
  const trimmed = value.trim();
  if (trimmed === "") return null;
  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed) || parsed <= 0 || parsed > 24) return NaN;
  return parsed;
}

/** Non-negative number, or null when blank. NaN when present but invalid. */
export function parseRatedPowerInput(value: string): number | null {
  const trimmed = value.trim();
  if (trimmed === "") return null;
  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed) || parsed < 0) return NaN;
  return parsed;
}

function isStorableNumber(value: unknown): value is number | null {
  return value === null || (typeof value === "number" && Number.isFinite(value));
}

function toInventoryItem(value: unknown): InventoryItem | null {
  if (typeof value !== "object" || value === null) return null;
  const raw = value as Record<string, unknown>;
  if (typeof raw.id !== "string" || raw.id.trim() === "") return null;
  if (raw.name !== null && typeof raw.name !== "string") return null;
  if (!isStorableNumber(raw.rated_power_w)) return null;
  if (!isStorableNumber(raw.quantity)) return null;
  if (!isStorableNumber(raw.usage_hours)) return null;
  const tier = raw.tier === "basic" || raw.tier === "luxury" ? raw.tier : null;
  return {
    id: raw.id,
    name: typeof raw.name === "string" ? raw.name : null,
    category: typeof raw.category === "string" ? raw.category : null,
    tier,
    catalog_id: typeof raw.catalog_id === "string" ? raw.catalog_id : null,
    rated_power_w: raw.rated_power_w,
    quantity: raw.quantity,
    usage_hours: raw.usage_hours,
    notes: typeof raw.notes === "string" ? raw.notes : null,
  };
}

/**
 * Read the inventory. Never throws: malformed JSON, a non-array payload, invalid entries or
 * unavailable storage all resolve to an empty list, with invalid entries dropped individually.
 */
export function loadInventory(storage?: Storage): InventoryItem[] {
  try {
    const target = storage ?? window.localStorage;
    const raw = target.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.map(toInventoryItem).filter((item): item is InventoryItem => item !== null);
  } catch {
    return [];
  }
}

/**
 * Persist the inventory. Returns true only when the write genuinely succeeded, so the caller
 * can surface a truthful failure instead of reporting a save that did not happen.
 */
export function saveInventory(items: InventoryItem[], storage?: Storage): boolean {
  try {
    const target = storage ?? window.localStorage;
    target.setItem(STORAGE_KEY, JSON.stringify(items));
    return true;
  } catch {
    return false;
  }
}

/** Total daily estimated kWh, or null when no entry has a complete set of inputs. */
export function totalDailyEnergyKwh(items: InventoryItem[]): number | null {
  const values = items.map(dailyEnergyKwh).filter((value): value is number => value !== null);
  if (values.length === 0) return null;
  return values.reduce((sum, value) => sum + value, 0);
}

/** Daily estimated kWh grouped by room/category; entries without a complete set are skipped. */
export function energyByRoom(items: InventoryItem[]): Array<{ room: string; kwh: number; count: number }> {
  const buckets = new Map<string, { room: string; kwh: number; count: number }>();
  for (const item of items) {
    const room = item.category ?? "Unassigned";
    const bucket = buckets.get(room) ?? { room, kwh: 0, count: 0 };
    const kwh = dailyEnergyKwh(item);
    if (kwh !== null) bucket.kwh += kwh;
    bucket.count += 1;
    buckets.set(room, bucket);
  }
  return [...buckets.values()].sort((a, b) => a.room.localeCompare(b.room));
}
