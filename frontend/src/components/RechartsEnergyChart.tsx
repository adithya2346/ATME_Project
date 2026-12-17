import React from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceDot,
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
    <div className="rounded-xl border border-hairline bg-popover px-3.5 py-2.5 shadow-2xl">
      <p className="font-mono text-[11px] text-muted-foreground">{formatShortTime(pt.t)}</p>
      {hasActual && (
        <p className="mt-1 flex items-center gap-2 text-sm font-medium tabular-nums text-foreground">
          <span className="h-0.5 w-3.5 bg-glow" />
          Recorded: {Number(pt.actual).toFixed(2)} {unit}
        </p>
      )}
      {hasForecast && (
        <p className="mt-0.5 flex items-center gap-2 text-sm font-medium tabular-nums text-foreground">
          <span className="h-0.5 w-3.5 border-t-2 border-dashed border-foreground" />
          Forecast: {Number(pt.forecast).toFixed(2)} {unit}
        </p>
      )}
    </div>
  );
}

export const RechartsEnergyChart: React.FC<{
  data: ChartPoint[];
  unit?: string;
  height?: number;
  emptyText?: string;
}> = ({
  data,
  unit = "kWh",
  height = 300,
  emptyText = "No verified telemetry series ingested for this selection yet.",
}) => {
  if (!data.length) {
    return (
      <div
        className="flex items-center justify-center rounded-2xl border border-dashed border-hairline bg-background/40 text-sm text-muted-foreground"
        style={{ height }}
      >
        {emptyText}
      </div>
    );
  }

  let peakPoint: { t: string; val: number } | null = null;
  for (const pt of data) {
    const val = pt.forecast ?? pt.actual;
    if (val !== undefined && val !== null && Number.isFinite(val)) {
      if (!peakPoint || val > peakPoint.val) {
        peakPoint = { t: pt.t, val };
      }
    }
  }

  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={data} margin={{ top: 22, right: 16, bottom: 4, left: 0 }}>
          <defs>
            <linearGradient id="energix-recorded-fill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--glow)" stopOpacity={0.34} />
              <stop offset="100%" stopColor="var(--glow)" stopOpacity={0.0} />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} stroke="var(--hairline)" />
          <XAxis
            dataKey="t"
            tickFormatter={formatShortTime}
            tickLine={false}
            axisLine={false}
            minTickGap={42}
            tick={{ fill: "var(--muted-foreground)", fontSize: 11 }}
          />
          <YAxis
            width={56}
            tickLine={false}
            axisLine={false}
            tickCount={5}
            tickFormatter={(v: number) => `${v.toFixed(0)}`}
            tick={{ fill: "var(--muted-foreground)", fontSize: 11 }}
          />
          <Tooltip
            cursor={{ stroke: "var(--foreground)", strokeOpacity: 0.25 }}
            content={<CustomTooltip unit={unit} />}
          />
          <Area
            type="monotone"
            dataKey="actual"
            name="Recorded"
            stroke="var(--glow)"
            strokeWidth={2}
            fill="url(#energix-recorded-fill)"
            dot={false}
            isAnimationActive={false}
            connectNulls={false}
          />
          <Line
            type="monotone"
            dataKey="forecast"
            name="Forecast"
            stroke="var(--foreground)"
            strokeWidth={2}
            strokeDasharray="5 5"
            dot={false}
            isAnimationActive={false}
            connectNulls={false}
          />
          {peakPoint && (
            <ReferenceDot
              x={peakPoint.t}
              y={peakPoint.val}
              r={5}
              fill="var(--signal)"
              stroke="var(--background)"
              strokeWidth={2}
            />
          )}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
};
