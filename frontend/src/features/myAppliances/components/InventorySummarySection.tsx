import { Info, Pencil, PlugZap, Trash2 } from "lucide-react";
import { EmptyState, KpiCard } from "../../../components/ui/Primitives";
import { CATALOGUE_BY_ID, ROOMS } from "../catalogue";
import type { MyApplianceInventoryItem } from "../types";
import {
  DAYS_PER_MONTH_ASSUMPTION,
  DAYS_PER_YEAR_ASSUMPTION,
  calculateItemDailyKwh,
  formatDailyKwhEstimate,
  summarizeInventory,
} from "../validation";
import { ApplianceIcon } from "./ApplianceIcon";

export function InventorySummarySection({
  items,
  onEditItem,
  onRemoveItem,
}: {
  items: readonly MyApplianceInventoryItem[];
  onEditItem: (catalogueId: string) => void;
  onRemoveItem: (catalogueId: string) => void;
}) {
  const summary = summarizeInventory(items);

  return (
    <section id="my-home-inventory-summary" aria-label="My Home Inventory Summary" className="glass-panel rounded-2xl p-5 space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-hairline pb-3">
        <div className="space-y-1">
          <h2 className="text-base font-semibold text-foreground">My Home Inventory Summary</h2>
          <p className="text-xs text-muted-foreground">
            Estimated energy consumption — based on user-provided information. Independent of facility forecasts, BDG2 telemetry, and savings estimates.
          </p>
        </div>
      </div>

      {items.length === 0 ? (
        <EmptyState
          title="No appliances added to your home yet"
          description="Select appliances from the Basic or Luxury sections above to organize them by room and optionally estimate daily kWh from rated power and hours."
        />
      ) : (
        <div className="space-y-5">
          {/* Top inventory + conservative estimate KPIs */}
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <KpiCard label="Selected Types" value={String(summary.selectedTypesCount)} />
            <KpiCard label="Total Quantity" value={String(summary.totalQuantity)} />
            <KpiCard label="Basic Selected" value={String(summary.basicSelectedCount)} />
            <KpiCard label="Luxury Selected" value={String(summary.luxurySelectedCount)} />
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <KpiCard
              label="Estimated Daily Total"
              value={
                summary.includedInEstimateCount > 0
                  ? formatDailyKwhEstimate(summary.totalEstimatedDailyKwh)
                  : "Needs inputs"
              }
              unit={summary.includedInEstimateCount > 0 ? "kWh/day (est.)" : undefined}
              tone={summary.includedInEstimateCount > 0 ? "glow" : "signal"}
              subtext={
                summary.includedInEstimateCount > 0
                  ? `From ${summary.includedInEstimateCount} item${summary.includedInEstimateCount === 1 ? "" : "s"} with both W and hours`
                  : "Add rated W and daily hours to calculate"
              }
            />
            <KpiCard
              label={`Estimated Monthly (${DAYS_PER_MONTH_ASSUMPTION}-day)`}
              value={
                summary.includedInEstimateCount > 0
                  ? formatDailyKwhEstimate(summary.totalEstimatedMonthlyKwh)
                  : "Needs inputs"
              }
              unit={summary.includedInEstimateCount > 0 ? "kWh/mo (est.)" : undefined}
              tone={summary.includedInEstimateCount > 0 ? "forecast" : "signal"}
              subtext={`Assumes ${DAYS_PER_MONTH_ASSUMPTION} identical days (no tariff rate assumed)`}
            />
            <KpiCard
              label={`Estimated Annual (${DAYS_PER_YEAR_ASSUMPTION}-day)`}
              value={
                summary.includedInEstimateCount > 0
                  ? formatDailyKwhEstimate(summary.totalEstimatedAnnualKwh)
                  : "Needs inputs"
              }
              unit={summary.includedInEstimateCount > 0 ? "kWh/yr (est.)" : undefined}
              tone={summary.includedInEstimateCount > 0 ? "forecast" : "signal"}
              subtext={`Assumes ${DAYS_PER_YEAR_ASSUMPTION} identical days (estimated, not measured)`}
            />
          </div>

          {/* Honest disclosure of excluded items and explicit calculation assumptions */}
          <div
            role="note"
            className="flex items-start gap-2.5 rounded-xl border border-hairline bg-background/60 px-4 py-3 text-xs text-muted-foreground"
          >
            <Info className="mt-0.5 size-4 shrink-0 text-forecast" aria-hidden="true" />
            <div className="space-y-1">
              <p className="font-medium text-foreground">
                Estimated energy consumption — based on user-provided information (not measured consumption).
              </p>
              <p>
                Daily formula used only when both rated wattage and hours exist:{" "}
                <span className="font-mono text-foreground">kWh/day = ratedPowerW × quantity × dailyUsageHours / 1000</span>.{" "}
                Monthly and annual figures multiply daily kWh by{" "}
                <span className="font-mono text-foreground">{DAYS_PER_MONTH_ASSUMPTION}</span> and{" "}
                <span className="font-mono text-foreground">{DAYS_PER_YEAR_ASSUMPTION}</span> days assuming steady daily use at nameplate wattage. Energy is shown in kWh only; no electricity tariff or currency is invented.{" "}
                {summary.excludedMissingInputsCount > 0
                  ? `${summary.excludedMissingInputsCount} selected appliance${summary.excludedMissingInputsCount === 1 ? " is excluded because it needs" : "s are excluded because they need"} power and hours.`
                  : "All selected appliances have both rated power and daily hours provided."}
              </p>
            </div>
          </div>

          {/* Stage E: Monitoring Readiness Architecture Placeholder */}
          <div
            aria-label="Device monitoring readiness"
            className="rounded-xl border border-hairline bg-background/40 p-4 space-y-2.5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <PlugZap className="size-4 text-muted-foreground" aria-hidden="true" />
                <h3 className="text-xs font-semibold uppercase tracking-[0.08em] text-foreground">
                  Monitoring &amp; Device Readiness
                </h3>
              </div>
              <span className="rounded-full border border-hairline bg-surface px-2.5 py-0.5 font-mono text-[11px] text-muted-foreground">
                Architecture Ready · Not Connected
              </span>
            </div>
            <div className="flex flex-wrap gap-1.5 text-[11px]" role="list" aria-label="Readiness state definitions">
              <span role="listitem" className="rounded-full border border-glow/40 bg-glow/10 px-2.5 py-0.5 text-glow">
                Selected (In Inventory)
              </span>
              <span role="listitem" className="rounded-full border border-signal/40 bg-signal/10 px-2.5 py-0.5 text-signal">
                Not connected
              </span>
              <span role="listitem" className="rounded-full border border-hairline bg-background px-2.5 py-0.5 text-muted-foreground">
                Connected (Future)
              </span>
              <span role="listitem" className="rounded-full border border-hairline bg-background px-2.5 py-0.5 text-muted-foreground">
                Telemetry available (Future)
              </span>
              <span role="listitem" className="rounded-full border border-hairline bg-background px-2.5 py-0.5 text-muted-foreground">
                Automation supported (Future)
              </span>
            </div>
            <p className="text-xs text-muted-foreground">
              Scheduling, remote control, and live device alerts: Coming later — requires a connected device and backend integration
            </p>
          </div>

          {/* Room-wise distribution summary */}
          <div className="space-y-2">
            <h3 className="text-xs font-semibold uppercase tracking-[0.08em] text-muted-foreground">
              Room-wise Distribution (All {ROOMS.length} Rooms)
            </h3>
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-4">
              {ROOMS.map((room) => {
                const roomItems = items.filter((it) => it.roomId === room.id);
                const roomQty = roomItems.reduce((sum, it) => sum + it.quantity, 0);
                const roomEstItems = roomItems
                  .map((it) => calculateItemDailyKwh(it))
                  .filter((val): val is number => val !== null);
                const roomEstTotal = roomEstItems.reduce((sum, v) => sum + v, 0);

                return (
                  <div key={room.id} className="rounded-xl border border-hairline bg-background/50 p-3 space-y-1">
                    <div className="text-xs font-medium text-foreground">{room.label}</div>
                    <div className="font-mono text-[11px] text-muted-foreground tabular-nums">
                      {roomItems.length} type{roomItems.length === 1 ? "" : "s"} · {roomQty} unit{roomQty === 1 ? "" : "s"}
                    </div>
                    <div className="font-mono text-[11px] text-glow tabular-nums">
                      {roomEstItems.length > 0
                        ? `~${formatDailyKwhEstimate(roomEstTotal)} kWh/day (est.)`
                        : roomItems.length > 0
                        ? "needs power and hours"
                        : "Empty"}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Per-room grouped appliance lists across all 7 rooms */}
          <div className="space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-[0.08em] text-muted-foreground">
              Grouped Appliances by Room
            </h3>
            <div className="grid gap-3 lg:grid-cols-2">
              {ROOMS.map((room) => {
                const roomItems = items.filter((it) => it.roomId === room.id);
                return (
                  <div key={room.id} className="rounded-xl border border-hairline bg-background/40 p-4 space-y-3">
                    <div className="flex items-center justify-between gap-2 border-b border-hairline/70 pb-2">
                      <h4 className="text-xs font-semibold text-foreground">{room.label}</h4>
                      <span className="font-mono text-[11px] text-muted-foreground">
                        {roomItems.length} {roomItems.length === 1 ? "type" : "types"}
                      </span>
                    </div>

                    {roomItems.length === 0 ? (
                      <p className="text-xs text-muted-foreground">No appliances assigned to this room.</p>
                    ) : (
                      <ul className="space-y-2">
                        {roomItems.map((entry) => {
                          const meta = CATALOGUE_BY_ID.get(entry.catalogueId);
                          if (!meta) return null;
                          const est = calculateItemDailyKwh(entry);

                          return (
                            <li
                              key={entry.catalogueId}
                              className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-hairline bg-surface/50 px-3 py-2.5"
                            >
                              <div className="flex min-w-0 items-center gap-2.5">
                                <span className="flex size-7 shrink-0 items-center justify-center rounded-lg border border-hairline bg-background text-glow">
                                  <ApplianceIcon iconKey={meta.iconKey} className="size-3.5" />
                                </span>
                                <div className="min-w-0 space-y-0.5">
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    <span className="text-xs font-medium text-foreground">{entry.displayName || meta.name}</span>
                                    <span className="rounded-full border border-hairline bg-background px-1.5 py-0.5 font-mono text-[10px] uppercase text-muted-foreground">
                                      {meta.category}
                                    </span>
                                    <span className="rounded-full border border-signal/40 bg-signal/10 px-2 py-0.5 font-mono text-[10px] text-signal">
                                      Not connected
                                    </span>
                                  </div>
                                  <div className="font-mono text-[11px] text-muted-foreground tabular-nums">
                                    Qty {entry.quantity}
                                    {entry.ratedPowerW !== undefined ? ` · ${entry.ratedPowerW} W` : ""}
                                    {entry.dailyUsageHours !== undefined ? ` · ${entry.dailyUsageHours} h/day` : ""}
                                    {" · "}
                                    {est !== null ? (
                                      <span className="text-glow">{formatDailyKwhEstimate(est)} kWh/day (estimated)</span>
                                    ) : (
                                      <span className="text-signal">needs power and hours</span>
                                    )}
                                  </div>
                                </div>
                              </div>

                              <div className="flex items-center gap-1.5">
                                <button
                                  type="button"
                                  aria-label={`Edit ${meta.name}`}
                                  onClick={() => onEditItem(entry.catalogueId)}
                                  className="inline-flex min-h-[30px] items-center gap-1 rounded-lg border border-hairline bg-background px-2.5 py-1 text-[11px] font-medium text-foreground hover:border-glow/40"
                                >
                                  <Pencil className="size-3" aria-hidden="true" />
                                  Edit
                                </button>
                                <button
                                  type="button"
                                  aria-label={`Remove ${meta.name}`}
                                  onClick={() => onRemoveItem(entry.catalogueId)}
                                  className="inline-flex min-h-[30px] items-center gap-1 rounded-lg border border-hairline bg-background px-2.5 py-1 text-[11px] font-medium text-destructive hover:border-destructive/50"
                                >
                                  <Trash2 className="size-3" aria-hidden="true" />
                                  Remove
                                </button>
                              </div>
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
