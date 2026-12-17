import React, { useState } from "react";
import { Cpu, Table as TableIcon } from "lucide-react";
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
  const [showTable, setShowTable] = useState(false);

  return (
    <section aria-label="NILM Appliance Detection Results" className="glass-panel rounded-2xl p-6 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
          <Cpu className="size-4 text-glow" aria-hidden="true" />
          <h2>Section 3: NILM Appliance-Level Circuit Disaggregation</h2>
        </div>
        <span className="rounded-full border border-hairline bg-surface px-3 py-0.5 font-mono text-[10px] uppercase text-muted-foreground">
          Estimated (is_measured=false) · {nilm.capability_label}
        </span>
      </div>

      <p className="text-xs text-muted-foreground">{nilm.provenance_disclosure}</p>

      {!nilm.eligible ? (
        <div role="status" className="rounded-xl border border-amber/35 bg-amber/10 p-4 text-xs space-y-2">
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
              <div key={c.appliance_type_code} className="rounded-xl border border-hairline bg-surface/55 p-4 space-y-1">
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

          <div className="rounded-xl border border-hairline bg-surface/40 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-semibold text-foreground">
                Estimated Circuit Contribution (% Share of Total Aggregate Consumption)
              </h3>
              <button
                type="button"
                aria-expanded={showTable}
                onClick={() => setShowTable((v) => !v)}
                className="min-h-[30px] inline-flex items-center gap-1 rounded-lg border border-hairline bg-background px-2 py-1 text-[11px]"
              >
                <TableIcon className="size-3" aria-hidden="true" />
                {showTable ? "Hide Table" : "View Table"}
              </button>
            </div>
            <div role="img" aria-label="Estimated circuit percentage share bar chart" style={{ width: "100%", height: 220 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={nilm.summary_by_circuit.map((c) => ({
                    circuit: c.display_name.split("(")[0].trim(),
                    pct: Number((c.share_of_aggregate * 100).toFixed(1)),
                    kwh: c.estimated_energy_kwh,
                  }))}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                  <XAxis dataKey="circuit" tick={{ fill: "var(--muted-foreground)", fontSize: 11 }} />
                  <YAxis tick={{ fill: "var(--muted-foreground)", fontSize: 11 }} unit="%" />
                  <Tooltip contentStyle={DARK_TOOLTIP_STYLE} formatter={(v) => [`${Number(v).toFixed(1)}%`, "Estimated Share"]} />
                  <Bar dataKey="pct" name="Share (%)" fill="var(--chart-actual)" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            {showTable && (
              <div className="overflow-x-auto rounded-lg border border-hairline bg-background p-2">
                <table className="w-full text-left font-mono text-[11px]">
                  <thead>
                    <tr className="border-b border-hairline text-muted-foreground">
                      <th scope="col" className="py-1 pr-3">Circuit</th>
                      <th scope="col" className="py-1 pr-3">Estimated (kWh)</th>
                      <th scope="col" className="py-1 pr-3">Share (%)</th>
                      <th scope="col" className="py-1">Peak Power (W)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {nilm.summary_by_circuit.map((c) => (
                      <tr key={c.appliance_type_code} className="border-b border-hairline/40">
                        <td className="py-1 pr-3">{c.display_name}</td>
                        <td className="py-1 pr-3 tabular-nums">{c.estimated_energy_kwh.toFixed(3)}</td>
                        <td className="py-1 pr-3 tabular-nums">{(c.share_of_aggregate * 100).toFixed(1)}%</td>
                        <td className="py-1 tabular-nums">{c.peak_power_w.toFixed(0)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {nilm.events.length > 0 && (
            <div className="rounded-xl border border-hairline bg-surface/40 p-4 text-xs">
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
