import { useState } from "react";
import { Cpu } from "lucide-react";
import { V1Building, api } from "../lib/api";
import { EmptyState, KpiCard, PageHeader } from "../components/ui/Primitives";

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
    return (
      <div className="space-y-6">
        <PageHeader
          eyebrow="NILM DISAGGREGATION"
          title="Residential Circuit-Level NILM"
          subtitle="Causal Seq2Point CNN circuit estimates for residential meters with <=60s sampling."
        />
        <EmptyState
          title="No residential facility selected"
          description="Select a residential building to run or inspect Circuit NILM disaggregation."
        />
      </div>
    );
  }

  const circuitSummaries = Array.isArray(nilmLatest?.summary_by_circuit)
    ? (nilmLatest.summary_by_circuit as Array<Record<string, unknown>>)
    : [];
  const evalTestMetrics = (nilmMetrics?.test_metrics as Record<string, Record<string, unknown>> | undefined) ?? null;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={`${selectedBuilding.display_name} · ${selectedBuilding.building_category}`}
        title="Residential Circuit-Level NILM (Causal Seq2Point CNN)"
        subtitle="Estimates kitchen_submeter, laundry_submeter, and hvac_water_heater strictly from <=60s whole-home meters (is_measured=false). REFIT/UK-DALE/REDD archives remain BLOCKED."
        actions={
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
            className="min-h-[38px] rounded-xl bg-glow px-4 py-2 text-xs font-semibold text-black hover:opacity-90 disabled:opacity-40"
          >
            {busy ? "Disaggregating…" : "Run on 180m UCI Benchmark"}
          </button>
        }
      />

      {(msg || err) && (
        <div role={err ? "alert" : "status"} className={`rounded-xl border px-4 py-3 text-xs ${err ? "border-amber/40 bg-amber/10 text-amber" : "border-glow/40 bg-glow/10 text-glow"}`}>
          {err || msg}
        </div>
      )}

      <section aria-label="Circuit NILM Eligibility and Latest Output" className="glass-panel rounded-2xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Cpu className="size-4 text-glow" aria-hidden="true" />
            <h2 className="text-base font-semibold">Latest Estimated Circuit Breakdown (Not Submeter Measured)</h2>
          </div>
          <span className="rounded-full border border-hairline bg-surface px-2.5 py-0.5 font-mono text-[10px] uppercase text-muted-foreground">
            Estimated (is_measured=false)
          </span>
        </div>

        {nilmEligibility && (
          <div className="rounded-xl border border-hairline bg-surface/60 p-3 text-xs space-y-1">
            <div>
              Eligibility: <strong>{String(nilmEligibility.status_code)}</strong> · Eligible:{" "}
              {String(nilmEligibility.eligible)} · Sampling: {String(nilmEligibility.sampling_interval_seconds)}s
            </div>
            <div className="text-muted-foreground">{String(nilmEligibility.provenance_disclosure)}</div>
          </div>
        )}

        {nilmLatest ? (
          <div className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-3">
              <KpiCard
                label="Whole-Home Aggregate"
                value={`${Number(nilmLatest.aggregate_energy_kwh ?? 0).toFixed(3)} kWh`}
                subtext={`Run ${String(nilmLatest.run_id ?? "latest")}`}
              />
              <KpiCard
                label="Disaggregated Circuits (Est.)"
                value={`${Number(nilmLatest.disaggregated_energy_kwh ?? 0).toFixed(3)} kWh`}
                tone="glow"
                subtext="Estimated circuit sum"
              />
              <KpiCard
                label="Unallocated Residual"
                value={`${Number(nilmLatest.unallocated_residual_kwh ?? 0).toFixed(3)} kWh`}
                tone="signal"
                subtext="Lighting, electronics & unmodeled loads"
              />
            </div>

            {circuitSummaries.length > 0 && (
              <div className="overflow-x-auto rounded-xl border border-hairline bg-background p-2">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-hairline text-muted-foreground">
                      <th scope="col" className="py-1.5 pr-3">Circuit Class</th>
                      <th scope="col" className="py-1.5 pr-3">Estimated Energy (kWh)</th>
                      <th scope="col" className="py-1.5 pr-3">Share (%)</th>
                      <th scope="col" className="py-1.5 pr-3">Peak Power (W)</th>
                      <th scope="col" className="py-1.5">Provenance</th>
                    </tr>
                  </thead>
                  <tbody>
                    {circuitSummaries.map((c, idx) => (
                      <tr key={`${String(c.appliance_type_code ?? idx)}`} className="border-b border-hairline/40 font-mono text-[11px]">
                        <td className="py-1.5 pr-3 text-foreground">{String(c.display_name ?? c.appliance_type_code)}</td>
                        <td className="py-1.5 pr-3 tabular-nums">{Number(c.estimated_energy_kwh ?? 0).toFixed(3)}</td>
                        <td className="py-1.5 pr-3 tabular-nums">{(Number(c.share_of_aggregate ?? 0) * 100).toFixed(1)}%</td>
                        <td className="py-1.5 pr-3 tabular-nums">{Number(c.peak_power_w ?? 0).toFixed(0)} W</td>
                        <td className="py-1.5 text-muted-foreground">{c.is_measured === true ? "Measured" : "NILM Estimate"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <details className="rounded-xl border border-hairline bg-background/60 p-3 text-xs">
              <summary className="cursor-pointer font-mono text-[11px] text-muted-foreground hover:text-foreground">
                Developer View — Raw NILM Run JSON
              </summary>
              <pre className="mt-2 max-h-60 overflow-auto font-mono text-[11px] text-muted-foreground">
                {JSON.stringify(nilmLatest, null, 2)}
              </pre>
            </details>
          </div>
        ) : (
          <EmptyState
            title="No NILM inference runs stored yet"
            description="Run disaggregation on a <=60s residential stream or click 'Run on 180m UCI Benchmark' above."
          />
        )}
      </section>

      <div className="grid gap-5 lg:grid-cols-2">
        <section aria-label="Confirmed Building Circuit Inventory" className="glass-panel rounded-2xl p-5 space-y-3">
          <h2 className="text-sm font-semibold">Confirmed Building Circuit Inventory ({appliances.length})</h2>
          <form
            className="grid gap-2 sm:grid-cols-[12rem_1fr_7rem_auto] items-end text-xs"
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
            <label className="space-y-1">
              <span className="text-muted-foreground">Circuit Class</span>
              <select
                value={newType}
                onChange={(e) => setNewType(e.target.value)}
                className="w-full rounded-xl border border-hairline bg-background px-2.5 py-2"
              >
                <option value="kitchen_submeter">Kitchen Circuit</option>
                <option value="laundry_submeter">Laundry &amp; Fridge Circuit</option>
                <option value="hvac_water_heater">HVAC &amp; Water Heater</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Circuit Label</span>
              <input
                required
                placeholder="e.g. Split AC Circuit"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2"
              />
            </label>
            <label className="space-y-1">
              <span className="text-muted-foreground">Rated W</span>
              <input
                type="number"
                placeholder="Optional"
                value={newWatts}
                onChange={(e) => setNewWatts(e.target.value)}
                className="w-full rounded-xl border border-hairline bg-background px-3 py-2"
              />
            </label>
            <button type="submit" className="min-h-[38px] rounded-xl border border-hairline px-3 py-2 hover:border-glow/40">
              Add Circuit
            </button>
          </form>
          {appliances.length === 0 ? (
            <p className="text-xs text-muted-foreground">No confirmed circuit inventory items registered yet.</p>
          ) : (
            <ul className="space-y-1.5 text-xs text-muted-foreground">
              {appliances.map((ap, i) => (
                <li key={String(ap.id ?? i)} className="rounded-xl border border-hairline px-3 py-2">
                  {String(ap.name)} · <span className="font-mono">{String(ap.appliance_type_code)}</span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-label="Verified UCI NILM Holdout Evaluation" className="glass-panel rounded-2xl p-5 space-y-3">
          <h2 className="text-sm font-semibold">Verified UCI NILM Holdout Evaluation</h2>
          {evalTestMetrics ? (
            <div className="space-y-3">
              <div className="overflow-x-auto rounded-xl border border-hairline bg-background p-2">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-hairline text-muted-foreground">
                      <th scope="col" className="py-1.5 pr-3">Circuit</th>
                      <th scope="col" className="py-1.5 pr-3">MAE (W)</th>
                      <th scope="col" className="py-1.5 pr-3">RMSE (W)</th>
                      <th scope="col" className="py-1.5">Active F1</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(evalTestMetrics)
                      .filter(([, v]) => typeof v === "object" && v !== null)
                      .map(([circuit, m]) => (
                        <tr key={circuit} className="border-b border-hairline/40 font-mono text-[11px]">
                          <td className="py-1.5 pr-3 text-foreground">{circuit}</td>
                          <td className="py-1.5 pr-3 tabular-nums">{String(m.mae_w ?? m.mae ?? "—")}</td>
                          <td className="py-1.5 pr-3 tabular-nums">{String(m.rmse_w ?? m.rmse ?? "—")}</td>
                          <td className="py-1.5 tabular-nums">{String(m.f1 ?? "—")}</td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
              <details className="rounded-xl border border-hairline bg-background/60 p-3 text-xs">
                <summary className="cursor-pointer font-mono text-[11px] text-muted-foreground hover:text-foreground">
                  Developer View — Full Holdout Evaluation JSON
                </summary>
                <pre className="mt-2 max-h-48 overflow-auto font-mono text-[11px] text-muted-foreground">
                  {JSON.stringify(nilmMetrics, null, 2)}
                </pre>
              </details>
            </div>
          ) : nilmMetrics ? (
            <details className="rounded-xl border border-hairline bg-background/60 p-3 text-xs" open>
              <summary className="cursor-pointer font-mono text-[11px] text-muted-foreground">Evaluation Metrics Payload</summary>
              <pre className="mt-2 max-h-48 overflow-auto font-mono text-[11px] text-muted-foreground">
                {JSON.stringify(nilmMetrics, null, 2)}
              </pre>
            </details>
          ) : (
            <p className="text-xs text-muted-foreground">Loading evaluation metrics…</p>
          )}
        </section>
      </div>
    </div>
  );
}
