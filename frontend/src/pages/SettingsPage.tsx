import { LimitCard } from "../components/AlertCenter";
import React, { useEffect, useRef, useState } from "react";
import { Bell, Lock, Settings, SlidersHorizontal } from "lucide-react";
import { AuthSession, V1Building, api } from "../lib/api";
import { isAbortError } from "../lib/apiCore";
import { PageHeader } from "../components/ui/Primitives";
import {
  loadUiPreferences,
  saveUiPreferences,
  type EnergyUnitMode,
  type UserUiPreferences,
} from "../lib/preferences";

export interface SettingsPageProps {
  token: string;
  user: AuthSession["user"];
  selectedBuilding: V1Building | undefined;
  tariffs: Array<Record<string, unknown>>;
  onRefreshAll: () => Promise<void>;
  locationSlot?: React.ReactNode;
}

function pickTariffForBuilding(
  tariffs: Array<Record<string, unknown>>,
  buildingId: string | undefined,
): Record<string, unknown> | undefined {
  if (buildingId) {
    const exact = tariffs.find((t) => t.building_id === buildingId);
    if (exact) return exact;
  }
  return tariffs.find((t) => t.building_id === null || t.building_id === undefined) ?? tariffs[0];
}

export default function SettingsPage({
  token,
  user,
  selectedBuilding,
  tariffs,
  onRefreshAll,
  locationSlot,
}: SettingsPageProps) {
  const prefScope = `${user.org_id}:${user.id}`;
  const [loadedTariffs, setLoadedTariffs] = useState<Array<Record<string, unknown>>>(tariffs);
  const [tariffLoaded, setTariffLoaded] = useState(false);
  const [savingTariff, setSavingTariff] = useState(false);
  const [tariffType, setTariffType] = useState("flat");
  const [currency, setCurrency] = useState("INR");
  const [flatRate, setFlatRate] = useState(8.0);
  const [peakRate, setPeakRate] = useState(11.0);
  const [offpeakRate, setOffpeakRate] = useState(6.0);
  const [carbonFactor, setCarbonFactor] = useState(0.71);
  const [keyName, setKeyName] = useState("Campus Gateway Key");
  const [creatingKey, setCreatingKey] = useState(false);
  const [generatedKey, setGeneratedKey] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const [{ prefs, storageUnavailable }, setPrefState] = useState(() => loadUiPreferences(prefScope));

  const reqSeqRef = useRef(0);
  const mountedRef = useRef(true);
  const buildingId = selectedBuilding?.building_id;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    const ac = new AbortController();
    const seq = ++reqSeqRef.current;
    setTariffLoaded(false);
    setErr(null);

    api
      .getTariffs(token, ac.signal)
      .then((res) => {
        if (ac.signal.aborted || reqSeqRef.current !== seq) return;
        const rows = Array.isArray(res.tariffs) ? res.tariffs : [];
        setLoadedTariffs(rows);
        const match = pickTariffForBuilding(rows, buildingId);
        if (match) {
          setTariffType(String(match.tariff_type || "flat"));
          setCurrency(String(match.currency || "INR"));
          setFlatRate(Number(match.flat_rate_per_kwh ?? 8.0));
          setPeakRate(Number(match.peak_rate_per_kwh ?? 11.0));
          setOffpeakRate(Number(match.offpeak_rate_per_kwh ?? 6.0));
          setCarbonFactor(Number(match.carbon_factor_kg_per_kwh ?? 0.71));
        } else {
          setTariffType("flat");
          setCurrency("INR");
          setFlatRate(8.0);
          setPeakRate(11.0);
          setOffpeakRate(6.0);
          setCarbonFactor(0.71);
        }
        setTariffLoaded(true);
      })
      .catch((ex: unknown) => {
        if (ac.signal.aborted || isAbortError(ex) || reqSeqRef.current !== seq) return;
        setTariffLoaded(false);
        setErr(`Failed to load saved tariff schedule: ${(ex as Error).message}`);
      });

    return () => ac.abort();
  }, [token, buildingId]);

  const updatePref = <K extends keyof UserUiPreferences>(key: K, value: UserUiPreferences[K]) => {
    const next = { ...prefs, [key]: value };
    const saved = saveUiPreferences(next, prefScope);
    setPrefState({ prefs: next, storageUnavailable: !saved });
    setMsg(saved ? "Preferences saved in this browser for your account." : "Storage unavailable; preference applied for this session only.");
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="CONFIGURATION"
        title="Tariff, Preferences & Facility Settings"
        subtitle="Configure power limits, display units, notifications, location overrides, and organization tariff assumptions."
      />

      {(msg || err) && (
        <div
          role={err ? "alert" : "status"}
          className={`rounded-xl border px-4 py-3 text-xs ${
            err ? "border-destructive/40 bg-destructive/10 text-destructive" : "border-glow/40 bg-glow/10 text-glow"
          }`}
        >
          {err || msg}
        </div>
      )}

      {locationSlot}

      <LimitCard />

      <div className="grid gap-5 lg:grid-cols-2">
        <section aria-label="Tariff and Carbon Emissions Configuration" className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Settings className="size-4 text-glow" aria-hidden="true" />
            <h2 className="text-base font-semibold">Tariff &amp; Carbon Emissions Configuration</h2>
          </div>
          <p className="text-xs text-muted-foreground">
            Saved per building ({selectedBuilding?.building_id || "organization default"}). These remain explicit estimation assumptions, not utility billing contracts.
          </p>
          <form
            className="grid gap-3 sm:grid-cols-2 text-xs"
            onSubmit={async (e) => {
              e.preventDefault();
              if (!tariffLoaded || savingTariff) return;
              setErr(null);
              setSavingTariff(true);
              try {
                await api.saveTariff(token, {
                  building_id: selectedBuilding?.building_id ?? null,
                  tariff_type: tariffType,
                  currency,
                  flat_rate_per_kwh: flatRate,
                  peak_rate_per_kwh: tariffType === "tou" ? peakRate : null,
                  offpeak_rate_per_kwh: tariffType === "tou" ? offpeakRate : null,
                  carbon_factor_kg_per_kwh: carbonFactor,
                  assumption_source: "User-configured tariff schedule",
                });
                setMsg("Tariff schedule saved to PostgreSQL.");
                await onRefreshAll();
              } catch (ex) {
                setErr((ex as Error).message);
              } finally {
                setSavingTariff(false);
              }
            }}
          >
            <label className="space-y-1">
              <span>Tariff Mode</span>
              <select value={tariffType} onChange={(e) => setTariffType(e.target.value)} className="min-h-[38px] w-full rounded-xl border border-hairline bg-background px-3 py-2">
                <option value="flat">Flat Energy Tariff</option>
                <option value="tou">Time-of-Use (TOU)</option>
              </select>
            </label>
            <label className="space-y-1">
              <span>Currency (ISO Code)</span>
              <input value={currency} onChange={(e) => setCurrency(e.target.value)} className="min-h-[38px] w-full rounded-xl border border-hairline bg-background px-3 py-2" />
            </label>
            <label className="space-y-1">
              <span>Flat Rate (/kWh)</span>
              <input type="number" step="0.1" value={flatRate} onChange={(e) => setFlatRate(Number(e.target.value))} className="min-h-[38px] w-full rounded-xl border border-hairline bg-background px-3 py-2 font-mono tabular-nums" />
            </label>
            <label className="space-y-1">
              <span>Carbon Factor (kg CO2/kWh)</span>
              <input type="number" step="0.01" value={carbonFactor} onChange={(e) => setCarbonFactor(Number(e.target.value))} className="min-h-[38px] w-full rounded-xl border border-hairline bg-background px-3 py-2 font-mono tabular-nums" />
            </label>
            {tariffType === "tou" && (
              <>
                <label className="space-y-1">
                  <span>Peak Rate (/kWh)</span>
                  <input type="number" step="0.1" value={peakRate} onChange={(e) => setPeakRate(Number(e.target.value))} className="min-h-[38px] w-full rounded-xl border border-hairline bg-background px-3 py-2 font-mono tabular-nums" />
                </label>
                <label className="space-y-1">
                  <span>Off-Peak Rate (/kWh)</span>
                  <input type="number" step="0.1" value={offpeakRate} onChange={(e) => setOffpeakRate(Number(e.target.value))} className="min-h-[38px] w-full rounded-xl border border-hairline bg-background px-3 py-2 font-mono tabular-nums" />
                </label>
              </>
            )}
            <button
              type="submit"
              disabled={!tariffLoaded || savingTariff}
              className="min-h-[40px] sm:col-span-2 rounded-xl bg-glow px-4 py-2 font-semibold text-black hover:opacity-90 disabled:opacity-40"
            >
              {savingTariff ? "Saving Tariff Schedule…" : "Save Tariff Schedule"}
            </button>
          </form>
          <div className="text-[11px] text-muted-foreground">
            {!tariffLoaded && !err ? "Loading saved tariff schedule… · " : ""}Active saved tariff rules: {loadedTariffs.length}
          </div>
        </section>

        <section aria-label="Units and Notification Preferences" className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <SlidersHorizontal className="size-4 text-forecast" aria-hidden="true" />
            <h2 className="text-base font-semibold">Display Units &amp; Notification Preferences</h2>
          </div>
          <p className="text-xs text-muted-foreground">
            Saved in this browser only ({storageUnavailable ? "session memory only" : "localStorage"}) per signed-in account.
          </p>

          <label className="block space-y-1 text-xs">
            <span className="text-muted-foreground">Telemetry Power &amp; Energy Unit Scale</span>
            <select
              value={prefs.unitMode}
              onChange={(e) => updatePref("unitMode", e.target.value as EnergyUnitMode)}
              className="min-h-[38px] block w-full rounded-xl border border-hairline bg-background px-3 py-2"
            >
              <option value="w_kwh">Standard Metric (Watts · kWh)</option>
              <option value="kw_kwh">Kilowatt Scale (kW · kWh)</option>
            </select>
          </label>

          <div className="space-y-2 border-t border-hairline pt-3 text-xs">
            <div className="flex items-center gap-1.5 font-medium text-foreground">
              <Bell className="size-3.5 text-glow" aria-hidden="true" /> Alert Triggers
            </div>
            {(
              [
                ["notifyOverload", "Overload review alerts (> 100% power limit)"],
                ["notifyNearLimit", "Near-limit warnings (>= 80% capacity)"],
                ["notifyAnomaly", "AI anomaly detection alerts"],
                ["notifyConnection", "WebSocket meter connection status updates"],
              ] as const
            ).map(([key, label]) => (
              <label key={key} className="flex items-center justify-between gap-3 rounded-xl border border-hairline bg-background/60 px-3 py-2.5 cursor-pointer hover:border-glow/40">
                <span>{label}</span>
                <input
                  type="checkbox"
                  checked={prefs[key]}
                  onChange={(e) => updatePref(key, e.target.checked)}
                  className="size-4 accent-[var(--glow)]"
                />
              </label>
            ))}
          </div>
        </section>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <section aria-label="Organization Profile and API Keys" className="glass-panel rounded-2xl p-5 space-y-4">
          <h2 className="text-base font-semibold">Organization Profile &amp; Meter API Keys</h2>
          <div className="rounded-xl border border-hairline bg-surface/70 p-3 text-xs space-y-1">
            <div>User: <strong>{user.full_name}</strong> ({user.email})</div>
            <div className="text-muted-foreground">Organization ID: {user.org_id} · Role: {user.role}</div>
          </div>
          <div className="grid gap-2 sm:grid-cols-[1fr_auto] items-end text-xs">
            <label className="space-y-1">
              <span className="text-muted-foreground">API Key Label</span>
              <input
                value={keyName}
                onChange={(e) => setKeyName(e.target.value)}
                className="min-h-[38px] w-full rounded-xl border border-hairline bg-background px-3 py-2"
              />
            </label>
            <button
              type="button"
              disabled={creatingKey}
              aria-busy={creatingKey}
              onClick={async () => {
                if (creatingKey) return;
                setErr(null);
                setCreatingKey(true);
                try {
                  const res = await api.createApiKey(token, keyName.trim() || "API Key");
                  if (!mountedRef.current) return;
                  setGeneratedKey(res.api_key);
                  setMsg(res.warning);
                } catch (e) {
                  if (!mountedRef.current) return;
                  setErr((e as Error).message);
                } finally {
                  if (mountedRef.current) setCreatingKey(false);
                }
              }}
              className="min-h-[38px] rounded-xl border border-hairline px-3.5 py-2 hover:border-glow/40 disabled:opacity-40"
            >
              {creatingKey ? "Generating…" : "Generate Org API Key"}
            </button>
          </div>
          {generatedKey && (
            <div role="status" className="rounded-xl border border-glow/40 bg-glow/10 p-3 font-mono text-xs break-all text-glow">
              {generatedKey}
            </div>
          )}
        </section>

        <section aria-label="Account Password and Session Security" className="glass-panel rounded-2xl p-5 space-y-3">
          <div className="flex items-center gap-2">
            <Lock className="size-4 text-muted-foreground" aria-hidden="true" />
            <h2 className="text-base font-semibold">Password &amp; Session Security</h2>
          </div>
          <p className="text-xs text-muted-foreground leading-relaxed">
            Self-service password rotation is not exposed by the current backend authentication service (<code className="font-mono">/api/v1/auth/*</code>). Use Sign Out in the navigation footer to revoke active HttpOnly session cookies, or issue scoped machine API keys for gateway devices.
          </p>
          <div className="rounded-xl border border-dashed border-hairline bg-background/60 p-3 text-[11px] text-muted-foreground">
            Session protection: HttpOnly cookies with CSRF verification enabled. Contact your organization owner or administrator to reset credentials externally.
          </div>
        </section>
      </div>
    </div>
  );
}
