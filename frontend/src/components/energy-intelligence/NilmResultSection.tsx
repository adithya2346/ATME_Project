import React from "react";
import { Cpu } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { EnergyNilmResult } from "../../types/energyAnalysis";

const DARK_TOOLTIP_STYLE: React.CSSProperties = {
  backgroundColor: "var(--popover)",
  borderColor: "var(--hairline)",
  borderRadius: "0.75rem",
  color: "var(--foreground)",
  fontSize: "12px",
};

export function NilmResultSection({ nilm }: { nilm: EnergyNilmResult }) {
  return (
    <section aria-label="NILM Appliance Detection Results" className="glass-panel rounded-3xl p-6 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
          <Cpu className="size-4 text-glow" aria-hidden="true" />
          <h2>Section 3: NILM Appliance-Level Circuit Disaggregation</h2>
        </div>
        <span className="rounded-full border border-hairline bg-surface/60 px-3 py-0.5 font-mono text-[10px] uppercase text-muted-foreground">
          Estimated (is_measured=false) · {nilm.capability_label}
        </span>
      </div>

      <p className="text-xs text-muted-foreground">{nilm.provenance_disclosure}</p>

      {!nilm.eligible ? (
        <div role="status" className="rounded-2xl border border-amber/35 bg-amber/10 p-4 text-xs space-y-2">
          <p className="font-semibold text-foreground">
            NILM Disaggregation Not Applicable ({nilm.status_code}) — Zero Fabricated Appliance Numbers
          </p>
          <ul className="list-disc pl-5 space-y-1 text-muted-foreground">
            {nilm.reasons.map((r, idx) => (
              <li key={idx}>{r}</li>
            ))}
          </ul>
          <p className="text-[11px] text-muted-foreground">
            Tip: Use &ldquo;Load Sample 1-Min Residential CSV&rdquo; above (or upload 1-minute residential telemetry) to run live CausalSeq2PointCNN disaggregation across Kitchen, Laundry/Fridge, and HVAC/Water Heater circuits.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          <div className="grid gap-3 md:grid-cols-4 text-xs">
            {nilm.summary_by_circuit.map((c) => (
              <div key={c.appliance_type_code} className="rounded-2xl border border-hairline bg-card/55 p-4 space-y-1">
                <div className="text-[11px] font-mono uppercase text-muted-foreground">{c.appliance_type_code}</div>
                <div className="font-semibold text-foreground">{c.display_name}</div>
                <div className="font-mono text-xl font-semibold tabular-nums text-glow">
                  {c.estimated_energy_kwh.toFixed(3)} kWh
                </div>
                <div className="font-mono text-[11px] text-muted-foreground">
                  {(c.share_of_aggregate * 100).toFixed(1)}% of total · Peak {c.peak_power_w.toFixed(0)} W
                </div>
                {c.active_intervals > 0 && (
                  <div className="text-[11px] text-muted-foreground">
                    Active intervals: {c.active_intervals} / {c.total_intervals} min
                  </div>
                )}
              </div>
            ))}
          </div>

          <div className="rounded-2xl border border-hairline bg-card/40 p-4">
            <h3 className="mb-3 text-xs font-semibold text-foreground">
              Estimated Circuit Contribution (% Share of Total Aggregate Consumption)
            </h3>
            <div style={{ width: "100%", height: 220 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={nilm.summary_by_circuit.map((c) => ({
                    circuit: c.display_name.split("(")[0].trim(),
                    pct: Number((c.share_of_aggregate * 100).toFixed(1)),
                    kwh: c.estimated_energy_kwh,
                  }))}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--hairline)" />
                  <XAxis dataKey="circuit" tick={{ fill: "var(--muted-foreground)", fontSize: 11 }} />
                  <YAxis tick={{ fill: "var(--muted-foreground)", fontSize: 11 }} unit="%" />
                  <Tooltip contentStyle={DARK_TOOLTIP_STYLE} formatter={(v) => [`${Number(v).toFixed(1)}%`, "Share"]} />
                  <Bar dataKey="pct" name="Share (%)" fill="var(--glow)" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          {nilm.events.length > 0 && (
            <div className="rounded-2xl border border-hairline bg-card/40 p-4 text-xs">
              <h3 className="mb-2 font-semibold text-foreground">Detected Circuit Operating Patterns (Latest Cycles, UTC)</h3>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {nilm.events.slice(0, 6).map((ev, i) => (
                  <div key={i} className="rounded-xl border border-hairline bg-background/50 p-2.5">
                    <div className="font-medium text-foreground">{ev.display_name}</div>
                    <div className="font-mono text-[11px] text-muted-foreground">
                      {ev.start_utc.slice(11, 16)}–{ev.end_utc.slice(11, 16)} UTC ({ev.duration_intervals}m) · {ev.estimated_energy_kwh.toFixed(3)} kWh
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
