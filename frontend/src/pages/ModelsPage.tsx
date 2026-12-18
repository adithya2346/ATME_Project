import { useEffect, useState } from "react";
import { Database } from "lucide-react";
import { api } from "../lib/api";
import { PageHeader } from "../components/ui/Primitives";

export interface ModelsPageProps {
  token: string;
  userRole: string;
  models: Array<Record<string, unknown>>;
  datasets: Array<Record<string, unknown>>;
  onRefreshAll: () => Promise<void>;
}

export default function ModelsPage({ token, userRole, models, datasets, onRefreshAll }: ModelsPageProps) {
  const [comparison, setComparison] = useState<Record<string, unknown> | null>(null);
  const [jobs, setJobs] = useState<Array<Record<string, unknown>>>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api.modelsComparison(token).then(setComparison).catch(() => {});
    api.listJobs(token).then((r) => setJobs(r.jobs)).catch(() => {});
  }, [token]);

  const v4Cmp = (comparison?.v4_comparison as Record<string, unknown> | null) ?? null;
  const seen = (v4Cmp?.seen_buildings_holdout as Record<string, Record<string, unknown>> | undefined) ?? null;
  const unseen = (v4Cmp?.unseen_buildings_holdout as Record<string, Record<string, unknown>> | undefined) ?? null;
  const singleVs = (v4Cmp?.single_building_vs_global as Record<string, unknown> | undefined) ?? null;
  const coldEval = (v4Cmp?.cold_start_unseen_evaluation as Record<string, Record<string, unknown>> | undefined) ?? null;
  const clf = (comparison?.classification_report as Record<string, unknown> | null) ?? null;
  const clfModels = (clf?.models as Record<string, Record<string, unknown>> | undefined) ?? null;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="ADMIN & PROVENANCE"
        title="Model Registry, Benchmarks & Datasets"
        subtitle="Inspect chronological & unseen holdout errors, SHA-256 artifact digests, licensed dataset provenance, and background training jobs."
      />

      {(msg || err) && (
        <div role={err ? "alert" : "status"} className={`rounded-xl border px-4 py-3 text-xs ${err ? "border-destructive/40 bg-destructive/10 text-destructive" : "border-glow/40 bg-glow/10 text-glow"}`}>
          {err || msg}
        </div>
      )}

      {seen && unseen && (
        <section aria-label="Forecasting Benchmarks" className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Database className="size-4 text-glow" aria-hidden="true" />
            <div>
              <h2 className="text-base font-semibold">Verified Forecasting Model Benchmarks (Chronological &amp; Unseen Holdout)</h2>
              <p className="text-xs text-muted-foreground">
                Side-by-side LightGBM vs XGBoost vs Ridge vs Seasonal Baseline on identical splits across 56 seen and 16 unseen buildings.
              </p>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-hairline text-muted-foreground">
                  <th scope="col" className="py-2 pr-3">Model</th>
                  <th scope="col" className="py-2 pr-3">Seen WAPE</th>
                  <th scope="col" className="py-2 pr-3">Seen MAE</th>
                  <th scope="col" className="py-2 pr-3">Unseen WAPE</th>
                  <th scope="col" className="py-2 pr-3">Unseen MAE</th>
                  <th scope="col" className="py-2">Latency (ms/10k)</th>
                </tr>
              </thead>
              <tbody>
                {Object.keys(seen).map((k) => (
                  <tr key={k} className="border-b border-hairline/40">
                    <td className="py-2 pr-3 font-mono">{k}</td>
                    <td className="py-2 pr-3">{String(seen[k]?.wape ?? "-")}%</td>
                    <td className="py-2 pr-3">{String(seen[k]?.mae ?? "-")} kWh</td>
                    <td className="py-2 pr-3">{String(unseen[k]?.wape ?? "-")}%</td>
                    <td className="py-2 pr-3">{String(unseen[k]?.mae ?? "-")} kWh</td>
                    <td className="py-2">{String(unseen[k]?.latency_ms_per_10k ?? "-")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {singleVs && (
            <dl className="grid gap-3 md:grid-cols-4 text-xs">
              <div className="rounded-xl border border-hairline p-3">
                <dt className="text-muted-foreground">Single-Building XGBoost (mean WAPE)</dt>
                <dd className="mt-1 font-semibold">{String(singleVs.single_building_xgboost_mean_wape)}%</dd>
              </div>
              <div className="rounded-xl border border-hairline p-3">
                <dt className="text-muted-foreground">Global XGBoost (mean WAPE)</dt>
                <dd className="mt-1 font-semibold text-glow">{String(singleVs.global_xgboost_mean_wape)}%</dd>
              </div>
              <div className="rounded-xl border border-hairline p-3">
                <dt className="text-muted-foreground">Global LightGBM (mean WAPE)</dt>
                <dd className="mt-1 font-semibold">{String(singleVs.global_lightgbm_mean_wape)}%</dd>
              </div>
              <div className="rounded-xl border border-hairline p-3">
                <dt className="text-muted-foreground">Lag-Free Cold-Start (0h history MAE)</dt>
                <dd className="mt-1 font-semibold text-signal">{String(coldEval?.unseen_with_area_and_calendar?.mae ?? "-")} kWh</dd>
              </div>
            </dl>
          )}
        </section>
      )}

      {clfModels && (
        <section aria-label="Load Classifier Comparison" className="glass-panel rounded-2xl p-5 space-y-3">
          <h2 className="text-sm font-semibold">5-Fold Site-Disjoint Load Classifier Comparison</h2>
          <p className="text-xs text-muted-foreground">{String(clf?.known_limitations ?? "")}</p>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-hairline text-muted-foreground">
                  <th scope="col" className="py-2 pr-3">Classifier</th>
                  <th scope="col" className="py-2 pr-3">Macro F1</th>
                  <th scope="col" className="py-2 pr-3">Weighted F1</th>
                  <th scope="col" className="py-2 pr-3">Accuracy</th>
                  <th scope="col" className="py-2">Selective Macro F1 (&ge;0.55)</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(clfModels).map(([k, v]) => (
                  <tr key={k} className="border-b border-hairline/40">
                    <td className="py-2 pr-3 font-mono">{k}</td>
                    <td className="py-2 pr-3">{String(v.macro_f1)}</td>
                    <td className="py-2 pr-3">{String(v.weighted_f1)}</td>
                    <td className="py-2 pr-3">{String(v.accuracy)}</td>
                    <td className="py-2">{String(v.selective_macro_f1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <section aria-label="PostgreSQL Model Registry" className="glass-panel rounded-2xl p-5 space-y-3">
          <h2 className="text-sm font-semibold">PostgreSQL Model Registry ({models.length})</h2>
          <div className="space-y-2 text-xs">
            {models.map((m) => (
              <div key={String(m.model_id)} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-hairline p-3">
                <div>
                  <div className="font-mono font-semibold">{String(m.model_id)}</div>
                  <div className="text-muted-foreground">
                    {String(m.model_type)} · {String(m.lifecycle_status)} · SHA {String(m.artifact_sha256 || "").slice(0, 12)}
                  </div>
                </div>
                {userRole === "owner" || userRole === "admin" ? (
                  <button
                    type="button"
                    onClick={async () => {
                      setErr(null);
                      try {
                        await api.promoteModel(token, String(m.model_id));
                        setMsg(`Promoted model '${String(m.model_id)}'.`);
                        await onRefreshAll();
                      } catch (e) {
                        setErr((e as Error).message);
                      }
                    }}
                    className="min-h-[34px] rounded-lg border border-hairline px-2.5 py-1 hover:border-glow/40"
                  >
                    Promote
                  </button>
                ) : null}
              </div>
            ))}
          </div>
        </section>

        <section aria-label="Dataset Catalog and Background Jobs" className="glass-panel rounded-2xl p-5 space-y-3">
          <h2 className="text-sm font-semibold">Dataset Catalog &amp; Background Jobs</h2>
          <div className="space-y-1.5 text-xs">
            {datasets.map((d) => (
              <div key={String(d.dataset_id)} className="rounded-xl border border-hairline p-2.5">
                <strong>{String(d.dataset_name)}</strong> · {String(d.license)} · {String(d.sampling_frequency)}
              </div>
            ))}
          </div>
          {jobs.length > 0 && (
            <div className="border-t border-hairline pt-3 space-y-1.5 text-xs">
              <div className="font-semibold">Recent Background Jobs</div>
              {jobs.slice(0, 5).map((j) => (
                <div key={String(j.job_id)} className="rounded-xl border border-hairline p-2 font-mono text-[11px]">
                  {String(j.job_id)} · {String(j.target_id)} · {String(j.status)}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
