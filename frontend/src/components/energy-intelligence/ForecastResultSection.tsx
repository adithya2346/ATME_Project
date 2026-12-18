import React, { useMemo, useState } from "react";
import { BarChart3, Download, Table as TableIcon, TrendingUp } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { formatCurrency } from "../../lib/format";
import { RechartsEnergyChart } from "../RechartsEnergyChart";
import type { EnergyForecastResult } from "../../types/energyAnalysis";

const DARK_TOOLTIP_STYLE: React.CSSProperties = {
  backgroundColor: "var(--popover)",
  borderColor: "var(--hairline)",
  borderRadius: "0.75rem",
  color: "var(--foreground)",
  fontSize: "12px",
};

function downloadRowsCsv(filename: string, header: string, lines: string[]) {
  const blob = new Blob([[header, ...lines].join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function ForecastResultSection({ fc }: { fc: EnergyForecastResult }) {
  const [showHourlyTable, setShowHourlyTable] = useState(false);
  const [showDailyTable, setShowDailyTable] = useState(false);
  const chartData = useMemo(
    () =>
      fc.historical_vs_forecast.map((pt) => ({
        t: pt.timestamp_utc,
        actual: pt.actual_kwh,
        forecast: pt.predicted_kwh,
      })),
    [fc.historical_vs_forecast],
  );

  return (
    <section aria-label="Forecasting Results" className="glass-panel rounded-2xl p-6 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
          <TrendingUp className="size-4 text-glow" aria-hidden="true" />
          <h2>Section 2: XGBoost Energy Consumption Forecast</h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {fc.confidence_level && fc.confidence_level !== "normal" && (
            <span className="rounded-full border border-signal/50 bg-signal/15 px-3 py-0.5 font-mono text-[10px] uppercase text-signal">
              {fc.confidence_level === "low" ? "Low confidence (<24h)" : "Degraded (24–191h)"}
            </span>
          )}
          <span className="rounded-full border border-glow/40 bg-glow/10 px-3 py-0.5 font-mono text-[10px] uppercase text-glow">
            Model: {fc.model_used}
            {fc.method_used ? ` · ${fc.method_used}` : ""} ({fc.history_hours_used}h input)
          </span>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
        <div className="rounded-xl border border-hairline bg-surface/50 p-4">
          <div className="text-muted-foreground">Next 24h Forecast</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-foreground">
            {fc.next_24h_total_kwh.toFixed(2)} kWh
          </div>
          <div className="mt-1 text-muted-foreground">Est. 24h bill: {formatCurrency(fc.expected_24h_bill_inr, "INR", 2)}</div>
        </div>
        <div className="rounded-xl border border-hairline bg-surface/50 p-4">
          <div className="text-muted-foreground">Next 7-Day Forecast</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-foreground">
            {fc.next_7d_total_kwh !== null ? `${fc.next_7d_total_kwh.toFixed(1)} kWh` : "Requires 168h"}
          </div>
          <div className="mt-1 text-muted-foreground">{fc.seven_day_note}</div>
        </div>
        <div className="rounded-xl border border-hairline bg-surface/50 p-4">
          <div className="text-muted-foreground">Expected Monthly Bill</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-foreground">
            {formatCurrency(fc.expected_monthly_bill_inr, "INR", 0)}
          </div>
          <div className="mt-1 text-muted-foreground">
            ~{fc.expected_monthly_kwh.toFixed(0)} kWh · Trend: {fc.trend} ({fc.trend_delta_pct >= 0 ? "+" : ""}
            {fc.trend_delta_pct.toFixed(1)}%)
          </div>
        </div>
        <div className="rounded-xl border border-hairline bg-surface/50 p-4">
          <div className="text-muted-foreground">Peak Consumption Period (UTC)</div>
          <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-signal">
            {fc.peak_period.predicted_kwh.toFixed(2)} kWh
          </div>
          <div className="mt-1 font-mono text-[11px] text-muted-foreground">{fc.peak_period.timestamp_utc}</div>
        </div>
      </div>

      <div className="space-y-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
          Historical vs Predicted Consumption (kWh, UTC)
        </h3>
        <RechartsEnergyChart
          data={chartData}
          height={280}
          title="Historical vs Predicted Consumption"
          downloadFilename="ai-energy-historical-vs-forecast.csv"
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-hairline bg-surface/40 p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
              <BarChart3 className="size-3.5 text-glow" aria-hidden="true" /> Next 24-Hour Hourly Forecast (kWh, UTC)
            </h3>
            <div className="flex gap-1.5">
              <button
                type="button"
                aria-expanded={showHourlyTable}
                onClick={() => setShowHourlyTable((v) => !v)}
                className="min-h-[30px] inline-flex items-center gap-1 rounded-lg border border-hairline bg-background px-2 py-1 text-[11px]"
              >
                <TableIcon className="size-3" aria-hidden="true" />
                {showHourlyTable ? "Hide" : "Table"}
              </button>
              <button
                type="button"
                onClick={() =>
                  downloadRowsCsv(
                    "next-24h-hourly.csv",
                    "timestamp_utc,predicted_kwh,method",
                    fc.hourly_forecast.map((p) => `${p.timestamp_utc},${p.predicted_kwh},${p.method}`)
                  )
                }
                className="min-h-[30px] inline-flex items-center gap-1 rounded-lg border border-hairline bg-background px-2 py-1 text-[11px]"
              >
                <Download className="size-3" aria-hidden="true" /> CSV
              </button>
            </div>
          </div>
          <div role="img" aria-label="Next 24-hour predicted energy consumption bar chart (kWh, UTC)" style={{ width: "100%", height: 220 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={fc.hourly_forecast.map((p) => ({ hour: p.timestamp_utc.slice(11, 16), kwh: p.predicted_kwh }))}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                <XAxis dataKey="hour" tick={{ fill: "var(--muted-foreground)", fontSize: 10 }} />
                <YAxis tick={{ fill: "var(--muted-foreground)", fontSize: 10 }} unit=" kWh" width={60} />
                <Tooltip contentStyle={DARK_TOOLTIP_STYLE} formatter={(v) => [`${Number(v).toFixed(2)} kWh`, "Predicted"]} />
                <Bar dataKey="kwh" name="Predicted kWh" fill="var(--chart-actual)" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          {showHourlyTable && (
            <div className="max-h-44 overflow-auto rounded-lg border border-hairline bg-background p-2">
              <table className="w-full text-left font-mono text-[11px]">
                <thead>
                  <tr className="border-b border-hairline text-muted-foreground">
                    <th scope="col" className="py-1 pr-3">Timestamp (UTC)</th>
                    <th scope="col" className="py-1">Predicted (kWh)</th>
                  </tr>
                </thead>
                <tbody>
                  {fc.hourly_forecast.map((p) => (
                    <tr key={p.timestamp_utc} className="border-b border-hairline/40">
                      <td className="py-1 pr-3">{p.timestamp_utc}</td>
                      <td className="py-1 tabular-nums">{p.predicted_kwh.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="rounded-xl border border-hairline bg-surface/40 p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
              <BarChart3 className="size-3.5 text-forecast" aria-hidden="true" /> Daily Consumption Projection (kWh, UTC)
            </h3>
            <div className="flex gap-1.5">
              <button
                type="button"
                aria-expanded={showDailyTable}
                onClick={() => setShowDailyTable((v) => !v)}
                className="min-h-[30px] inline-flex items-center gap-1 rounded-lg border border-hairline bg-background px-2 py-1 text-[11px]"
              >
                <TableIcon className="size-3" aria-hidden="true" />
                {showDailyTable ? "Hide" : "Table"}
              </button>
              <button
                type="button"
                onClick={() =>
                  downloadRowsCsv(
                    "daily-forecast.csv",
                    "date_utc,predicted_kwh,estimated_bill_inr",
                    fc.daily_forecast.map((d) => `${d.date},${d.predicted_kwh},${d.estimated_bill_inr}`)
                  )
                }
                className="min-h-[30px] inline-flex items-center gap-1 rounded-lg border border-hairline bg-background px-2 py-1 text-[11px]"
              >
                <Download className="size-3" aria-hidden="true" /> CSV
              </button>
            </div>
          </div>
          <div role="img" aria-label="Daily consumption projection bar chart (kWh, UTC)" style={{ width: "100%", height: 220 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={fc.daily_forecast}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                <XAxis dataKey="date" tick={{ fill: "var(--muted-foreground)", fontSize: 10 }} />
                <YAxis tick={{ fill: "var(--muted-foreground)", fontSize: 10 }} unit=" kWh" width={64} />
                <Tooltip contentStyle={DARK_TOOLTIP_STYLE} formatter={(v) => [`${Number(v).toFixed(2)} kWh`, "Daily Projected"]} />
                <Bar dataKey="predicted_kwh" name="Daily kWh" fill="var(--chart-forecast)" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          {showDailyTable && (
            <div className="max-h-44 overflow-auto rounded-lg border border-hairline bg-background p-2">
              <table className="w-full text-left font-mono text-[11px]">
                <thead>
                  <tr className="border-b border-hairline text-muted-foreground">
                    <th scope="col" className="py-1 pr-3">Date (UTC)</th>
                    <th scope="col" className="py-1 pr-3">Predicted (kWh)</th>
                    <th scope="col" className="py-1">Est. Bill (INR)</th>
                  </tr>
                </thead>
                <tbody>
                  {fc.daily_forecast.map((d) => (
                    <tr key={d.date} className="border-b border-hairline/40">
                      <td className="py-1 pr-3">{d.date}</td>
                      <td className="py-1 pr-3 tabular-nums">{d.predicted_kwh.toFixed(2)}</td>
                      <td className="py-1 tabular-nums">{formatCurrency(d.estimated_bill_inr, "INR", 2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
