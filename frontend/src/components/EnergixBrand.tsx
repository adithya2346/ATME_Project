import React from "react";

const STARS: ReadonlyArray<readonly [number, number, number]> = [
  [6, 12, 1], [14, 34, 1.5], [22, 8, 1], [31, 22, 1], [38, 46, 1.5], [47, 14, 1], [55, 30, 1],
  [63, 9, 1.5], [71, 38, 1], [79, 18, 1], [86, 44, 1.5], [93, 26, 1], [10, 58, 1], [27, 66, 1],
  [44, 72, 1], [58, 62, 1.5], [74, 70, 1], [90, 64, 1], [18, 82, 1], [66, 86, 1],
];

export function Backdrop() {
  return (
    <div aria-hidden="true" className="pointer-events-none fixed inset-0 -z-10 overflow-hidden bg-background">
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_90%_60%_at_50%_-10%,color-mix(in_oklab,var(--surface)_95%,transparent),transparent_70%)]" />
      <div className="animate-breathe absolute left-1/2 top-[-22rem] h-[40rem] w-[70rem] max-w-[160vw] -translate-x-1/2 rounded-full bg-[radial-gradient(closest-side,color-mix(in_oklab,var(--brand)_30%,transparent),transparent)] blur-3xl" />
      <div className="app-grid absolute inset-0" />
      {STARS.map(([x, y, size], i) => (
        <span
          key={i}
          className="absolute rounded-full bg-foreground/40"
          style={{ left: `${x}%`, top: `${y}%`, width: size, height: size }}
        />
      ))}
    </div>
  );
}

export function LogoMark({ className = "size-7" }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" className={className} aria-hidden="true">
      <path d="M22 14.7A20 20 0 0 0 22 49.3" fill="none" stroke="var(--foreground)" strokeWidth="5" strokeLinecap="round" />
      <path d="M42 14.7A20 20 0 0 1 42 49.3" fill="none" stroke="var(--glow)" strokeWidth="5" strokeLinecap="round" />
      <path d="M34.5 20 26 34h6l-2.5 10L38 30h-6z" fill="var(--signal)" />
    </svg>
  );
}

export function Eyebrow({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return (
    <p className={`font-mono text-[11px] uppercase tracking-[0.16em] text-muted-foreground ${className}`}>
      {children}
    </p>
  );
}

export function VerifiedTag() {
  return (
    <span className="inline-flex shrink-0 items-center rounded-full border border-glow/40 bg-glow/10 px-2 py-0.5 font-mono text-[10px] font-medium tracking-[0.14em] text-glow">
      VERIFIED
    </span>
  );
}

export function StatusBadge({
  label,
  tone = "glow",
}: {
  label: string;
  tone?: "glow" | "signal" | "muted" | "danger";
}) {
  const styles = {
    glow: "border-glow/40 bg-glow/10 text-glow",
    signal: "border-signal/40 bg-signal/10 text-signal",
    muted: "border-hairline bg-surface/60 text-muted-foreground",
    danger: "border-destructive/40 bg-destructive/15 text-destructive",
  }[tone];

  return (
    <span
      className={`inline-flex shrink-0 items-center rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-medium tracking-[0.14em] ${styles}`}
    >
      {label}
    </span>
  );
}

export function HeroFigure({
  label,
  value,
  unit,
  badge,
}: {
  label: string;
  value: string;
  unit?: string;
  badge?: React.ReactNode;
}) {
  return (
    <div className="min-w-0 sm:border-l sm:border-hairline sm:pl-6">
      <div className="flex items-center gap-2">
        <Eyebrow>{label}</Eyebrow>
        {badge}
      </div>
      <p className="mt-2 flex items-baseline gap-2 text-[2.1rem] font-medium leading-none tracking-tight tabular-nums text-foreground">
        <span>{value}</span>
        {unit && <span className="text-sm font-normal tracking-normal text-muted-foreground">{unit}</span>}
      </p>
    </div>
  );
}
