import { useState } from "react";
import { Cpu } from "lucide-react";
import { V1Building, api } from "../lib/api";

export interface AppliancesPageProps {
  token: string;
  selectedBuilding: V1Building | undefined;
  nilmEligibility: Record<string, unknown> | null;
  nilmLatest: Record<string, unknown> | null;
  nilmMetrics: Record<string, unknown> | null;
  appliances: Array<Record<string, unknown>>;
  onRefreshBuilding: () => Promise<void>;
}

export default function AppliancesPage({
  token,
  selectedBuilding,
  nilmEligibility,
  nilmLatest,
  nilmMetrics,
  appliances,
  onRefreshBuilding,
}: AppliancesPageProps) {
  const [newType, setNewType] = useState("hvac_water_heater");
  const [newName, setNewName] = useState("");
  const [newWatts, setNewWatts] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  if (!selectedBuilding) {
    return <div className="glass-panel rounded-3xl p-6 text-xs text-muted-foreground">Select a residential building to run Circuit NILM disaggregation.</div>;
  }

  return (
    <div className="space-y-6">
      {(msg || err) && (
        <div role={err ? "alert" : "status"} className={`rounded-2xl border px-4 py-3 text-xs ${err ? "border-amber/40 bg-amber/10 text-amber" : "border-glow/40 bg-glow/10 text-glow"}`}>
          {err || msg}
        </div>
      )}

      <div className="glass-panel rounded-3xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Cpu className="size-4 text-glow" />
            <div>
              <h2 className="text-base font-semibold">Residential Circuit-Level NILM (Causal Seq2Point CNN)</h2>
              <p className="text-xs text-muted-foreground">
                Estimates circuit-level loads (`kitchen_submeter`, `laundry_submeter`, `hvac_water_heater`) strictly from &lt;=60s residential whole-home meters; external REFIT/UK-DALE/REDD plug datasets remain BLOCKED.
              </p>
            </div>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              setErr(null);
              setMsg(null);
              try {
                const stream = await api.fetchUciBenchmarkStream(token, 180);
                await api.runNilmInference(token, {
                  building_id: selectedBuilding.building_id,
                  unit: stream.unit,
                  sampling_interval_seconds: stream.sampling_interval_seconds,
                  readings: stream.readings,
                });
                setMsg(`Executed causal CNN disaggregation on ${stream.readings.length} 1-min UCI benchmark readings (clearly labelled as external benchmark stream).`);
                await onRefreshBuilding();
              } catch (e) {
                setErr((e as Error).message);
              } finally {
                setBusy(false);
              }
            }}
            className="rounded-xl bg-glow px-4 py-2 text-xs font-semibold text-black hover:opacity-90 disabled:opacity-40"
          >
            {busy ? "Disaggregating…" : "Run on 180m UCI Benchmark"}
          </button>
        </div>

        {nilmEligibility && (
          <div className="rounded-2xl border border-hairline bg-card/60 p-3 text-xs space-y-1">
            <div>
              Eligibility: <strong>{String(nilmEligibility.status_code)}</strong> · Eligible: {String(nilmEligibility.eligible)} · Sampling: {String(nilmEligibility.sampling_interval_seconds)}s
            </div>
            <div className="text-muted-foreground">{String(nilmEligibility.provenance_disclosure)}</div>
          </div>
        )}

        {nilmLatest && (
          <div className="rounded-2xl border border-hairline bg-card/70 p-4 text-xs space-y-2">
            <div className="font-semibold text-foreground">Latest Estimated Circuit Breakdown (Not Submeter Measured)</div>
            <pre className="max-h-64 overflow-auto font-mono text-[11px] text-muted-foreground">{JSON.stringify(nilmLatest, null, 2)}</pre>
          </div>
        )}
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <div className="glass-panel rounded-3xl p-5 space-y-3">
          <h3 className="text-sm font-semibold">Confirmed Building Circuit Inventory ({appliances.length})</h3>
          <form
            className="flex flex-wrap gap-2 text-xs"
            onSubmit={async (e) => {
              e.preventDefault();
              setErr(null);
              try {
                await api.registerAppliance(token, {
                  building_id: selectedBuilding.building_id,
                  appliance_type_code: newType,
                  name: newName.trim(),
                  rated_power_w: newWatts ? Number(newWatts) : undefined,
                });
                setNewName("");
                setNewWatts("");
                setMsg("Circuit registered cleanly.");
                await onRefreshBuilding();
              } catch (ex) {
                setErr((ex as Error).message);
              }
            }}
          >
            <select value={newType} onChange={(e) => setNewType(e.target.value)} className="rounded-xl border border-hairline bg-background px-2.5 py-2">
              <option value="kitchen_submeter">Kitchen Circuit</option>
              <option value="laundry_submeter">Laundry &amp; Fridge Circuit</option>
              <option value="hvac_water_heater">HVAC &amp; Water Heater</option>
            </select>
            <input required placeholder="Circuit label" value={newName} onChange={(e) => setNewName(e.target.value)} className="flex-1 min-w-[120px] rounded-xl border border-hairline bg-background px-3 py-2" />
            <input type="number" placeholder="Rated W" value={newWatts} onChange={(e) => setNewWatts(e.target.value)} className="w-24 rounded-xl border border-hairline bg-background px-3 py-2" />
            <button type="submit" className="rounded-xl border border-hairline px-3 py-2 hover:border-glow/40">Add Circuit</button>
          </form>
          <ul className="space-y-1.5 text-xs text-muted-foreground">
            {appliances.map((ap, i) => (
              <li key={String(ap.id ?? i)} className="rounded-xl border border-hairline px-3 py-2">
                {String(ap.name)} · <span className="font-mono">{String(ap.appliance_type_code)}</span>
              </li>
            ))}
          </ul>
        </div>

        <div className="glass-panel rounded-3xl p-5 space-y-2">
          <h3 className="text-sm font-semibold">Verified UCI NILM Holdout Evaluation</h3>
          {nilmMetrics ? (
            <pre className="max-h-64 overflow-auto rounded-2xl border border-hairline bg-background p-3 font-mono text-[11px] text-muted-foreground">
              {JSON.stringify(nilmMetrics, null, 2)}
            </pre>
          ) : (
            <p className="text-xs text-muted-foreground">Loading evaluation metrics…</p>
          )}
        </div>
      </div>
    </div>
  );
}
