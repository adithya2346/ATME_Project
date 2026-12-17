import { useState } from "react";
import { AlertTriangle, Factory, Zap } from "lucide-react";
import { AnomalyItem, RecommendationResponse, V1Building, api } from "../lib/api";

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
  const [err, setErr] = useState<string | null>(null);

  if (!selectedBuilding) {
    return (
      <div className="glass-panel rounded-3xl p-6 text-xs text-muted-foreground">
        Select a building to inspect anomalies, optimization savings, and industrial analytics.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {err && (
        <div role="alert" className="rounded-2xl border border-destructive/40 bg-destructive/10 px-4 py-3 text-xs text-destructive">
          {err}
        </div>
      )}

      {section === "anomalies" && (
        <div className="glass-panel rounded-3xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <AlertTriangle className="size-4 text-amber" />
            <div>
              <h2 className="text-base font-semibold">Anomaly Detection & Investigation Queue ({anomalies.length})</h2>
              <p className="text-xs text-muted-foreground">Separates meter data-quality issues from operational consumption spikes.</p>
            </div>
          </div>

          {!anomalies.length ? (
            <p className="text-xs text-muted-foreground">No anomalous readings detected for {selectedBuilding.display_name}.</p>
          ) : (
            <div className="space-y-3">
              {anomalies.map((a, idx) => (
                <div key={`${a.id ?? idx}-${a.timestamp}`} className="rounded-2xl border border-hairline bg-card/60 p-4 text-xs space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold text-foreground">
                      [{a.severity.toUpperCase()}] {a.anomaly_class} — {a.timestamp}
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
                            className="rounded-lg border border-hairline px-2 py-1 capitalize hover:border-glow/40"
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
        </div>
      )}

      {section === "optimization" && (
        <div className="glass-panel rounded-3xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Zap className="size-4 text-glow" />
            <div>
              <h2 className="text-base font-semibold">Tariff-Aware Energy Optimization Recommendations</h2>
              <p className="text-xs text-muted-foreground">
                {recs?.disclaimer || "Hypothetical estimates calculated strictly from observed load under configured tariff assumptions."}
              </p>
            </div>
          </div>

          {!recs?.recommendations?.length ? (
            <p className="text-xs text-muted-foreground">No optimization recommendations generated yet; ingest additional readings first.</p>
          ) : (
            <div className="space-y-3">
              {recs.recommendations.map((r, i) => (
                <div key={r.rule_key ?? i} className="rounded-2xl border border-hairline bg-card/60 p-4 text-xs space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold text-foreground">{r.title}</div>
                    <div className="flex items-center gap-2">
                      <span className="rounded-full border border-glow/30 bg-glow/10 px-2.5 py-0.5 text-glow">
                        Est. {r.estimated_daily_saving_kwh.toFixed(2)} kWh/d · {r.currency} {r.estimated_cost_saving.toFixed(2)}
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
                          className="rounded-lg border border-hairline bg-background px-2 py-1 text-[11px]"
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
        </div>
      )}

      {section === "industrial" && (
        <div className="glass-panel rounded-3xl p-5 space-y-3">
          <div className="flex items-center gap-2">
            <Factory className="size-4 text-glow" />
            <div>
              <h2 className="text-base font-semibold">Industrial Shift & Load-Factor Analytics</h2>
              <p className="text-xs text-muted-foreground">Distinguishes integrated interval kWh from interval-average demand kW without inventing machinery schedules.</p>
            </div>
          </div>
          {industrial ? (
            <pre className="max-h-96 overflow-auto rounded-2xl border border-hairline bg-background p-4 font-mono text-[11px] text-muted-foreground">
              {JSON.stringify(industrial, null, 2)}
            </pre>
          ) : (
            <p className="text-xs text-muted-foreground">No industrial shift analytics available for current readings.</p>
          )}
        </div>
      )}
    </div>
  );
}
