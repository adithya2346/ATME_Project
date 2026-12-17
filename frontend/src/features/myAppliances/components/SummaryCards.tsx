import { RotateCcw, Trash2 } from "lucide-react";
import { KpiCard } from "../../../components/ui/Primitives";

export function SummaryCards({
  totalCatalogue,
  basicCatalogue,
  luxuryCatalogue,
  selectedCount,
  totalQuantity,
  savedAt,
  storageAvailable,
  onClearAll,
  onReset,
}: {
  totalCatalogue: number;
  basicCatalogue: number;
  luxuryCatalogue: number;
  selectedCount: number;
  totalQuantity: number;
  savedAt: string | null;
  storageAvailable: boolean;
  onClearAll: () => void;
  onReset: () => void;
}) {
  return (
    <section aria-label="Household appliance summary" className="space-y-3">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <KpiCard label="Total Catalogue Appliances" value={String(totalCatalogue)} subtext="Standard reference list" />
        <KpiCard label="Basic Category" value={String(basicCatalogue)} subtext="Essential household items" />
        <KpiCard label="Luxury Category" value={String(luxuryCatalogue)} subtext="Comfort & smart home" />
        <KpiCard
          label="Selected in My Home"
          value={String(selectedCount)}
          tone="glow"
          subtext={totalQuantity === selectedCount ? "Unique types selected" : `${totalQuantity} total units across types`}
        />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-hairline bg-card/60 px-4 py-3 text-xs">
        <div className="space-y-0.5">
          <p className="font-medium text-foreground">
            Saved in this browser only — not synced to any account or cloud.
          </p>
          <p className="text-[11px] text-muted-foreground">
            {storageAvailable
              ? savedAt
                ? `Scoped to your current signed-in user in this browser · Last saved at ${new Date(savedAt).toLocaleString()}`
                : "Scoped to your current signed-in user in this browser · Auto-saves cleanly."
              : "Browser storage is unavailable; keeping changes in memory for this session."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={selectedCount === 0}
            onClick={onClearAll}
            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl border border-hairline bg-surface/60 px-3 py-1.5 text-xs font-medium text-foreground hover:border-signal/50 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Trash2 className="size-3.5" aria-hidden="true" />
            Clear all
          </button>
          <button
            type="button"
            onClick={onReset}
            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl border border-hairline bg-surface/60 px-3 py-1.5 text-xs font-medium text-muted-foreground hover:border-glow/40 hover:text-foreground"
          >
            <RotateCcw className="size-3.5" aria-hidden="true" />
            Reset
          </button>
        </div>
      </div>
    </section>
  );
}
