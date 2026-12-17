import { useState } from "react";
import { api } from "../lib/api";
import ConsumptionPage, { type ConsumptionProps } from "./ConsumptionPage";

export default function ReportsPage({ token, buildingId }: ConsumptionProps) {
  const [reportType, setReportType] = useState<"comprehensive" | "forecast" | "anomaly" | "nilm">("comprehensive");
  const [mode, setMode] = useState<"live" | "historical" | "replay">("live");
  const [reportData, setReportData] = useState<Record<string, unknown> | null>(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);

  return (
    <div className="space-y-6">
      <ConsumptionPage token={token} buildingId={buildingId} report />

      {buildingId && (
        <section className="glass-panel rounded-3xl p-5 space-y-4 print:hidden">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-base font-semibold">Operational Report Pack (Forecast, Anomalies, Recommendations &amp; NILM)</h3>
              <p className="text-xs text-muted-foreground">
                Reconciles directly against PostgreSQL rows without synthetic padding. Download structured CSV or print-ready HTML/PDF view.
              </p>
            </div>
            <div className="flex flex-wrap gap-2 text-xs">
              <select
                aria-label="Report type"
                value={reportType}
                onChange={(e) => setReportType(e.target.value as "comprehensive" | "forecast" | "anomaly" | "nilm")}
                className="rounded-xl border border-hairline bg-background px-3 py-2"
              >
                <option value="comprehensive">Comprehensive Pack</option>
                <option value="forecast">Forecast Accuracy &amp; Schedule</option>
                <option value="anomaly">Anomaly Audit Log</option>
                <option value="nilm">Residential Circuit NILM</option>
              </select>
              <select
                aria-label="Report mode"
                value={mode}
                onChange={(e) => setMode(e.target.value as "live" | "historical" | "replay")}
                className="rounded-xl border border-hairline bg-background px-3 py-2"
              >
                <option value="live">Operational / Live</option>
                <option value="historical">Historical</option>
                <option value="replay">Replay</option>
              </select>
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
                className="rounded-xl bg-glow px-3.5 py-2 font-semibold text-black disabled:opacity-40"
              >
                {loading ? "Assembling…" : "Assemble Report"}
              </button>
              <button
                type="button"
                onClick={() => api.downloadReportExport(token, buildingId, { format: "html", report_type: reportType, mode }).catch((e) => setErr((e as Error).message))}
                className="rounded-xl border border-hairline px-3 py-2 hover:border-glow/40"
              >
                Export Printable HTML/PDF
              </button>
              <button
                type="button"
                onClick={() => api.downloadReportExport(token, buildingId, { format: "csv", report_type: reportType, mode }).catch((e) => setErr((e as Error).message))}
                className="rounded-xl border border-hairline px-3 py-2 hover:border-glow/40"
              >
                Export Full CSV
              </button>
            </div>
          </div>

          {err && <p role="alert" className="text-xs text-destructive">{err}</p>}
          {reportData && (
            <pre className="max-h-72 overflow-auto rounded-2xl border border-hairline bg-background p-3 font-mono text-[11px] text-muted-foreground">
              {JSON.stringify(reportData, null, 2)}
            </pre>
          )}
        </section>
      )}
    </div>
  );
}
