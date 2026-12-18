import { CATALOGUE_BY_ID, VALID_ROOM_IDS } from "./catalogue";
import type {
  ApplianceDraftInput,
  ApplianceFieldErrors,
  InventoryEstimationSummary,
  MyApplianceInventoryItem,
  RoomId,
} from "./types";

export const QUANTITY_MIN = 1;
export const QUANTITY_MAX = 99;
export const RATED_POWER_MIN = 1;
export const RATED_POWER_MAX = 100_000;
export const DAILY_HOURS_MIN = 0;
export const DAILY_HOURS_MAX = 24;
export const DAYS_PER_MONTH_ASSUMPTION = 30;
export const DAYS_PER_YEAR_ASSUMPTION = 365;

export function isValidQuantity(value: unknown): value is number {
  return (
    typeof value === "number" &&
    Number.isInteger(value) &&
    Number.isFinite(value) &&
    value >= QUANTITY_MIN &&
    value <= QUANTITY_MAX
  );
}

export function isValidRatedPowerW(value: unknown): value is number {
  return (
    typeof value === "number" &&
    Number.isFinite(value) &&
    value >= RATED_POWER_MIN &&
    value <= RATED_POWER_MAX
  );
}

export function isValidDailyUsageHours(value: unknown): value is number {
  return (
    typeof value === "number" &&
    Number.isFinite(value) &&
    value >= DAILY_HOURS_MIN &&
    value <= DAILY_HOURS_MAX
  );
}

export function validateDraftInputs(
  catalogueId: string,
  draft: ApplianceDraftInput
): { errors: ApplianceFieldErrors; parsed: MyApplianceInventoryItem | null } {
  const errors: ApplianceFieldErrors = {};

  if (!CATALOGUE_BY_ID.has(catalogueId)) {
    return {
      errors: { roomId: "Unknown appliance selected." },
      parsed: null,
    };
  }

  // Quantity: positive integer 1..99 (no decimal, negative, or empty coercion)
  const qtyRaw = draft.quantityText.trim();
  let parsedQuantity: number | null = null;
  if (!qtyRaw) {
    errors.quantity = "Quantity is required and must be a whole number between 1 and 99.";
  } else if (!/^\d+$/.test(qtyRaw)) {
    errors.quantity = "Quantity must be a whole positive integer between 1 and 99 (no decimals or negatives).";
  } else {
    const q = Number(qtyRaw);
    if (!isValidQuantity(q)) {
      errors.quantity = `Quantity must be between ${QUANTITY_MIN} and ${QUANTITY_MAX}.`;
    } else {
      parsedQuantity = q;
    }
  }

  // Room: must be one of the 7 household rooms
  if (!VALID_ROOM_IDS.has(draft.roomId)) {
    errors.roomId = "Select a valid household room.";
  }

  // Rated power (W): optional; empty string means missing (undefined), never 0
  const powerRaw = draft.ratedPowerText.trim();
  let parsedPower: number | undefined;
  if (powerRaw !== "") {
    const p = Number(powerRaw);
    if (!Number.isFinite(p)) {
      errors.ratedPowerW = "Rated power must be a valid number in watts.";
    } else if (p < RATED_POWER_MIN || p > RATED_POWER_MAX) {
      errors.ratedPowerW = `Rated power must be between ${RATED_POWER_MIN} W and ${RATED_POWER_MAX.toLocaleString("en-IN")} W.`;
    } else {
      parsedPower = p;
    }
  }

  // Daily usage hours: optional; empty string means missing (undefined), never 0
  const hoursRaw = draft.dailyUsageHoursText.trim();
  let parsedHours: number | undefined;
  if (hoursRaw !== "") {
    const h = Number(hoursRaw);
    if (!Number.isFinite(h)) {
      errors.dailyUsageHours = "Daily usage hours must be a valid number between 0 and 24.";
    } else if (h < DAILY_HOURS_MIN || h > DAILY_HOURS_MAX) {
      errors.dailyUsageHours = `Daily usage hours must be between ${DAILY_HOURS_MIN} and ${DAILY_HOURS_MAX}.`;
    } else {
      parsedHours = h;
    }
  }

  if (Object.keys(errors).length > 0 || parsedQuantity === null) {
    return { errors, parsed: null };
  }

  const parsed: MyApplianceInventoryItem = {
    catalogueId,
    quantity: parsedQuantity,
    roomId: draft.roomId,
    ...(parsedPower !== undefined ? { ratedPowerW: parsedPower } : {}),
    ...(parsedHours !== undefined ? { dailyUsageHours: parsedHours } : {}),
  };

  return { errors: {}, parsed };
}

export function calculateItemDailyKwh(item: MyApplianceInventoryItem): number | null {
  if (
    item.ratedPowerW === undefined ||
    item.dailyUsageHours === undefined ||
    !isValidRatedPowerW(item.ratedPowerW) ||
    !isValidDailyUsageHours(item.dailyUsageHours) ||
    !isValidQuantity(item.quantity)
  ) {
    return null;
  }
  return (item.ratedPowerW * item.quantity * item.dailyUsageHours) / 1000;
}

export function formatDailyKwhEstimate(kwh: number): string {
  return kwh.toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

export function calculateMonthlyAndAnnualKwh(dailyKwh: number): { monthlyKwh: number; annualKwh: number } {
  return {
    monthlyKwh: dailyKwh * DAYS_PER_MONTH_ASSUMPTION,
    annualKwh: dailyKwh * DAYS_PER_YEAR_ASSUMPTION,
  };
}

export function summarizeInventory(items: readonly MyApplianceInventoryItem[]): InventoryEstimationSummary {
  let totalQuantity = 0;
  let basicSelectedCount = 0;
  let luxurySelectedCount = 0;
  let includedInEstimateCount = 0;
  let excludedMissingInputsCount = 0;
  let totalEstimatedDailyKwh = 0;

  for (const item of items) {
    const meta = CATALOGUE_BY_ID.get(item.catalogueId);
    if (!meta) continue;
    totalQuantity += item.quantity;
    if (meta.category === "basic") basicSelectedCount += 1;
    else luxurySelectedCount += 1;

    const est = calculateItemDailyKwh(item);
    if (est === null) {
      excludedMissingInputsCount += 1;
    } else {
      includedInEstimateCount += 1;
      totalEstimatedDailyKwh += est;
    }
  }

  const { monthlyKwh, annualKwh } = calculateMonthlyAndAnnualKwh(totalEstimatedDailyKwh);

  return {
    selectedTypesCount: basicSelectedCount + luxurySelectedCount,
    totalQuantity,
    basicSelectedCount,
    luxurySelectedCount,
    includedInEstimateCount,
    excludedMissingInputsCount,
    totalEstimatedDailyKwh,
    totalEstimatedMonthlyKwh: monthlyKwh,
    totalEstimatedAnnualKwh: annualKwh,
  };
}

export function isValidStoredRoomId(value: unknown): value is RoomId {
  return typeof value === "string" && VALID_ROOM_IDS.has(value as RoomId);
}
