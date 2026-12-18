import { memo, useEffect, useMemo, useRef, useState } from "react";
import { Download, Printer } from "lucide-react";
import { api } from "../lib/api";
import { isAbortError } from "../lib/apiCore";
import { EmptyState, KpiCard, PageHeader } from "../components/ui/Primitives";
import { StatusBadge } from "../components/EnergixBrand";
import { useOptionalVirtualMeter } from "../context/VirtualMeterContext";
import { ROOM_LABEL_BY_ID } from "../features/myAppliances/catalogue";
import { formatCurrencyValue } from "../lib/preferences";
import ConsumptionPage, { type ConsumptionProps } from "./ConsumptionPage";

type AppliancePeriod = "1d" | "7d" | "30d" | "session";

const PERIOD_DAYS: Record<Exclude<AppliancePeriod, "session">, number> = {
  "1d": 1,
  "7d": 7,
  "30d": 30,
};

function escapeCsvCell(value: string | number | null | undefined): string {
  const raw = value === null || value === undefined ? "" : String(value);
  const safe = /^[=+\-@\t\r]/.test(raw) ? `'${raw}` : raw;
  return `"${safe.replace(/"/g, '""')}"`;
}

const ApplianceBreakdownSection = memo(function ApplianceBreakdownSection({
  defaultCurrency,
  defaultRatePerKwh,
}: {
  defaultCurrency: string;
  defaultRatePerKwh: number;
}) {
  // Subscribe inside this section only so 1-Hz live meter ticks never re-render the rest of ReportsPage
  const meter = useOptionalVirtualMeter();
  const [appPeriod, setAppPeriod] = useState<AppliancePeriod>("30d");
  const [currency, setCurrency] = useState(defaultCurrency);
  const [ratePerKwh, setRatePerKwh] = useState(defaultRatePerKwh);
  const [rangeStart, setRangeStart] = useState("");
  const [rangeEnd, setRangeEnd] = useState("");

  const dateRangeInvalid = Boolean(rangeStart && rangeEnd && rangeStart > rangeEnd);

  const breakdown = useMemo(() => {
    const list = meter?.appliances ?? [];
    let totalEstimatedKwh = 0;
    let totalSessionKwh = 0;
    let completeCount = 0;
    let excludedCount = 0;

    const rows = list.map((app) => {
      const inv = app.inventory;
      const roomLabel = ROOM_LABEL_BY_ID[inv.roomId] ?? inv.roomId;
      const qty = inv.quantity;
      const ratedW = inv.ratedPowerW;
      const dailyHours = inv.dailyUsageHours;
      const hasInputs = typeof ratedW === "number" && ratedW >= 0 && typeof dailyHours === "number" && dailyHours >= 0;

      const dailyKwh = hasInputs ? (ratedW * qty * dailyHours) / 1000 : null;
      const periodKwh =
        appPeriod === "session"
          ? app.energyKwh
          : dailyKwh !== null
            ? dailyKwh * PERIOD_DAYS[appPeriod]
            : null;

      totalSessionKwh += app.energyKwh;
      if (periodKwh !== null) {
        totalEstimatedKwh += periodKwh;
        completeCount += 1;
      } else if (appPeriod !== "session") {
        excludedCount += 1;
      }

      const estimatedCost = periodKwh !== null && ratePerKwh >= 0 ? periodKwh * ratePerKwh : null;

      return {
        id: app.appliance_id,
        name: app.name,
        roomLabel,
        qty,
        ratedW: ratedW ?? null,
        dailyHours: dailyHours ?? null,
        sessionKwh: app.energyKwh,
        periodKwh,
        estimatedCost,
        status: app.status,
        hasInputs,
      };
    });

    const totalCost = ratePerKwh >= 0 ? totalEstimatedKwh * ratePerKwh : 0;
    return {
      rows,
      totalEstimatedKwh,
      totalSessionKwh,
      totalCost,
      completeCount,
      excludedCount,
    };
  }, [meter?.appliances, appPeriod, ratePerKwh]);

  const handleExportApplianceCsv = () => {
    const header = [
      "Appliance",
      "Room",
      "Quantity",
      "Rated Power (W)",
      "Daily Usage (h)",
      "Live Session (kWh)",
      `Period Energy (${appPeriod === "session" ? "Session" : appPeriod}) (kWh)`,
      `Estimated Cost (${currency})`,
      "Tariff Rate (/kWh)",
      "Date Range Start",
      "Date Range End",
      "Provenance",
    ];
    const lines = [
      header.map(escapeCsvCell).join(","),
      ...breakdown.rows.map((r) =>
        [
          r.name,
          r.roomLabel,
          r.qty,
          r.ratedW ?? "",
          r.dailyHours ?? "",
          r.sessionKwh.toFixed(4),
          r.periodKwh !== null ? r.periodKwh.toFixed(3) : "",
          r.estimatedCost !== null ? r.estimatedCost.toFixed(2) : "",
          ratePerKwh,
          rangeStart || "",
          rangeEnd || "",
          appPeriod === "session" ? "Simulated session integration" : r.hasInputs ? "Estimated from user inputs" : "Missing power/hours",
        ]
          .map(escapeCsvCell)
          .join(","),
      ),
    ];
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `energix-appliance-report-${appPeriod}.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  return (
    <section className="glass-panel rounded-2xl p-5 space-y-5" aria-label="Household Appliance Breakdown and Cost Report">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-base font-semibold">Appliance Usage &amp; Cost Estimate Breakdown</h2>
            <StatusBadge
              tone={appPeriod === "session" ? "forecast" : "signal"}
              label={appPeriod === "session" ? "Session Telemetry" : "Estimated (User Inputs)"}
            />
          </div>
          <p className="text-xs text-muted-foreground max-w-2xl">
            {appPeriod === "session"
              ? "Integrates live Virtual Smart Meter watts over time. Currency assumptions remain explicit."
              : "Calculated from your configured wattage × quantity × daily hours. Missing values are excluded rather than zeroed."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 print:hidden">
          <button
            type="button"
            onClick={handleExportApplianceCsv}
            disabled={!breakdown.rows.length || dateRangeInvalid}
            className="min-h-[38px] inline-flex items-center gap-1.5 rounded-xl border border-hairline bg-background px-3 py-2 text-xs text-foreground hover:border-glow/40 disabled:opacity-40"
          >
            <Download className="size-3.5" aria-hidden="true" /> Export Breakdown CSV
          </button>
          <button
            type="button"
            onClick={() => window.print()}
            className="min-h-[38px] inline-flex items-center gap-1.5 rounded-xl bg-glow px-3.5 py-2 text-xs font-semibold text-black hover:opacity-95"
          >
            <Printer className="size-3.5" aria-hidden="true" /> Print / Save PDF
          </button>
        </div>
      </div>

      {/* Configurable Period, Currency, Tariff & Custom Date Range */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5 text-xs print:hidden">
        <label className="space-y-1">
          <span className="text-muted-foreground">Reporting Window</span>
          <select
            value={appPeriod}
            onChange={(e) => setAppPeriod(e.target.value as AppliancePeriod)}
            className="min-h-[38px] block w-full rounded-xl border border-hairline bg-background px-3 py-2"
          >
            <option value="1d">Daily Estimate (1 day)</option>
            <option value="7d">Weekly Estimate (7 days)</option>
            <option value="30d">Monthly Estimate (30 days)</option>
            <option value="session">Live Virtual Meter Session</option>
          </select>
        </label>
        <label className="space-y-1">
          <span className="text-muted-foreground">Currency (ISO)</span>
          <select
            value={currency}
            onChange={(e) => setCurrency(e.target.value)}
            className="min-h-[38px] block w-full rounded-xl border border-hairline bg-background px-3 py-2"
          >
            <option value="INR">INR (₹)</option>
            <option value="USD">USD ($)</option>
            <option value="EUR">EUR (€)</option>
            <option value="GBP">GBP (£)</option>
          </select>
        </label>
        <label className="space-y-1">
          <span className="text-muted-foreground">Tariff Rate (/kWh)</span>
          <input
            type="number"
            min={0}
            step="0.1"
            value={ratePerKwh}
            onChange={(e) => {
              const v = Number(e.target.value);
              setRatePerKwh(Number.isFinite(v) && v >= 0 ? v : 0);
            }}
            className="min-h-[38px] block w-full rounded-xl border border-hairline bg-background px-3 py-2 font-mono tabular-nums"
          />
        </label>
        <label className="space-y-1">
          <span className="text-muted-foreground">Label From (UTC)</span>
          <input
            type="date"
            value={rangeStart}
            onChange={(e) => setRangeStart(e.target.value)}
            className="min-h-[38px] block w-full rounded-xl border border-hairline bg-background px-3 py-2"
          />
        </label>
        <label className="space-y-1">
          <span className="text-muted-foreground">Label To (UTC)</span>
          <input
            type="date"
            value={rangeEnd}
            onChange={(e) => setRangeEnd(e.target.value)}
            className="min-h-[38px] block w-full rounded-xl border border-hairline bg-background px-3 py-2"
          />
        </label>
      </div>

      {dateRangeInvalid && (
        <p role="alert" className="text-xs text-signal">
          End date must be on or after start date.
        </p>
      )}

      {!breakdown.rows.length ? (
        <EmptyState
          title="No appliances in inventory"
          description="Configure household appliances in My Appliances to generate a per-appliance energy and cost report."
        />
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label={appPeriod === "session" ? "Session Energy" : `Est. ${appPeriod} Consumption`}
              value={breakdown.totalEstimatedKwh.toFixed(2)}
              unit="kWh"
              tone="glow"
            />
            <KpiCard
              label={`Est. Cost (${currency})`}
              value={formatCurrencyValue(breakdown.totalCost, currency)}
              subtext={`At ${ratePerKwh.toFixed(2)} ${currency}/kWh assumption`}
              tone="forecast"
            />
            <KpiCard
              label="Live Meter Session"
              value={breakdown.totalSessionKwh.toFixed(4)}
              unit="kWh"
              subtext={`Current draw: ${meter?.totalPowerW ?? 0} W`}
            />
            <KpiCard
              label="Measured / Configured Items"
              value={`${breakdown.completeCount} / ${breakdown.rows.length}`}
              subtext={
                breakdown.excludedCount > 0
                  ? `${breakdown.excludedCount} excluded (missing power or hours)`
                  : "All items included"
              }
              tone={breakdown.excludedCount > 0 ? "signal" : "neutral"}
            />
          </div>

          <div className="overflow-x-auto rounded-xl border border-hairline bg-background p-2">
            <table className="w-full text-left text-xs">
              <caption className="sr-only">Per-appliance consumption and estimated cost breakdown</caption>
              <thead>
                <tr className="border-b border-hairline font-mono text-[10px] uppercase tracking-wider text-muted-foreground">
                  <th scope="col" className="py-2 pr-3">Appliance</th>
                  <th scope="col" className="py-2 pr-3">Room</th>
                  <th scope="col" className="py-2 pr-3 text-right">Qty</th>
                  <th scope="col" className="py-2 pr-3 text-right">Rated (W)</th>
                  <th scope="col" className="py-2 pr-3 text-right">Hours/d</th>
                  <th scope="col" className="py-2 pr-3 text-right">Period (kWh)</th>
                  <th scope="col" className="py-2 pr-3 text-right">Est. Cost ({currency})</th>
                  <th scope="col" className="py-2 text-right">Live State</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline/40">
                {breakdown.rows.map((r) => (
                  <tr key={r.id} className="hover:bg-surface/30">
                    <td className="py-2 pr-3 font-medium text-foreground">{r.name}</td>
                    <td className="py-2 pr-3 text-muted-foreground">{r.roomLabel}</td>
                    <td className="py-2 pr-3 text-right font-mono tabular-nums">{r.qty}</td>
                    <td className="py-2 pr-3 text-right font-mono tabular-nums">{r.ratedW !== null ? r.ratedW : "—"}</td>
                    <td className="py-2 pr-3 text-right font-mono tabular-nums">{r.dailyHours !== null ? r.dailyHours : "—"}</td>
                    <td className="py-2 pr-3 text-right font-mono tabular-nums">
                      {r.periodKwh !== null ? r.periodKwh.toFixed(3) : "Needs power & hours"}
                    </td>
                    <td className="py-2 pr-3 text-right font-mono tabular-nums">
                      {r.estimatedCost !== null ? formatCurrencyValue(r.estimatedCost, currency) : "—"}
                    </td>
                    <td className="py-2 text-right font-mono text-[11px]">{r.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
});

export interface ReportsPageProps extends ConsumptionProps {
  defaultCurrency?: string;
  defaultRatePerKwh?: number;
}

export default function ReportsPage({
  token,
  buildingId,
  defaultCurrency = "INR",
  defaultRatePerKwh = 8.0,
}: ReportsPageProps) {
  const [reportType, setReportType] = useState<"comprehensive" | "forecast" | "anomaly" | "nilm">("comprehensive");
  const [mode, setMode] = useState<"live" | "historical" | "replay">("live");
  const [reportData, setReportData] = useState<Record<string, unknown> | null>(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);

  const reportAbortRef = useRef<AbortController | null>(null);
  const reqSeqRef = useRef(0);

  useEffect(() => {
    reportAbortRef.current?.abort();
    reqSeqRef.current += 1;
    setReportData(null);
    setErr("");
    setLoading(false);
    return () => {
      reportAbortRef.current?.abort();
    };
  }, [buildingId]);

  const summaryBlock = (reportData?.summary as Record<string, unknown> | undefined) ?? null;
  const serializedReport = useMemo(() => (reportData ? JSON.stringify(reportData, null, 2) : ""), [reportData]);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="AUDIT & EXPORT"
        title="Reports & Operational Export Pack"
        subtitle="Inspect per-appliance household cost estimates alongside PostgreSQL consumption, forecasts, anomalies, and NILM exports."
      />

      <ApplianceBreakdownSection defaultCurrency={defaultCurrency} defaultRatePerKwh={defaultRatePerKwh} />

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
                aria-busy={loading}
                onClick={async () => {
                  reportAbortRef.current?.abort();
                  const ac = new AbortController();
                  reportAbortRef.current = ac;
                  const seq = ++reqSeqRef.current;
                  setLoading(true);
                  setErr("");
                  try {
                    const data = await api.getReport(token, buildingId, { report_type: reportType, mode }, ac.signal);
                    if (ac.signal.aborted || reqSeqRef.current !== seq) return;
                    setReportData(data);
                  } catch (e) {
                    if (ac.signal.aborted || isAbortError(e) || reqSeqRef.current !== seq) return;
                    setErr((e as Error).message);
                  } finally {
                    if (reqSeqRef.current === seq) setLoading(false);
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
                  <caption className="sr-only">Operational report sections and record counts</caption>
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
                  {serializedReport}
                </pre>
              </details>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
