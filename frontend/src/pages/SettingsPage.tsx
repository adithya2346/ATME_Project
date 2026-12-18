import {LimitCard} from "../components/AlertCenter";
import { useEffect, useRef, useState } from "react";
import { Settings } from "lucide-react";
import { AuthSession, V1Building, api } from "../lib/api";
import { isAbortError } from "../lib/apiCore";
import { PageHeader } from "../components/ui/Primitives";

export interface SettingsPageProps {
  token: string;
  user: AuthSession["user"];
  selectedBuilding: V1Building | undefined;
  tariffs: Array<Record<string, unknown>>;
  onRefreshAll: () => Promise<void>;
}

function pickTariffForBuilding(
  tariffs: Array<Record<string, unknown>>,
  buildingId: string | undefined
): Record<string, unknown> | undefined {
  if (buildingId) {
    const exact = tariffs.find((t) => t.building_id === buildingId);
    if (exact) return exact;
  }
  return tariffs.find((t) => t.building_id === null || t.building_id === undefined) ?? tariffs[0];
}

export default function SettingsPage({ token, user, selectedBuilding, tariffs, onRefreshAll }: SettingsPageProps) {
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
  const [generatedKey, setGeneratedKey] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const reqSeqRef = useRef(0);
  const buildingId = selectedBuilding?.building_id;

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

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="CONFIGURATION"
        title="Tariff, Carbon & Organization Settings"
        subtitle="Manage explicit tariff assumptions per facility and issue org-scoped machine API keys."
      />

      <LimitCard/>
      {(msg || err) && (
        <div role={err ? "alert" : "status"} className={`rounded-xl border px-4 py-3 text-xs ${err ? "border-destructive/40 bg-destructive/10 text-destructive" : "border-glow/40 bg-glow/10 text-glow"}`}>
          {err || msg}
        </div>
      )}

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
              <select value={tariffType} onChange={(e) => setTariffType(e.target.value)} className="w-full rounded-xl border border-hairline bg-background px-3 py-2">
                <option value="flat">Flat Energy Tariff</option>
                <option value="tou">Time-of-Use (TOU)</option>
              </select>
            </label>
            <label className="space-y-1">
              <span>Currency (ISO Code)</span>
              <input value={currency} onChange={(e) => setCurrency(e.target.value)} className="w-full rounded-xl border border-hairline bg-background px-3 py-2" />
            </label>
            <label className="space-y-1">
              <span>Flat Rate (/kWh)</span>
              <input type="number" step="0.1" value={flatRate} onChange={(e) => setFlatRate(Number(e.target.value))} className="w-full rounded-xl border border-hairline bg-background px-3 py-2" />
            </label>
            <label className="space-y-1">
              <span>Carbon Factor (kg CO2/kWh)</span>
              <input type="number" step="0.01" value={carbonFactor} onChange={(e) => setCarbonFactor(Number(e.target.value))} className="w-full rounded-xl border border-hairline bg-background px-3 py-2" />
            </label>
            {tariffType === "tou" && (
              <>
                <label className="space-y-1">
                  <span>Peak Rate (/kWh)</span>
                  <input type="number" step="0.1" value={peakRate} onChange={(e) => setPeakRate(Number(e.target.value))} className="w-full rounded-xl border border-hairline bg-background px-3 py-2" />
                </label>
                <label className="space-y-1">
                  <span>Off-Peak Rate (/kWh)</span>
                  <input type="number" step="0.1" value={offpeakRate} onChange={(e) => setOffpeakRate(Number(e.target.value))} className="w-full rounded-xl border border-hairline bg-background px-3 py-2" />
                </label>
              </>
            )}
            <button
              type="submit"
              disabled={!tariffLoaded || savingTariff}
              className="min-h-[38px] sm:col-span-2 rounded-xl bg-glow px-4 py-2 font-semibold text-black hover:opacity-90 disabled:opacity-40"
            >
              {savingTariff ? "Saving Tariff Schedule…" : "Save Tariff Schedule"}
            </button>
          </form>
          <div className="text-[11px] text-muted-foreground">
            {!tariffLoaded && !err ? "Loading saved tariff schedule… · " : ""}Active saved tariff rules: {loadedTariffs.length}
          </div>
        </section>

        <section aria-label="Organization Profile and API Keys" className="glass-panel rounded-2xl p-5 space-y-4">
          <h2 className="text-sm font-semibold">Organization Profile &amp; Meter API Keys</h2>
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
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2"
              />
            </label>
            <button
              type="button"
              onClick={async () => {
                setErr(null);
                try {
                  const res = await api.createApiKey(token, keyName.trim() || "API Key");
                  setGeneratedKey(res.api_key);
                  setMsg(res.warning);
                } catch (e) {
                  setErr((e as Error).message);
                }
              }}
              className="min-h-[38px] rounded-xl border border-hairline px-3.5 py-2 hover:border-glow/40"
            >
              Generate Org API Key
            </button>
          </div>
          {generatedKey && (
            <div role="status" className="rounded-xl border border-glow/40 bg-glow/10 p-3 font-mono text-xs break-all text-glow">
              {generatedKey}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
