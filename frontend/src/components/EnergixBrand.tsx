import React from "react";

export function Backdrop() {
  return (
    <div aria-hidden="true" className="pointer-events-none fixed inset-0 -z-10 overflow-hidden bg-background">
      <div className="app-grid absolute inset-0" />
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
    <p className={`font-mono text-[11px] uppercase tracking-[0.14em] text-muted-foreground ${className}`}>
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
  tone?: "glow" | "signal" | "forecast" | "muted" | "danger";
}) {
  const styles = {
    glow: "border-glow/40 bg-glow/10 text-glow",
    signal: "border-signal/40 bg-signal/10 text-signal",
    forecast: "border-forecast/40 bg-forecast/10 text-forecast",
    muted: "border-hairline bg-surface text-muted-foreground",
    danger: "border-destructive/40 bg-destructive/15 text-destructive",
  }[tone];

  return (
    <span
      className={`inline-flex shrink-0 items-center rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-medium tracking-[0.12em] ${styles}`}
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
    <div className="min-w-0 sm:border-l sm:border-hairline sm:pl-5">
      <div className="flex items-center gap-2">
        <Eyebrow>{label}</Eyebrow>
        {badge}
      </div>
      <p className="mt-2 flex items-baseline gap-2 text-2xl sm:text-3xl font-semibold leading-none tracking-tight tabular-nums text-foreground">
        <span>{value}</span>
        {unit && <span className="text-sm font-normal tracking-normal text-muted-foreground">{unit}</span>}
      </p>
    </div>
  );
}
