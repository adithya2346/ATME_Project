import { useState } from "react";
import { AlertTriangle, Factory, Zap } from "lucide-react";
import { AnomalyItem, RecommendationResponse, V1Building, api } from "../lib/api";
import { formatCurrency, formatKwh, formatKw, formatTimestampWithZone } from "../lib/format";
import { EmptyState, KpiCard, PageHeader } from "../components/ui/Primitives";

export interface InsightsPageProps {
  token: string;
  section: "anomalies" | "optimization" | "industrial";
  selectedBuilding: V1Building | undefined;
  anomalies: AnomalyItem[];
  recs: RecommendationResponse | null;
  industrial: Record<string, unknown> | null;
  onRefreshBuilding: () => Promise<void>;
}

export default function InsightsPage({
  token,
  section,
  selectedBuilding,
  anomalies,
  recs,
  industrial,
  onRefreshBuilding,
}: InsightsPageProps) {
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [severityFilter, setSeverityFilter] = useState<"all" | "high" | "medium" | "low">("all");
  const [err, setErr] = useState<string | null>(null);

  const pageMeta = {
    anomalies: {
      title: "Anomaly Detection & Investigation Queue",
      subtitle: "Separates meter data-quality faults from operational consumption spikes with investigation tracking.",
    },
    optimization: {
      title: "Tariff-Aware Optimization Savings",
      subtitle: "Estimated opportunities derived strictly from observed load intervals under facility tariff assumptions.",
    },
    industrial: {
      title: "Industrial Shift & Load-Factor Analytics",
      subtitle: "Separates integrated interval energy (kWh) from interval-average demand (kW) without inventing schedules.",
    },
  }[section];

  if (!selectedBuilding) {
    return (
      <div className="space-y-6">
        <PageHeader eyebrow="INTELLIGENCE" title={pageMeta.title} subtitle={pageMeta.subtitle} />
        <EmptyState
          title="No facility selected"
          description="Select a building from the top facility bar to inspect anomalies, optimization savings, and industrial analytics."
        />
      </div>
    );
  }

  const filteredAnomalies = anomalies.filter(
    (a) => severityFilter === "all" || a.severity.toLowerCase() === severityFilter
  );

  const indNum = (k: string): number | null => {
    const v = industrial?.[k];
    return typeof v === "number" && Number.isFinite(v) ? v : null;
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={`${selectedBuilding.display_name} · ${selectedBuilding.timezone}`}
        title={pageMeta.title}
        subtitle={pageMeta.subtitle}
      />

      {err && (
        <div role="alert" className="rounded-xl border border-destructive/40 bg-destructive/10 px-4 py-3 text-xs text-destructive">
          {err}
        </div>
      )}

      {section === "anomalies" && (
        <section aria-label="Anomaly Investigation Queue" className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <AlertTriangle className="size-4 text-signal" aria-hidden="true" />
              <h2 className="text-base font-semibold">Detected Events ({filteredAnomalies.length})</h2>
            </div>
            <div role="group" aria-label="Filter anomalies by severity" className="flex flex-wrap gap-1.5 text-xs">
              {(["all", "high", "medium", "low"] as const).map((sev) => (
                <button
                  key={sev}
                  type="button"
                  aria-pressed={severityFilter === sev}
                  onClick={() => setSeverityFilter(sev)}
                  className={`min-h-[32px] rounded-lg border px-2.5 py-1 capitalize ${
                    severityFilter === sev ? "border-glow bg-glow/15 text-glow" : "border-hairline text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {sev}
                </button>
              ))}
            </div>
          </div>

          {!filteredAnomalies.length ? (
            <EmptyState
              title="No matching anomalous readings"
              description={`No ${severityFilter === "all" ? "" : `${severityFilter}-severity `}anomalies detected for ${selectedBuilding.display_name}.`}
            />
          ) : (
            <div className="space-y-3">
              {filteredAnomalies.map((a, idx) => (
                <div key={`${a.id ?? idx}-${a.timestamp}`} className="rounded-xl border border-hairline bg-surface/60 p-4 text-xs space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold text-foreground">
                      [{a.severity.toUpperCase()}] {a.anomaly_class} —{" "}
                      {formatTimestampWithZone(a.timestamp, selectedBuilding.timezone)}
                    </div>
                    <span className="rounded-full border border-hairline px-2.5 py-0.5 text-[11px] uppercase text-muted-foreground">
                      {a.investigation_status}
                    </span>
                  </div>
                  <p className="text-muted-foreground">{a.supporting_explanation}</p>
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted-foreground">
                    <span>
                      Observed: {a.observed_value ?? "N/A"} kWh · Expected: {a.expected_value ?? "N/A"} kWh · Method: {a.detection_method}
                    </span>
                    {a.id !== undefined && (
                      <div className="flex gap-1.5">
                        {(["acknowledged", "resolved", "dismissed"] as const).map((st) => (
                          <button
                            key={st}
                            type="button"
                            disabled={busyKey === `${a.id}-${st}`}
                            onClick={async () => {
                              setBusyKey(`${a.id}-${st}`);
                              setErr(null);
                              try {
                                await api.updateAnomalyStatus(token, selectedBuilding.building_id, a.id!, {
                                  investigation_status: st,
                                });
                                await onRefreshBuilding();
                              } catch (e) {
                                setErr((e as Error).message);
                              } finally {
                                setBusyKey(null);
                              }
                            }}
                            className="min-h-[32px] rounded-lg border border-hairline px-2.5 py-1 capitalize hover:border-glow/40"
                          >
                            {st}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {section === "optimization" && (
        <section aria-label="Optimization Savings" className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Zap className="size-4 text-glow" aria-hidden="true" />
              <h2 className="text-base font-semibold">Estimated Tariff-Aware Opportunities</h2>
            </div>
            {recs?.tariff_summary && (
              <span className="font-mono text-[11px] text-muted-foreground">
                Tariff: {formatCurrency(recs.tariff_summary.flat_rate_per_kwh, recs.tariff_summary.currency)}/kWh ({recs.tariff_summary.assumption_source})
              </span>
            )}
          </div>

          <p className="text-xs text-muted-foreground">
            {recs?.disclaimer || "Hypothetical estimates calculated strictly from observed load under configured tariff assumptions."}
          </p>

          {!recs?.recommendations?.length ? (
            <EmptyState
              title="No optimization recommendations yet"
              description="Ingest additional interval readings so rule thresholds can evaluate overnight, weekend, and peak opportunities."
            />
          ) : (
            <div className="space-y-3">
              {recs.recommendations.map((r, i) => (
                <div key={r.rule_key ?? i} className="rounded-xl border border-hairline bg-surface/60 p-4 text-xs space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold text-foreground">{r.title}</div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded-full border border-glow/30 bg-glow/10 px-2.5 py-0.5 text-glow">
                        Estimated: {r.estimated_daily_saving_kwh.toFixed(2)} kWh/d ·{" "}
                        {formatCurrency(r.estimated_cost_saving, r.currency)} ({r.analysis_window_days}d window)
                      </span>
                      {r.rule_key && (
                        <select
                          aria-label={`Status for ${r.title}`}
                          value={r.tracking_status || "open"}
                          onChange={async (e) => {
                            setErr(null);
                            try {
                              await api.updateRecommendationStatus(token, selectedBuilding.building_id, {
                                rule_key: r.rule_key!,
                                status: e.target.value as "open" | "in_progress" | "implemented" | "dismissed",
                              });
                              await onRefreshBuilding();
                            } catch (ex) {
                              setErr((ex as Error).message);
                            }
                          }}
                          className="min-h-[32px] rounded-lg border border-hairline bg-background px-2 py-1 text-[11px]"
                        >
                          <option value="open">Open</option>
                          <option value="in_progress">In Progress</option>
                          <option value="implemented">Implemented</option>
                          <option value="dismissed">Dismissed</option>
                        </select>
                      )}
                    </div>
                  </div>
                  <p className="text-muted-foreground">{r.reason}</p>
                  <div className="font-mono text-[11px] text-muted-foreground">Formula: {r.formula}</div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {section === "industrial" && (
        <section aria-label="Industrial Shift Analytics" className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Factory className="size-4 text-glow" aria-hidden="true" />
            <h2 className="text-base font-semibold">Industrial Shift &amp; Load-Factor Breakdown</h2>
          </div>

          {!industrial || Object.keys(industrial).length === 0 ? (
            <EmptyState
              title="No industrial shift analytics available"
              description="Ingest industrial facility intervals to compute load-factor, peak demand (kW), and total energy (kWh) metrics."
            />
          ) : (
            <div className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <KpiCard
                  label="Total Observed Energy"
                  value={indNum("total_kwh") !== null ? formatKwh(indNum("total_kwh")) : String(industrial.status ?? "Available")}
                  subtext="Integrated interval energy (kWh)"
                />
                <KpiCard
                  label="Peak Demand (Avg Interval)"
                  value={indNum("peak_kw") !== null ? formatKw(indNum("peak_kw")) : "Not available"}
                  tone="signal"
                  subtext="Distinct from integrated kWh"
                />
                <KpiCard
                  label="Load Factor"
                  value={indNum("load_factor") !== null ? `${(indNum("load_factor")! * 100).toFixed(1)}%` : "Not available"}
                  tone="glow"
                  subtext="Mean demand / Peak demand"
                />
                <KpiCard
                  label="Off-Shift Base Share"
                  value={indNum("off_shift_share_pct") !== null ? `${indNum("off_shift_share_pct")!.toFixed(1)}%` : "Not available"}
                  subtext={String(industrial.building_category || selectedBuilding.building_category)}
                />
              </div>

              <div className="overflow-x-auto rounded-xl border border-hairline bg-background p-3">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-hairline text-muted-foreground">
                      <th scope="col" className="py-1.5 pr-3">Metric</th>
                      <th scope="col" className="py-1.5">Value</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(industrial)
                      .filter(([, v]) => typeof v !== "object" || v === null)
                      .map(([k, v]) => (
                        <tr key={k} className="border-b border-hairline/40 font-mono text-[11px]">
                          <td className="py-1.5 pr-3 text-muted-foreground">{k}</td>
                          <td className="py-1.5 text-foreground">{v === null ? "Not available" : String(v)}</td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>

              <details className="rounded-xl border border-hairline bg-background/60 p-3 text-xs">
                <summary className="cursor-pointer font-mono text-[11px] text-muted-foreground hover:text-foreground">
                  Developer View — Raw Industrial Payload JSON
                </summary>
                <pre className="mt-2 max-h-64 overflow-auto font-mono text-[11px] text-muted-foreground">
                  {JSON.stringify(industrial, null, 2)}
                </pre>
              </details>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
