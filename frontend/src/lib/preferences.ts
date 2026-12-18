export type EnergyUnitMode = "w_kwh" | "kw_kwh";

export interface UserUiPreferences {
  unitMode: EnergyUnitMode;
  notifyOverload: boolean;
  notifyNearLimit: boolean;
  notifyAnomaly: boolean;
  notifyConnection: boolean;
}

export const DEFAULT_UI_PREFERENCES: UserUiPreferences = {
  unitMode: "w_kwh",
  notifyOverload: true,
  notifyNearLimit: true,
  notifyAnomaly: true,
  notifyConnection: true,
};

function prefStorageKey(scope?: string): string {
  return scope ? `energix.uiPrefs:${scope}` : "energix.uiPrefs";
}

export function loadUiPreferences(scope?: string): { prefs: UserUiPreferences; storageUnavailable: boolean } {
  try {
    const raw = localStorage.getItem(prefStorageKey(scope));
    if (!raw) return { prefs: { ...DEFAULT_UI_PREFERENCES }, storageUnavailable: false };
    const parsed = JSON.parse(raw) as Partial<UserUiPreferences>;
    return {
      prefs: {
        unitMode: parsed.unitMode === "kw_kwh" ? "kw_kwh" : "w_kwh",
        notifyOverload: typeof parsed.notifyOverload === "boolean" ? parsed.notifyOverload : true,
        notifyNearLimit: typeof parsed.notifyNearLimit === "boolean" ? parsed.notifyNearLimit : true,
        notifyAnomaly: typeof parsed.notifyAnomaly === "boolean" ? parsed.notifyAnomaly : true,
        notifyConnection: typeof parsed.notifyConnection === "boolean" ? parsed.notifyConnection : true,
      },
      storageUnavailable: false,
    };
  } catch {
    return { prefs: { ...DEFAULT_UI_PREFERENCES }, storageUnavailable: true };
  }
}

export function saveUiPreferences(prefs: UserUiPreferences, scope?: string): boolean {
  try {
    localStorage.setItem(prefStorageKey(scope), JSON.stringify(prefs));
    return true;
  } catch {
    return false;
  }
}

export function formatCurrencyValue(amount: number, currencyCode: string): string {
  const code = (currencyCode || "INR").trim().toUpperCase() || "INR";
  const locale = code === "INR" ? "en-IN" : "en-US";
  try {
    return new Intl.NumberFormat(locale, {
      style: "currency",
      currency: code,
      maximumFractionDigits: 2,
      minimumFractionDigits: 2,
    }).format(amount);
  } catch {
    return `${code} ${amount.toFixed(2)}`;
  }
}
