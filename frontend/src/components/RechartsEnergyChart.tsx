import React, { useMemo, useState } from "react";
import { Download, Table as TableIcon } from "lucide-react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceArea,
  ReferenceDot,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

export interface ChartPoint {
  t: string;
  actual?: number | null;
  forecast?: number | null;
}

function formatShortTime(raw: string): string {
  if (!raw) return "";
  if (raw.length >= 16) {
    return `${raw.slice(5, 10)} ${raw.slice(11, 16)}`;
  }
  return raw;
}

function CustomTooltip({
  active,
  payload,
  unit,
}: {
  active?: boolean;
  payload?: ReadonlyArray<{ payload?: ChartPoint }>;
  unit: string;
}) {
  const pt = payload?.[0]?.payload;
  if (!active || !pt) return null;
  const hasActual = pt.actual !== undefined && pt.actual !== null;
  const hasForecast = pt.forecast !== undefined && pt.forecast !== null;

  return (
    <div className="rounded-xl border border-hairline bg-popover px-3.5 py-2.5 shadow-xl">
      <p className="font-mono text-[11px] text-muted-foreground">{formatShortTime(pt.t)} UTC</p>
      {hasActual && (
        <p className="mt-1 flex items-center gap-2 text-xs font-medium tabular-nums text-foreground">
          <span className="h-0.5 w-3.5 bg-glow" aria-hidden="true" />
          Recorded: {Number(pt.actual).toFixed(2)} {unit}
        </p>
      )}
      {hasForecast && (
        <p className="mt-0.5 flex items-center gap-2 text-xs font-medium tabular-nums text-foreground">
          <span className="h-0.5 w-3.5 border-t-2 border-dashed border-forecast" aria-hidden="true" />
          Predicted: {Number(pt.forecast).toFixed(2)} {unit}
        </p>
      )}
    </div>
  );
}

function exportChartCsv(data: ChartPoint[], unit: string, filename: string) {
  const rows = [
    `timestamp_utc,recorded_${unit.toLowerCase()},predicted_${unit.toLowerCase()}`,
    ...data.map(
      (pt) =>
        `${pt.t},${pt.actual !== undefined && pt.actual !== null ? pt.actual : ""},${
          pt.forecast !== undefined && pt.forecast !== null ? pt.forecast : ""
        }`
    ),
  ];
  const blob = new Blob([rows.join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const CHART_MARGIN = { top: 18, right: 16, bottom: 8, left: 4 };
const AXIS_TICK_STYLE = { fill: "var(--muted-foreground)", fontSize: 11 };
const TOOLTIP_CURSOR_STYLE = { stroke: "var(--foreground)", strokeOpacity: 0.25 };

export const RechartsEnergyChart: React.FC<{
  data: ChartPoint[];
  unit?: string;
  height?: number;
  emptyText?: string;
  title?: string;
  downloadFilename?: string;
}> = React.memo(function RechartsEnergyChart({
  data,
  unit = "kWh",
  height = 280,
  emptyText = "No verified telemetry series ingested for this selection yet.",
  title = "Observed vs Predicted Energy Series",
  downloadFilename = "energix-series.csv",
}) {
  const [showTable, setShowTable] = useState(false);

  const summary = useMemo(() => {
    let peakActual: { t: string; val: number } | null = null;
    let peakForecast: { t: string; val: number } | null = null;
    let forecastStart: string | null = null;
    let lastActual: string | null = null;
    let maxSeriesVal = 0;
    for (const pt of data) {
      if (pt.actual !== undefined && pt.actual !== null && Number.isFinite(pt.actual)) {
        lastActual = pt.t;
        if (pt.actual > maxSeriesVal) maxSeriesVal = pt.actual;
        if (!peakActual || pt.actual > peakActual.val) peakActual = { t: pt.t, val: pt.actual };
      }
      if (pt.forecast !== undefined && pt.forecast !== null && Number.isFinite(pt.forecast)) {
        if (!forecastStart) forecastStart = pt.t;
        if (pt.forecast > maxSeriesVal) maxSeriesVal = pt.forecast;
        if (!peakForecast || pt.forecast > peakForecast.val) peakForecast = { t: pt.t, val: pt.forecast };
      }
    }
    const yTickDigits = maxSeriesVal > 0 && maxSeriesVal < 2 ? 2 : maxSeriesVal < 10 ? 1 : 0;
    const lastStamp = data[data.length - 1]?.t ?? null;
    const showForecastZone = Boolean(lastActual && forecastStart && lastStamp && forecastStart !== lastStamp);
    return { peakActual, peakForecast, forecastStart, lastStamp, yTickDigits, showForecastZone };
  }, [data]);

  if (!data.length) {
    return (
      <div
        className="flex items-center justify-center rounded-xl border border-dashed border-hairline bg-background/40 text-xs text-muted-foreground p-4 text-center"
        style={{ height }}
      >
        {emptyText}
      </div>
    );
  }

  const { peakActual, peakForecast, forecastStart, lastStamp, yTickDigits, showForecastZone } = summary;

  return (
    <figure aria-label={title} className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5 text-muted-foreground">
            <span className="h-0.5 w-4 bg-glow inline-block" aria-hidden="true" />
            Recorded ({unit})
          </span>
          <span className="inline-flex items-center gap-1.5 text-muted-foreground">
            <span className="h-0.5 w-4 border-t-2 border-dashed border-forecast inline-block" aria-hidden="true" />
            Predicted ({unit})
          </span>
          {peakForecast && (
            <span className="font-mono text-[11px] text-signal">
              Predicted peak: {peakForecast.val.toFixed(2)} {unit} ({formatShortTime(peakForecast.t)} UTC)
            </span>
          )}
          {!peakForecast && peakActual && (
            <span className="font-mono text-[11px] text-glow">
              Recorded peak: {peakActual.val.toFixed(2)} {unit} ({formatShortTime(peakActual.t)} UTC)
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            aria-expanded={showTable}
            onClick={() => setShowTable((v) => !v)}
            className="min-h-[32px] inline-flex items-center gap-1 rounded-lg border border-hairline bg-background px-2.5 py-1 text-[11px] text-foreground hover:border-glow/40"
          >
            <TableIcon className="size-3.5" aria-hidden="true" />
            {showTable ? "Hide Data Table" : "View Data Table"}
          </button>
          <button
            type="button"
            onClick={() => exportChartCsv(data, unit, downloadFilename)}
            className="min-h-[32px] inline-flex items-center gap-1 rounded-lg border border-hairline bg-background px-2.5 py-1 text-[11px] text-foreground hover:border-glow/40"
          >
            <Download className="size-3.5" aria-hidden="true" />
            CSV
          </button>
        </div>
      </div>

      <div role="img" aria-label={`${title} (${unit}, UTC timestamps)`} style={{ width: "100%", height }}>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={CHART_MARGIN}>
            <defs>
              <linearGradient id="energix-recorded-fill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--chart-actual)" stopOpacity={0.28} />
                <stop offset="100%" stopColor="var(--chart-actual)" stopOpacity={0.0} />
              </linearGradient>
            </defs>
            <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
            {showForecastZone && forecastStart && lastStamp && (
              <ReferenceArea x1={forecastStart} x2={lastStamp} fill="var(--foreground)" fillOpacity={0.035} />
            )}
            {showForecastZone && forecastStart && (
              <ReferenceLine
                x={forecastStart}
                stroke="var(--foreground)"
                strokeOpacity={0.35}
                strokeDasharray="3 5"
              />
            )}
            <XAxis
              dataKey="t"
              tickFormatter={formatShortTime}
              tickLine={false}
              axisLine={false}
              minTickGap={42}
              tick={AXIS_TICK_STYLE}
            />
            <YAxis
              width={68}
              tickLine={false}
              axisLine={false}
              tickCount={5}
              unit={` ${unit}`}
              tickFormatter={(v: number) => v.toFixed(yTickDigits)}
              tick={AXIS_TICK_STYLE}
            />
            <Tooltip
              cursor={TOOLTIP_CURSOR_STYLE}
              content={<CustomTooltip unit={unit} />}
            />
            <Area
              type="monotone"
              dataKey="actual"
              name="Recorded"
              stroke="var(--chart-actual)"
              strokeWidth={2}
              fill="url(#energix-recorded-fill)"
              dot={false}
              isAnimationActive={false}
              connectNulls={false}
            />
            <Line
              type="monotone"
              dataKey="forecast"
              name="Predicted"
              stroke="var(--chart-forecast)"
              strokeWidth={2}
              strokeDasharray="5 5"
              dot={false}
              isAnimationActive={false}
              connectNulls={false}
            />
            {peakForecast && (
              <ReferenceDot
                x={peakForecast.t}
                y={peakForecast.val}
                r={5}
                fill="var(--signal)"
                stroke="var(--background)"
                strokeWidth={2}
              />
            )}
            {!peakForecast && peakActual && (
              <ReferenceDot
                x={peakActual.t}
                y={peakActual.val}
                r={5}
                fill="var(--glow)"
                stroke="var(--background)"
                strokeWidth={2}
              />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      {showTable && (
        <div className="max-h-60 overflow-auto rounded-xl border border-hairline bg-background p-2">
          <table className="w-full text-left font-mono text-[11px]">
            <caption className="sr-only">{title} tabular view</caption>
            <thead>
              <tr className="border-b border-hairline text-muted-foreground">
                <th scope="col" className="py-1.5 pr-3">Timestamp (UTC)</th>
                <th scope="col" className="py-1.5 pr-3">Recorded ({unit})</th>
                <th scope="col" className="py-1.5">Predicted ({unit})</th>
              </tr>
            </thead>
            <tbody>
              {data.map((pt, idx) => (
                <tr key={`${pt.t}-${idx}`} className="border-b border-hairline/40">
                  <td className="py-1 pr-3">{pt.t}</td>
                  <td className="py-1 pr-3 tabular-nums">
                    {pt.actual !== undefined && pt.actual !== null ? pt.actual.toFixed(2) : "—"}
                  </td>
                  <td className="py-1 tabular-nums">
                    {pt.forecast !== undefined && pt.forecast !== null ? pt.forecast.toFixed(2) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </figure>
  );
});
