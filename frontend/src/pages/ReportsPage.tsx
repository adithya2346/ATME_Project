import { useState } from "react";
import { api } from "../lib/api";
import { KpiCard, PageHeader } from "../components/ui/Primitives";
import ConsumptionPage, { type ConsumptionProps } from "./ConsumptionPage";

export default function ReportsPage({ token, buildingId }: ConsumptionProps) {
  const [reportType, setReportType] = useState<"comprehensive" | "forecast" | "anomaly" | "nilm">("comprehensive");
  const [mode, setMode] = useState<"live" | "historical" | "replay">("live");
  const [reportData, setReportData] = useState<Record<string, unknown> | null>(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);

  const summaryBlock = (reportData?.summary as Record<string, unknown> | undefined) ?? null;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="AUDIT & EXPORT"
        title="Reports & Operational Export Pack"
        subtitle="Reconciles PostgreSQL consumption, forecasts, anomalies, recommendations, and NILM summaries with CSV and HTML/PDF exports."
      />

      <ConsumptionPage token={token} buildingId={buildingId} report />

      {buildingId && (
        <section className="glass-panel rounded-2xl p-5 space-y-4 print:hidden">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold">Operational Report Pack (Forecast, Anomalies, Recommendations &amp; NILM)</h2>
              <p className="text-xs text-muted-foreground">
                Reconciles directly against PostgreSQL rows without synthetic padding. Download structured CSV or print-ready HTML/PDF view.
              </p>
            </div>
            <div className="flex flex-wrap items-end gap-2 text-xs">
              <label className="space-y-1">
                <span className="text-muted-foreground">Report type</span>
                <select
                  aria-label="Report type"
                  value={reportType}
                  onChange={(e) => setReportType(e.target.value as "comprehensive" | "forecast" | "anomaly" | "nilm")}
                  className="min-h-[38px] block rounded-xl border border-hairline bg-background px-3 py-2"
                >
                  <option value="comprehensive">Comprehensive Pack</option>
                  <option value="forecast">Forecast Accuracy &amp; Schedule</option>
                  <option value="anomaly">Anomaly Audit Log</option>
                  <option value="nilm">Residential Circuit NILM</option>
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-muted-foreground">Report mode</span>
                <select
                  aria-label="Report mode"
                  value={mode}
                  onChange={(e) => setMode(e.target.value as "live" | "historical" | "replay")}
                  className="min-h-[38px] block rounded-xl border border-hairline bg-background px-3 py-2"
                >
                  <option value="live">Operational / Live</option>
                  <option value="historical">Historical</option>
                  <option value="replay">Replay</option>
                </select>
              </label>
              <button
                type="button"
                disabled={loading}
                onClick={async () => {
                  setLoading(true);
                  setErr("");
                  try {
                    setReportData(await api.getReport(token, buildingId, { report_type: reportType, mode }));
                  } catch (e) {
                    setErr((e as Error).message);
                  } finally {
                    setLoading(false);
                  }
                }}
                className="min-h-[38px] rounded-xl bg-glow px-3.5 py-2 font-semibold text-black disabled:opacity-40"
              >
                {loading ? "Assembling…" : "Assemble Report"}
              </button>
              <button
                type="button"
                onClick={() =>
                  api
                    .downloadReportExport(token, buildingId, { format: "html", report_type: reportType, mode })
                    .catch((e) => setErr((e as Error).message))
                }
                className="min-h-[38px] rounded-xl border border-hairline px-3 py-2 hover:border-glow/40"
              >
                Export Printable HTML/PDF
              </button>
              <button
                type="button"
                onClick={() =>
                  api
                    .downloadReportExport(token, buildingId, { format: "csv", report_type: reportType, mode })
                    .catch((e) => setErr((e as Error).message))
                }
                className="min-h-[38px] rounded-xl border border-hairline px-3 py-2 hover:border-glow/40"
              >
                Export Full CSV
              </button>
            </div>
          </div>

          {err && (
            <p role="alert" className="text-xs text-destructive">
              {err}
            </p>
          )}

          {reportData && (
            <div className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <KpiCard label="Report Type" value={String(reportData.report_type ?? reportType)} />
                <KpiCard label="Building ID" value={String(reportData.building_id ?? buildingId)} />
                <KpiCard
                  label="Readings Included"
                  value={String(summaryBlock?.reading_count ?? reportData.reading_count ?? "Available")}
                  tone="glow"
                />
                <KpiCard
                  label="Generated At (UTC)"
                  value={String(reportData.generated_at_utc ?? "Now")}
                  subtext={`Mode: ${String(reportData.mode ?? mode)}`}
                />
              </div>

              <div className="overflow-x-auto rounded-xl border border-hairline bg-background p-3">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-hairline text-muted-foreground">
                      <th scope="col" className="py-1.5 pr-3">Section</th>
                      <th scope="col" className="py-1.5">Records / Summary</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(reportData).map(([k, v]) => (
                      <tr key={k} className="border-b border-hairline/40 font-mono text-[11px]">
                        <td className="py-1.5 pr-3 text-muted-foreground">{k}</td>
                        <td className="py-1.5 text-foreground">
                          {Array.isArray(v)
                            ? `${v.length} items`
                            : typeof v === "object" && v !== null
                            ? `${Object.keys(v).length} fields`
                            : String(v)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <details className="rounded-xl border border-hairline bg-background/60 p-3 text-xs">
                <summary className="cursor-pointer font-mono text-[11px] text-muted-foreground hover:text-foreground">
                  Developer View — Full Operational Report JSON
                </summary>
                <pre className="mt-2 max-h-72 overflow-auto font-mono text-[11px] text-muted-foreground">
                  {JSON.stringify(reportData, null, 2)}
                </pre>
              </details>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
