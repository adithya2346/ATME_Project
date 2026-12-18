import { Activity, AlertTriangle, User, Zap } from "lucide-react";
import type {
  EnergyAnalysisJobResponse,
  EnergyRecommendationResult,
  EnergySummaryResult,
} from "../../types/energyAnalysis";

function PriorityPill({ priority }: { priority: "High" | "Medium" | "Low" }) {
  const cls =
    priority === "High"
      ? "border-destructive/40 bg-destructive/10 text-destructive"
      : priority === "Medium"
      ? "border-amber/40 bg-amber/10 text-amber"
      : "border-hairline bg-surface/60 text-muted-foreground";
  return <span className={`rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider ${cls}`}>{priority}</span>;
}

export function SubmittedUserProfileSection({ jobState }: { jobState: EnergyAnalysisJobResponse }) {
  return (
    <section aria-label="User Information" className="glass-panel rounded-3xl p-6 space-y-4">
      <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
        <User className="size-4 text-glow" aria-hidden="true" />
        <h2>Section 1: Submitted User &amp; Building Profile</h2>
      </div>
      <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
        <div className="rounded-2xl border border-hairline bg-card/50 p-3">
          <dt className="text-muted-foreground">Owner / Contact</dt>
          <dd className="mt-1 font-semibold text-foreground">{jobState.user_details.full_name}</dd>
          <dd className="text-muted-foreground">{jobState.user_details.email}</dd>
        </div>
        <div className="rounded-2xl border border-hairline bg-card/50 p-3">
          <dt className="text-muted-foreground">Facility &amp; Domain</dt>
          <dd className="mt-1 font-semibold text-foreground">
            {jobState.user_details.building_type} → {jobState.user_details.normalized_category}
          </dd>
          <dd className="text-muted-foreground">
            {jobState.user_details.occupants} occupants · {jobState.user_details.area_sqft.toLocaleString("en-IN")} sq ft ({jobState.user_details.floor_area_m2} m²)
          </dd>
        </div>
        <div className="rounded-2xl border border-hairline bg-card/50 p-3">
          <dt className="text-muted-foreground">Location &amp; Tariff</dt>
          <dd className="mt-1 font-semibold text-foreground">{jobState.user_details.location}</dd>
          <dd className="font-mono tabular-nums text-muted-foreground">
            ₹{jobState.user_details.tariff_inr_per_kwh.toFixed(2)}/kWh · Budget ₹{jobState.user_details.monthly_budget_inr.toLocaleString("en-IN")}
          </dd>
        </div>
        <div className="rounded-2xl border border-hairline bg-card/50 p-3">
          <dt className="text-muted-foreground">Uploaded Telemetry</dt>
          <dd className="mt-1 font-semibold text-foreground">{jobState.csv_metadata.filename}</dd>
          <dd className="font-mono text-muted-foreground">
            {jobState.csv_metadata.valid_rows} valid rows · {jobState.csv_metadata.sampling_interval_seconds}s ({jobState.csv_metadata.value_source_unit})
          </dd>
        </div>
      </dl>
    </section>
  );
}

export function RecommendationsResultSection({ rec }: { rec: EnergyRecommendationResult }) {
  return (
    <section aria-label="AI Energy Recommendations" className="glass-panel rounded-3xl p-6 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
          <Zap className="size-4 text-glow" aria-hidden="true" />
          <h2>Section 4: Personalized AI Energy Recommendations</h2>
        </div>
        <span className="font-mono text-xs text-glow">
          Potential Monthly Savings: {rec.potential_monthly_saving_kwh.toFixed(1)} kWh (₹
          {rec.potential_monthly_saving_inr.toLocaleString("en-IN")} · -{rec.potential_reduction_pct.toFixed(1)}%)
        </span>
      </div>

      {rec.high_consumption_warnings.length > 0 && (
        <div className="space-y-2">
          {rec.high_consumption_warnings.map((w) => (
            <div key={w.appliance_type_code} role="status" className="flex items-start gap-2.5 rounded-2xl border border-amber/40 bg-amber/10 p-3 text-xs">
              <AlertTriangle className="size-4 text-amber shrink-0 mt-0.5" aria-hidden="true" />
              <div>
                <span className="font-semibold text-foreground">High-Consumption Warning: </span>
                <span className="text-muted-foreground">{w.message}</span>
              </div>
            </div>
          ))}
        </div>
      )}

      {rec.recommendations.length === 0 ? (
        <p className="text-xs text-muted-foreground">
          No excess overnight, weekend, or peak-circuit anomalies exceeded optimization thresholds in this upload.
        </p>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {rec.recommendations.map((item, idx) => (
            <article key={idx} className="rounded-2xl border border-hairline bg-card/55 p-4 text-xs space-y-2">
              <div className="flex items-start justify-between gap-2">
                <h3 className="font-semibold text-foreground">{item.title}</h3>
                <PriorityPill priority={item.priority} />
              </div>
              <p className="text-muted-foreground">{item.reason}</p>
              <div className="rounded-xl border border-hairline/70 bg-background/40 p-2.5 text-[11px]">
                <span className="font-medium text-foreground">Suggested Schedule: </span>
                <span className="text-muted-foreground">{item.recommended_schedule}</span>
              </div>
              <div className="flex flex-wrap gap-4 font-mono text-[11px] tabular-nums text-glow">
                <span>Save ~{item.estimated_monthly_saving_kwh.toFixed(1)} kWh/mo</span>
                <span>Save ~₹{item.estimated_monthly_saving_inr.toLocaleString("en-IN")}/mo</span>
                <span>-{item.consumption_reduction_pct.toFixed(1)}%</span>
              </div>
            </article>
          ))}
        </div>
      )}

      <p className="text-[11px] text-muted-foreground">{rec.disclaimer}</p>
    </section>
  );
}

export function FinalEnergySummarySection({ summary }: { summary: EnergySummaryResult }) {
  return (
    <section aria-label="Final Energy Summary" className="glass-panel rounded-3xl p-6 space-y-4">
      <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
        <Activity className="size-4 text-glow" aria-hidden="true" />
        <h2>Section 5: Final Energy Intelligence Summary</h2>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5 text-xs">
        <div className="rounded-2xl border border-hairline bg-card/55 p-4">
          <div className="text-muted-foreground">Total Historical Load</div>
          <div className="mt-1 font-mono text-xl font-semibold tabular-nums">
            {summary.total_historical_kwh.toFixed(2)} kWh
          </div>
          <div className="text-[11px] text-muted-foreground">{summary.analysis_span_days} days uploaded</div>
        </div>
        <div className="rounded-2xl border border-hairline bg-card/55 p-4">
          <div className="text-muted-foreground">Next 24h Forecast</div>
          <div className="mt-1 font-mono text-xl font-semibold tabular-nums">
            {summary.next_24h_forecast_kwh.toFixed(2)} kWh
          </div>
        </div>
        <div className="rounded-2xl border border-hairline bg-card/55 p-4">
          <div className="text-muted-foreground">Highest Consuming Driver</div>
          <div className="mt-1 font-medium text-foreground">{summary.highest_consuming_segment}</div>
        </div>
        <div className="rounded-2xl border border-hairline bg-card/55 p-4">
          <div className="text-muted-foreground">Est. Monthly Bill</div>
          <div className="mt-1 font-mono text-xl font-semibold tabular-nums">
            ₹{summary.estimated_monthly_bill_inr.toLocaleString("en-IN", { maximumFractionDigits: 0 })}
          </div>
          <div className="text-[11px] text-muted-foreground">
            Budget ₹{summary.monthly_budget_inr.toLocaleString("en-IN")} ({summary.budget_status.replace("_", " ")})
          </div>
        </div>
        <div className="rounded-2xl border border-glow/30 bg-glow/5 p-4">
          <div className="text-muted-foreground">Potential Savings</div>
          <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-glow">
            ₹{summary.potential_monthly_saving_inr.toLocaleString("en-IN")}
          </div>
          <div className="text-[11px] text-glow">
            {summary.potential_monthly_saving_kwh.toFixed(1)} kWh/mo (-{summary.potential_reduction_pct.toFixed(1)}%)
          </div>
        </div>
      </div>

      <ul className="space-y-1.5 text-xs text-muted-foreground list-disc pl-5">
        {summary.efficiency_insights.map((line, i) => (
          <li key={i}>{line}</li>
        ))}
      </ul>
    </section>
  );
}
