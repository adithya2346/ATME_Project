import { CATALOGUE_BY_ID } from "./catalogue";
import type { MyApplianceInventoryItem, MyAppliancesStoragePayload } from "./types";
import {
  isValidDailyUsageHours,
  isValidQuantity,
  isValidRatedPowerW,
  isValidStoredRoomId,
} from "./validation";

export const MY_APPLIANCES_STORAGE_KEY = "energix.myAppliances";
export const MY_APPLIANCES_STORAGE_VERSION = 1 as const;

export function resolveMyAppliancesStorageKey(accountScope?: string | null): string {
  const clean = (accountScope || "").trim();
  return clean ? `${MY_APPLIANCES_STORAGE_KEY}:${clean}` : MY_APPLIANCES_STORAGE_KEY;
}

export interface StorageLoadResult {
  items: MyApplianceInventoryItem[];
  savedAt: string | null;
  storageAvailable: boolean;
  notice: string | null;
}

export interface StorageSaveResult {
  ok: boolean;
  storageAvailable: boolean;
  savedAt: string | null;
  notice: string | null;
}

function validateStoredItem(raw: unknown): MyApplianceInventoryItem | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    return null;
  }
  const rec = raw as Record<string, unknown>;
  const catalogueId = typeof rec.catalogueId === "string" ? rec.catalogueId : "";
  if (!CATALOGUE_BY_ID.has(catalogueId)) {
    return null;
  }
  if (!isValidQuantity(rec.quantity)) {
    return null;
  }
  if (!isValidStoredRoomId(rec.roomId)) {
    return null;
  }

  let ratedPowerW: number | undefined;
  if (rec.ratedPowerW !== undefined && rec.ratedPowerW !== null && rec.ratedPowerW !== 0) {
    if (!isValidRatedPowerW(rec.ratedPowerW)) {
      return null;
    }
    ratedPowerW = rec.ratedPowerW;
  }

  let dailyUsageHours: number | undefined;
  if (rec.dailyUsageHours !== undefined && rec.dailyUsageHours !== null) {
    if (!isValidDailyUsageHours(rec.dailyUsageHours)) {
      return null;
    }
    dailyUsageHours = rec.dailyUsageHours;
  }

  return {
    catalogueId,
    ...(typeof rec.displayName === "string" && rec.displayName.trim() ? {displayName:rec.displayName.trim().slice(0,60)} : {}),
    ...(isValidRatedPowerW(rec.limitW) ? {limitW:rec.limitW} : {}),
    quantity: rec.quantity,
    roomId: rec.roomId,
    ...(ratedPowerW !== undefined ? { ratedPowerW } : {}),
    ...(dailyUsageHours !== undefined ? { dailyUsageHours } : {}),
  };
}

export function loadMyAppliancesFromStorage(accountScope?: string | null): StorageLoadResult {
  if (typeof window === "undefined") {
    return { items: [], savedAt: null, storageAvailable: false, notice: null };
  }

  const storageKey = resolveMyAppliancesStorageKey(accountScope);
  let rawText: string | null = null;
  try {
    rawText = window.localStorage.getItem(storageKey);
  } catch {
    return {
      items: [],
      savedAt: null,
      storageAvailable: false,
      notice: "Browser storage is unavailable in this session; your selections will stay in memory until you leave or refresh.",
    };
  }

  if (rawText === null) {
    return { items: [], savedAt: null, storageAvailable: true, notice: null };
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(rawText);
  } catch {
    try {
      window.localStorage.removeItem(storageKey);
    } catch {
      // ignore cleanup error
    }
    return {
      items: [],
      savedAt: null,
      storageAvailable: true,
      notice: "Saved appliance data in this browser was malformed and has been cleared.",
    };
  }

  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return {
      items: [],
      savedAt: null,
      storageAvailable: true,
      notice: "Saved appliance data had an invalid structure and was ignored.",
    };
  }

  const obj = parsed as Record<string, unknown>;
  if (obj.version !== MY_APPLIANCES_STORAGE_VERSION) {
    return {
      items: [],
      savedAt: null,
      storageAvailable: true,
      notice: `Saved appliance data used unsupported version (${String(obj.version ?? "unknown")}) and could not be restored.`,
    };
  }

  if (!Array.isArray(obj.items)) {
    return {
      items: [],
      savedAt: null,
      storageAvailable: true,
      notice: "Saved appliance list was invalid and was ignored.",
    };
  }

  const seenIds = new Set<string>();
  const validItems: MyApplianceInventoryItem[] = [];
  let droppedCount = 0;

  for (const candidate of obj.items) {
    const clean = validateStoredItem(candidate);
    if (!clean || seenIds.has(clean.catalogueId)) {
      droppedCount += 1;
      continue;
    }
    seenIds.add(clean.catalogueId);
    validItems.push(clean);
  }

  const savedAt = typeof obj.savedAt === "string" ? obj.savedAt : null;
  const notice =
    droppedCount > 0
      ? `Removed ${droppedCount} invalid or tampered appliance entr${droppedCount === 1 ? "y" : "ies"} during browser restore.`
      : null;

  return { items: validItems, savedAt, storageAvailable: true, notice };
}

export function saveMyAppliancesToStorage(
  items: readonly MyApplianceInventoryItem[],
  accountScope?: string | null
): StorageSaveResult {
  if (typeof window === "undefined") {
    return { ok: false, storageAvailable: false, savedAt: null, notice: null };
  }

  const storageKey = resolveMyAppliancesStorageKey(accountScope);
  const savedAt = new Date().toISOString();
  const payload: MyAppliancesStoragePayload = {
    version: MY_APPLIANCES_STORAGE_VERSION,
    savedAt,
    items: items.map((item) => ({
      catalogueId: item.catalogueId,
      displayName:item.displayName,
      limitW:item.limitW,
      quantity: item.quantity,
      roomId: item.roomId,
      ...(item.ratedPowerW !== undefined ? { ratedPowerW: item.ratedPowerW } : {}),
      ...(item.dailyUsageHours !== undefined ? { dailyUsageHours: item.dailyUsageHours } : {}),
    })),
  };

  try {
    window.localStorage.setItem(storageKey, JSON.stringify(payload));
    return { ok: true, storageAvailable: true, savedAt, notice: null };
  } catch {
    return {
      ok: false,
      storageAvailable: false,
      savedAt: null,
      notice: "Unable to persist selections to browser storage (storage blocked or quota exceeded).",
    };
  }
}

export function clearMyAppliancesStorage(accountScope?: string | null): StorageSaveResult {
  if (typeof window === "undefined") {
    return { ok: false, storageAvailable: false, savedAt: null, notice: null };
  }
  const storageKey = resolveMyAppliancesStorageKey(accountScope);
  try {
    window.localStorage.removeItem(storageKey);
    return { ok: true, storageAvailable: true, savedAt: null, notice: null };
  } catch {
    return {
      ok: false,
      storageAvailable: false,
      savedAt: null,
      notice: "Unable to clear browser storage in this session.",
    };
  }
}
