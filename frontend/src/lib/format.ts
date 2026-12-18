/**
 * Honest energy, currency, and timestamp formatters.
 * Never coerces null/missing values to 0 and never silently converts foreign currencies to INR.
 */

export function formatCurrency(
  amount: number | null | undefined,
  currency = "INR",
  decimals = 2
): string {
  if (amount === null || amount === undefined || !Number.isFinite(amount)) {
    return "Not available";
  }
  const code = (currency || "INR").trim().toUpperCase();
  const locale = code === "INR" ? "en-IN" : undefined;
  try {
    return new Intl.NumberFormat(locale, {
      style: "currency",
      currency: code,
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    }).format(amount);
  } catch {
    return `${code} ${amount.toFixed(decimals)}`;
  }
}

export function formatKwh(value: number | null | undefined, decimals = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "Not available";
  return `${value.toLocaleString("en-IN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })} kWh`;
}

export function formatKw(value: number | null | undefined, decimals = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "Not available";
  return `${value.toLocaleString("en-IN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })} kW`;
}

export function formatTimestampWithZone(
  isoUtc: string | null | undefined,
  buildingTimezone?: string | null
): string {
  if (!isoUtc) return "Not available";
  const parsed = new Date(isoUtc);
  if (Number.isNaN(parsed.getTime())) return isoUtc;

  const utcStr = new Intl.DateTimeFormat("en-GB", {
    timeZone: "UTC",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(parsed);

  const tz = (buildingTimezone || "UTC").trim();
  if (!tz || tz.toUpperCase() === "UTC") {
    return `${utcStr} UTC`;
  }
  try {
    const localStr = new Intl.DateTimeFormat("en-GB", {
      timeZone: tz,
      month: "short",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).format(parsed);
    return `${localStr} (${tz}) · ${utcStr} UTC`;
  } catch {
    return `${utcStr} UTC`;
  }
}

export function computeMapeBarWidthPct(value: number, max: number): number {
  if (!Number.isFinite(value) || !Number.isFinite(max) || value <= 0 || max <= 0) {
    return 0;
  }
  return Math.min(100, Math.max(0, (value / Math.max(max, 1e-6)) * 100));
}
