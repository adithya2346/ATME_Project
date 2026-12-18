import { Check, CheckCheck, Home, Plug, SlidersHorizontal, Sparkles, Trash2 } from "lucide-react";
import { APPLIANCE_CATALOGUE, CATEGORY_ORDER } from "../catalogue";
import type { CatalogueAppliance, MyApplianceInventoryItem } from "../types";

export function CatalogueBrowser({
  itemsById,
  editingId,
  onToggleSelect,
  onSelectAll,
  onClearSelection,
  onConfirmReferenceWattages,
  onEditItem,
}: {
  itemsById: ReadonlyMap<string, MyApplianceInventoryItem>;
  editingId: string | null;
  onToggleSelect: (catalogueId: string) => void;
  onSelectAll: () => void;
  onClearSelection: () => void;
  onConfirmReferenceWattages: () => void;
  onEditItem: (catalogueId: string) => void;
}) {
  const basicApps = APPLIANCE_CATALOGUE.filter((a) => a.category === "basic");
  const luxuryApps = APPLIANCE_CATALOGUE.filter((a) => a.category === "luxury");

  let selectedCount = 0;
  let referenceLoadW = 0;
  let unconfirmedCount = 0;
  let unconfirmedRefSumW = 0;
  let basicSelectedCount = 0;
  let luxurySelectedCount = 0;

  for (const app of APPLIANCE_CATALOGUE) {
    const saved = itemsById.get(app.id);
    if (!saved) continue;
    selectedCount += 1;
    if (app.category === "basic") basicSelectedCount += 1;
    else luxurySelectedCount += 1;

    const effectiveRefW = (saved.ratedPowerW ?? app.referencePowerW) * saved.quantity;
    referenceLoadW += effectiveRefW;

    if (saved.ratedPowerW === undefined) {
      unconfirmedCount += 1;
      unconfirmedRefSumW += app.referencePowerW * saved.quantity;
    }
  }

  const renderGrid = (entries: readonly CatalogueAppliance[]) => (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {entries.map((app) => {
        const saved = itemsById.get(app.id);
        const isSelected = Boolean(saved);
        const isEditing = editingId === app.id;
        const confirmedW = saved?.ratedPowerW;
        const isConfirmed = confirmedW !== undefined;
        const isCustom = isConfirmed && confirmedW !== app.referencePowerW;
        const displayW = isConfirmed ? confirmedW : app.referencePowerW;

        return (
          <div
            key={app.id}
            data-selected={isSelected}
            className={`group flex items-center justify-between gap-2 rounded-2xl border px-3.5 py-3 transition-colors ${
              isEditing
                ? "border-forecast bg-forecast/10"
                : isSelected
                  ? "border-glow/60 bg-glow/10"
                  : "border-hairline bg-background/55 hover:border-glow/35 hover:bg-surface/40"
            }`}
          >
            <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-3">
              <input
                type="checkbox"
                checked={isSelected}
                onChange={() => onToggleSelect(app.id)}
                className="peer sr-only"
              />
              <span
                aria-hidden="true"
                className={`flex size-5 shrink-0 items-center justify-center rounded-full border transition-colors peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-glow ${
                  isSelected
                    ? "border-glow bg-glow text-black"
                    : "border-control-border bg-background/80 text-transparent group-hover:border-glow/60"
                }`}
              >
                <Check className="size-3.5 stroke-[2.75]" />
              </span>

              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5">
                  <span className="text-sm font-medium leading-snug text-foreground">{app.name}</span>
                  {saved && saved.quantity > 1 && (
                    <span className="font-mono text-[11px] text-muted-foreground tabular-nums">×{saved.quantity}</span>
                  )}
                </div>
                <div className="mt-0.5 flex flex-wrap items-center gap-2 font-mono text-xs tabular-nums">
                  <span className={isSelected ? "font-semibold text-glow" : "text-glow/90"}>
                    {displayW.toLocaleString("en-US")} W
                  </span>
                  {isSelected && (
                    <span
                      className={`rounded-full px-1.5 py-0.5 font-sans text-[10px] font-medium ${
                        isConfirmed
                          ? "border border-glow/40 bg-glow/15 text-glow"
                          : "border border-signal/40 bg-signal/10 text-signal"
                      }`}
                    >
                      {isCustom ? "Custom" : isConfirmed ? "Confirmed" : "Ref. est."}
                    </span>
                  )}
                </div>
              </div>
            </label>

            {isSelected && (
              <button
                type="button"
                aria-label={`Edit ${app.name}`}
                onClick={() => onEditItem(app.id)}
                className="inline-flex min-h-[32px] shrink-0 items-center gap-1 rounded-lg border border-hairline bg-background/80 px-2 py-1 text-[11px] text-muted-foreground hover:border-glow/50 hover:text-foreground"
              >
                <SlidersHorizontal className="size-3" aria-hidden="true" />
                <span className="sr-only sm:not-sr-only">Edit</span>
              </button>
            )}
          </div>
        );
      })}
    </div>
  );

  return (
    <section aria-label="Select Your Home Appliances" className="glass-panel rounded-3xl p-5 sm:p-6 space-y-6">
      {/* Container Header & Bulk Actions */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <div className="flex size-10 shrink-0 items-center justify-center rounded-xl border border-glow/40 bg-glow/10 text-glow">
            <Home className="size-5" aria-hidden="true" />
          </div>
          <div className="space-y-0.5">
            <h2 className="text-lg font-semibold tracking-tight text-foreground">Select Your Home Appliances</h2>
            <p className="text-xs text-muted-foreground">Choose the appliances available in your home.</p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={selectedCount === APPLIANCE_CATALOGUE.length}
            onClick={onSelectAll}
            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl border border-hairline bg-surface/70 px-3 py-1.5 text-xs font-medium text-foreground hover:border-glow/40 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <CheckCheck className="size-3.5 text-glow" aria-hidden="true" />
            Select All
          </button>
          <button
            type="button"
            disabled={selectedCount === 0}
            onClick={onClearSelection}
            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl border border-hairline bg-surface/70 px-3 py-1.5 text-xs font-medium text-foreground hover:border-signal/50 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Trash2 className="size-3.5 text-muted-foreground" aria-hidden="true" />
            Clear Selection
          </button>
        </div>
      </div>

      {/* Top 3 Live Summary Tiles (Total / Selected / Reference load) */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-2xl border border-hairline bg-surface/55 px-4 py-3.5 space-y-1">
          <div className="text-xs text-muted-foreground">Total appliances</div>
          <div className="font-mono text-2xl font-semibold tabular-nums text-foreground">{APPLIANCE_CATALOGUE.length}</div>
        </div>
        <div className="rounded-2xl border border-hairline bg-surface/55 px-4 py-3.5 space-y-1">
          <div className="text-xs text-muted-foreground">Selected</div>
          <div className="font-mono text-2xl font-semibold tabular-nums text-glow">{selectedCount}</div>
        </div>
        <div className="rounded-2xl border border-hairline bg-surface/55 px-4 py-3.5 space-y-1">
          <div className="text-xs text-muted-foreground">Reference load</div>
          <div className="font-mono text-2xl font-semibold tabular-nums text-foreground">
            {referenceLoadW.toLocaleString("en-US")} W
          </div>
        </div>
      </div>

      {/* Reference-estimate honesty & explicit user confirmation gate */}
      {unconfirmedCount > 0 && (
        <div
          role="note"
          className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-signal/40 bg-signal/10 px-4 py-3 text-xs"
        >
          <div className="space-y-0.5">
            <p className="font-medium text-foreground">
              {unconfirmedCount} selected appliance{unconfirmedCount === 1 ? " has an unconfirmed reference wattage" : "s have unconfirmed reference wattages"} ({unconfirmedRefSumW.toLocaleString("en-US")} W total).
            </p>
            <p className="text-[11px] text-muted-foreground">
              Reference wattages are estimates, not measured telemetry. Confirm them or customize each appliance before applying to inventory calculations and the Virtual Smart Meter.
            </p>
          </div>
          <button
            type="button"
            onClick={onConfirmReferenceWattages}
            className="inline-flex min-h-[36px] shrink-0 items-center gap-1.5 rounded-xl bg-glow px-3.5 py-1.5 text-xs font-semibold text-black hover:opacity-95"
          >
            <Check className="size-3.5" aria-hidden="true" />
            Confirm Reference Wattages
          </button>
        </div>
      )}

      {/* Sections ordered cleanly: Basic (30) then Luxury (20), all visible without accordions or dropdowns */}
      {CATEGORY_ORDER.map((categoryKey) => {
        const isBasic = categoryKey === "basic";
        const sectionApps = isBasic ? basicApps : luxuryApps;
        const sectionSelected = isBasic ? basicSelectedCount : luxurySelectedCount;
        const Icon = isBasic ? Plug : Sparkles;

        return (
          <div
            key={categoryKey}
            data-testid={`category-section-${categoryKey}`}
            className="space-y-3 border-t border-hairline pt-5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="flex items-center gap-2 text-sm font-semibold text-foreground">
                <Icon className="size-4 text-glow" aria-hidden="true" />
                <span>
                  {isBasic ? "Basic Appliances" : "Luxury Appliances"} ({sectionApps.length})
                </span>
              </h3>
              <span className="font-mono text-xs text-muted-foreground tabular-nums">{sectionSelected} selected</span>
            </div>

            {renderGrid(sectionApps)}
          </div>
        );
      })}
    </section>
  );
}
