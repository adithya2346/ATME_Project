import React from "react";

interface SeriesPoint {
  label: string;
  value: number;
  secondary?: number | null;
}

interface Props {
  data: SeriesPoint[];
  primaryLabel: string;
  secondaryLabel?: string;
  unit?: string;
  height?: number;
}

export const SvgLineChart: React.FC<Props> = ({
  data,
  primaryLabel,
  secondaryLabel,
  unit = "kWh",
  height = 220,
}) => {
  if (!data.length) {
    return (
      <div className="flex h-44 items-center justify-center rounded-md border border-dashed border-slate-300 bg-slate-50 text-sm text-slate-500">
        No time-series points available yet.
      </div>
    );
  }

  const width = 760;
  const padL = 48;
  const padR = 16;
  const padT = 16;
  const padB = 28;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const allVals: number[] = [];
  for (const pt of data) {
    if (Number.isFinite(pt.value)) allVals.push(pt.value);
    if (pt.secondary !== undefined && pt.secondary !== null && Number.isFinite(pt.secondary)) {
      allVals.push(pt.secondary);
    }
  }
  const minVal = Math.min(0, ...allVals);
  const maxVal = Math.max(1, ...allVals);
  const span = Math.max(maxVal - minVal, 1e-6);

  const xAt = (idx: number) =>
    data.length === 1 ? padL + plotW / 2 : padL + (idx / (data.length - 1)) * plotW;
  const yAt = (v: number) => padT + plotH - ((v - minVal) / span) * plotH;

  const primaryPath = data
    .map((pt, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(pt.value).toFixed(1)}`)
    .join(" ");

  const hasSecondary = data.some((d) => d.secondary !== undefined && d.secondary !== null);
  const secondaryCoords: string[] = [];
  data.forEach((pt, i) => {
    if (pt.secondary !== undefined && pt.secondary !== null && Number.isFinite(pt.secondary)) {
      secondaryCoords.push(`${secondaryCoords.length === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(pt.secondary).toFixed(1)}`);
    }
  });

  return (
    <div className="w-full overflow-x-auto">
      <div className="mb-2 flex items-center gap-4 text-xs text-slate-600">
        <span className="inline-flex items-center gap-1.5 font-medium">
          <span className="h-2.5 w-2.5 rounded-full bg-blue-700" />
          {primaryLabel} ({unit})
        </span>
        {hasSecondary && secondaryLabel && (
          <span className="inline-flex items-center gap-1.5 font-medium">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-600" />
            {secondaryLabel} ({unit})
          </span>
        )}
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full h-auto" role="img" aria-label={primaryLabel}>
        <line x1={padL} y1={padT} x2={padL} y2={padT + plotH} stroke="#cbd5e1" strokeWidth="1" />
        <line x1={padL} y1={padT + plotH} x2={width - padR} y2={padT + plotH} stroke="#cbd5e1" strokeWidth="1" />
        <text x={padL - 6} y={padT + 10} textAnchor="end" fontSize="10" fill="#64748b">
          {maxVal.toFixed(0)}
        </text>
        <text x={padL - 6} y={padT + plotH} textAnchor="end" fontSize="10" fill="#64748b">
          {minVal.toFixed(0)}
        </text>
        <text x={padL} y={height - 6} fontSize="10" fill="#64748b">
          {data[0]?.label.slice(0, 16)}
        </text>
        <text x={width - padR} y={height - 6} textAnchor="end" fontSize="10" fill="#64748b">
          {data[data.length - 1]?.label.slice(0, 16)}
        </text>
        {hasSecondary && secondaryCoords.length > 1 && (
          <path d={secondaryCoords.join(" ")} fill="none" stroke="#059669" strokeWidth="2" strokeDasharray="4 3" />
        )}
        <path d={primaryPath} fill="none" stroke="#1d4ed8" strokeWidth="2.2" />
      </svg>
    </div>
  );
};
