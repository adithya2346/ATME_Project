import React from "react";
import { BarChart3, TrendingUp } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { RechartsEnergyChart } from "../RechartsEnergyChart";
import type { EnergyForecastResult } from "../../types/energyAnalysis";

const DARK_TOOLTIP_STYLE: React.CSSProperties = {
  backgroundColor: "var(--popover)",
  borderColor: "var(--hairline)",
  borderRadius: "0.75rem",
  color: "var(--foreground)",
  fontSize: "12px",
};

export function ForecastResultSection({ fc }: { fc: EnergyForecastResult }) {
  return (
    <section aria-label="Forecasting Results" className="glass-panel rounded-3xl p-6 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
          <TrendingUp className="size-4 text-glow" aria-hidden="true" />
          <h2>Section 2: XGBoost Energy Consumption Forecast</h2>
        </div>
        <span className="rounded-full border border-glow/40 bg-glow/10 px-3 py-0.5 font-mono text-[10px] uppercase text-glow">
          Model: {fc.model_used} ({fc.history_hours_used}h input)
        </span>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
        <div className="rounded-2xl border border-hairline bg-card/50 p-4">
          <div className="text-muted-foreground">Next 24h Forecast</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-foreground">
            {fc.next_24h_total_kwh.toFixed(2)} kWh
          </div>
          <div className="mt-1 text-muted-foreground">Est. 24h bill: ₹{fc.expected_24h_bill_inr.toFixed(2)}</div>
        </div>
        <div className="rounded-2xl border border-hairline bg-card/50 p-4">
          <div className="text-muted-foreground">Next 7-Day Forecast</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-foreground">
            {fc.next_7d_total_kwh !== null ? `${fc.next_7d_total_kwh.toFixed(1)} kWh` : "Requires 168h"}
          </div>
          <div className="mt-1 text-muted-foreground">{fc.seven_day_note}</div>
        </div>
        <div className="rounded-2xl border border-hairline bg-card/50 p-4">
          <div className="text-muted-foreground">Expected Monthly Bill</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-foreground">
            ₹{fc.expected_monthly_bill_inr.toLocaleString("en-IN", { maximumFractionDigits: 0 })}
          </div>
          <div className="mt-1 text-muted-foreground">
            ~{fc.expected_monthly_kwh.toFixed(0)} kWh · Trend: {fc.trend} ({fc.trend_delta_pct >= 0 ? "+" : ""}
            {fc.trend_delta_pct.toFixed(1)}%)
          </div>
        </div>
        <div className="rounded-2xl border border-hairline bg-card/50 p-4">
          <div className="text-muted-foreground">Peak Consumption Period (UTC)</div>
          <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-amber">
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
          data={fc.historical_vs_forecast.map((pt) => ({
            t: pt.timestamp_utc,
            actual: pt.actual_kwh,
            forecast: pt.predicted_kwh,
          }))}
          height={280}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-2xl border border-hairline bg-card/40 p-4">
          <h3 className="mb-3 flex items-center gap-1.5 text-xs font-semibold text-foreground">
            <BarChart3 className="size-3.5 text-glow" aria-hidden="true" /> Next 24-Hour Hourly Forecast (kWh, UTC)
          </h3>
          <div style={{ width: "100%", height: 220 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={fc.hourly_forecast.map((p) => ({ hour: p.timestamp_utc.slice(11, 16), kwh: p.predicted_kwh }))}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--hairline)" />
                <XAxis dataKey="hour" tick={{ fill: "var(--muted-foreground)", fontSize: 10 }} />
                <YAxis tick={{ fill: "var(--muted-foreground)", fontSize: 10 }} unit=" kWh" width={58} />
                <Tooltip contentStyle={DARK_TOOLTIP_STYLE} formatter={(v) => [`${Number(v).toFixed(2)} kWh`, "Predicted"]} />
                <Bar dataKey="kwh" name="Predicted kWh" fill="var(--glow)" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-2xl border border-hairline bg-card/40 p-4">
          <h3 className="mb-3 flex items-center gap-1.5 text-xs font-semibold text-foreground">
            <BarChart3 className="size-3.5 text-glow" aria-hidden="true" /> Daily Consumption Projection (kWh, UTC)
          </h3>
          <div style={{ width: "100%", height: 220 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={fc.daily_forecast}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--hairline)" />
                <XAxis dataKey="date" tick={{ fill: "var(--muted-foreground)", fontSize: 10 }} />
                <YAxis tick={{ fill: "var(--muted-foreground)", fontSize: 10 }} unit=" kWh" width={64} />
                <Tooltip contentStyle={DARK_TOOLTIP_STYLE} formatter={(v) => [`${Number(v).toFixed(2)} kWh`, "Daily Projected"]} />
                <Bar dataKey="predicted_kwh" name="Daily kWh" fill="var(--chart-forecast, #60a5fa)" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </section>
  );
}
