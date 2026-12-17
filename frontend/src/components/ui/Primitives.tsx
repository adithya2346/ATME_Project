import React from "react";

export function PageHeader({
  eyebrow,
  title,
  subtitle,
  actions,
}: {
  eyebrow?: string;
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 border-b border-hairline pb-4">
      <div className="min-w-0 space-y-1">
        {eyebrow && (
          <p className="font-mono text-[11px] uppercase tracking-[0.14em] text-muted-foreground">{eyebrow}</p>
        )}
        <h1 className="text-xl font-semibold tracking-tight text-foreground">{title}</h1>
        {subtitle && <p className="text-xs text-muted-foreground max-w-3xl">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function KpiCard({
  label,
  value,
  unit,
  subtext,
  tone = "neutral",
}: {
  label: string;
  value: string;
  unit?: string;
  subtext?: string;
  tone?: "neutral" | "glow" | "forecast" | "signal" | "danger";
}) {
  const toneCls = {
    neutral: "text-foreground",
    glow: "text-glow",
    forecast: "text-forecast",
    signal: "text-signal",
    danger: "text-destructive",
  }[tone];

  return (
    <div className="rounded-xl border border-hairline bg-surface/60 p-3.5 space-y-1">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className={`font-mono text-xl font-semibold tabular-nums ${toneCls}`}>
        {value}
        {unit && <span className="ml-1 text-xs font-normal text-muted-foreground">{unit}</span>}
      </div>
      {subtext && <div className="text-[11px] text-muted-foreground">{subtext}</div>}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="rounded-xl border border-dashed border-hairline bg-background/60 p-5 text-center space-y-2">
      <p className="text-sm font-medium text-foreground">{title}</p>
      <p className="text-xs text-muted-foreground max-w-md mx-auto">{description}</p>
      {action && <div className="pt-1">{action}</div>}
    </div>
  );
}
