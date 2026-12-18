import { Zap } from "lucide-react";
import type { ReactNode } from "react";

export function Identity() {
  return (
    <div className="identity">
      <Zap fill="currentColor" />
      ENERGIX <em>AI</em>
    </div>
  );
}

// Layered contour lines echo a fluctuating load without representing data.
export function Horizon() {
  return (
    <svg
      className="horizon"
      aria-hidden="true"
      viewBox="0 0 800 500"
      preserveAspectRatio="none"
    >
      <defs>
        <linearGradient id="sun" x2="0" y2="1">
          <stop stopColor="#cbffe4" />
          <stop offset="1" stopColor="#00e88f" stopOpacity=".05" />
        </linearGradient>
        <linearGradient id="ridge">
          <stop stopColor="#00c9b7" />
          <stop offset=".58" stopColor="#77ffbc" />
          <stop offset="1" stopColor="#00e88f" />
        </linearGradient>
      </defs>
      {[260, 214, 168, 122].map((r) => (
        <circle
          key={r}
          cx="547"
          cy="204"
          r={r}
          fill="none"
          stroke="#a5ffdc"
          opacity=".12"
        />
      ))}
      <circle cx="547" cy="204" r="89" fill="url(#sun)" />
      {Array.from({ length: 64 }, (_, i) => (
        <path
          key={i}
          d={`M-5 ${156 + i * 5} C165 ${40 + i * 8} 229 ${430 - i * 1.6} 422 ${269 + i * 3} S710 ${110 + i * 7} 810 ${212 + i * 5} V550H-5Z`}
          stroke="url(#ridge)"
          strokeOpacity={0.85 - i * 0.011}
          fill="#07302a"
        />
      ))}
      {Array.from({ length: 44 }, (_, i) => (
        <path
          key={i}
          d={`M-5 ${350 + i * 4} Q200 ${132 + i * 7} 425 ${317 + i * 4} T810 ${275 + i * 6}`}
          fill="none"
          stroke="#00e88f"
          opacity={0.75 - i * 0.016}
        />
      ))}
    </svg>
  );
}

export function Card({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return <section className={"energy-card " + className}>{children}</section>;
}
export function Metric({
  icon,
  label,
  value,
  unit,
}: {
  icon: ReactNode;
  label: string;
  value: ReactNode;
  unit: string;
}) {
  return (
    <Card>
      <div className="metric-label">
        {icon}
        {label}
      </div>
      <strong>
        {value ?? "—"} <small>{unit}</small>
      </strong>
    </Card>
  );
}

export function Skeleton({ label }: { label: string }) {
  return (
    <div role="status" className="skeleton">
      <Identity />
      <p>{label}</p>
    </div>
  );
}

export function Switch({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (next: boolean) => void;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      className="energy-switch"
      onClick={() => onChange(!checked)}
    >
      {label}
      <span aria-hidden="true">{checked ? "On" : "Off"}</span>
    </button>
  );
}
