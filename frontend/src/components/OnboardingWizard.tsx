import { CheckCircle2, Compass, X } from "lucide-react";

export interface OnboardingWizardProps {
  hasBuildings: boolean;
  historyHours: number;
  hasForecast: boolean;
  onNavigate: (tab: string) => void;
  onDismiss: () => void;
}

export default function OnboardingWizard({
  hasBuildings,
  historyHours,
  hasForecast,
  onNavigate,
  onDismiss,
}: OnboardingWizardProps) {
  const steps = [
    {
      title: "1. Add a building or import verified history",
      detail: "Register your own facility or import a real BDG2, UCI Household, or UCI Steel dataset without manual CSV prep.",
      done: hasBuildings,
      cta: "Open Buildings & Import",
      tab: "buildings",
    },
    {
      title: "2. Confirm hourly readings & warmup",
      detail: "24h unlocks limited fallback, 192h unlocks global LightGBM/XGBoost, and 720h unlocks personalization validation.",
      done: historyHours >= 192,
      cta: historyHours > 0 ? `${historyHours}h recorded — manage data` : "Upload CSV / Import",
      tab: "buildings",
    },
    {
      title: "3. Generate 24-hour forecast",
      detail: "Run causal day-ahead inference using LightGBM, XGBoost, or a validated personalized model.",
      done: hasForecast,
      cta: "Open Forecasting",
      tab: "forecasting",
    },
    {
      title: "4. Inspect insights & export reports",
      detail: "Review detected anomalies, tariff-aware savings, circuit NILM, and printable reports.",
      done: hasForecast && historyHours >= 24,
      cta: "Open Insights",
      tab: "anomalies",
    },
  ];

  return (
    <section
      aria-label="Getting started guide"
      className="glass-panel rounded-3xl border border-glow/30 p-5 space-y-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Compass className="size-4 text-glow" />
          <div>
            <h2 className="text-sm font-semibold text-foreground">Quick-Start Guide</h2>
            <p className="text-xs text-muted-foreground">
              Four guided steps from facility setup to verified forecasting and reports.
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss quick-start guide"
          className="min-h-[36px] min-w-[36px] inline-flex items-center justify-center rounded-lg border border-hairline p-1.5 text-muted-foreground hover:text-foreground"
        >
          <X className="size-3.5" aria-hidden="true" />
        </button>
      </div>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        {steps.map((s) => (
          <div key={s.title} className="rounded-2xl border border-hairline bg-card/70 p-3.5 flex flex-col justify-between gap-3">
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium text-foreground">{s.title}</span>
                <CheckCircle2 className={`size-4 shrink-0 ${s.done ? "text-glow" : "text-muted-foreground/40"}`} />
              </div>
              <p className="text-xs text-muted-foreground leading-relaxed">{s.detail}</p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate(s.tab)}
              className="w-full rounded-xl border border-hairline bg-background/80 px-3 py-1.5 text-xs font-medium text-foreground hover:border-glow/50"
            >
              {s.cta}
            </button>
          </div>
        ))}
      </div>
    </section>
  );
}
