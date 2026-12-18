import { useCallback, useMemo, useRef, useState } from "react";
import { AlertCircle, RotateCcw } from "lucide-react";
import { PageHeader } from "../components/ui/Primitives";
import { DeviceControls } from "../features/myAppliances/components/DeviceControls";
import { useVirtualMeter } from "../context/VirtualMeterContext";
import { CatalogueBrowser } from "../features/myAppliances/components/CatalogueBrowser";
import { ConfigurePanel } from "../features/myAppliances/components/ConfigurePanel";
import { ConfirmDialog } from "../features/myAppliances/components/ConfirmDialog";
import { InventorySummarySection } from "../features/myAppliances/components/InventorySummarySection";
import {
  confirmReferenceWattagesForItems,
  selectAllCatalogueItems,
  toggleCatalogueSelection,
} from "../features/myAppliances/selectionHelpers";
import type { MyApplianceInventoryItem } from "../features/myAppliances/types";

export default function MyAppliancesPage({
  openMeter,
}: {
  openMeter?: () => void;
}) {
  const {
    appliances,
    storage,
    updateInventory: persistNext,
    dismissStorageNotice,
  } = useVirtualMeter();
  const items = useMemo(() => appliances.map((a) => a.inventory), [appliances]);
  const { savedAt, storageAvailable, notice: storageNotice } = storage;
  const [editingId, setEditingId] = useState<string | null>(null);
  const [confirmAction, setConfirmAction] = useState<"clear" | "reset" | "confirm_refs" | null>(
    null,
  );

  const configAnchorRef = useRef<HTMLDivElement | null>(null);
  const itemsById = useMemo(
    () => new Map(items.map((item) => [item.catalogueId, item])),
    [items],
  );
  const editingItem = editingId ? (itemsById.get(editingId) ?? null) : null;

  const handleToggleSelect = useCallback(
    (catalogueId: string) => {
      const next = toggleCatalogueSelection(items, catalogueId);
      if (editingId === catalogueId && next.length < items.length) {
        setEditingId(null);
      }
      persistNext(next);
    },
    [items, editingId, persistNext],
  );

  const handleSelectAll = useCallback(() => {
    persistNext(selectAllCatalogueItems(items));
  }, [items, persistNext]);

  const handleSaveItem = useCallback(
    (updated: MyApplianceInventoryItem) => {
      const next = items.map((it) =>
        it.catalogueId === updated.catalogueId
          ? { ...updated, displayName: it.displayName, limitW: it.limitW }
          : it,
      );
      persistNext(next);
    },
    [items, persistNext],
  );

  const handleRemoveItem = useCallback(
    (catalogueId: string) => {
      if (editingId === catalogueId) setEditingId(null);
      persistNext(items.filter((it) => it.catalogueId !== catalogueId));
    },
    [items, editingId, persistNext],
  );

  const handleEditItem = useCallback((catalogueId: string) => {
    setEditingId(catalogueId);
    configAnchorRef.current?.scrollIntoView?.({
      behavior: "smooth",
      block: "nearest",
    });
  }, []);

  const handleConfirmDialog = useCallback(() => {
    if (confirmAction === "confirm_refs") {
      persistNext(confirmReferenceWattagesForItems(items));
      setConfirmAction(null);
      return;
    }
    setEditingId(null);
    persistNext([], confirmAction === "reset");
    setConfirmAction(null);
  }, [confirmAction, items, persistNext]);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="HOME INVENTORY"
        title="My Appliances"
        subtitle="Select your household appliances, customize or confirm estimated reference wattages, and share them with Virtual Smart Meter."
        actions={
          <button
            type="button"
            onClick={() => setConfirmAction("reset")}
            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl border border-hairline bg-surface/60 px-3 py-1.5 text-xs font-medium text-muted-foreground hover:border-glow/40 hover:text-foreground"
          >
            <RotateCcw className="size-3.5" aria-hidden="true" />
            Reset Browser Data
          </button>
        }
      />

      {storageNotice && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber/40 bg-amber/10 px-4 py-2.5 text-xs text-amber"
        >
          <span className="flex items-center gap-2">
            <AlertCircle className="size-4 shrink-0" aria-hidden="true" />
            <span>{storageNotice}</span>
          </span>
          <button
            type="button"
            onClick={dismissStorageNotice}
            className="rounded-lg border border-amber/40 px-2.5 py-1 text-[11px] font-medium hover:bg-amber/10"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Primary Multi-Column Checkbox Grid (all 50 appliances immediately visible on scroll) */}
      <CatalogueBrowser
        itemsById={itemsById}
        editingId={editingId}
        onToggleSelect={handleToggleSelect}
        onSelectAll={handleSelectAll}
        onClearSelection={() => setConfirmAction("clear")}
        onConfirmReferenceWattages={() => setConfirmAction("confirm_refs")}
        onEditItem={handleEditItem}
      />

      <div ref={configAnchorRef}>
        <ConfigurePanel
          item={editingItem}
          onSave={handleSaveItem}
          onRemove={handleRemoveItem}
          onClose={() => setEditingId(null)}
        />
      </div>

      {/* Browser persistence & privacy disclosure */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-hairline bg-card/60 px-4 py-3 text-xs">
        <p className="font-medium text-foreground">
          Saved in this browser only — not synced to any account or cloud.
        </p>
        <p className="text-[11px] text-muted-foreground">
          {storageAvailable
            ? savedAt
              ? `Scoped to your signed-in account · Last saved at ${new Date(savedAt).toLocaleString()}`
              : "Scoped to your signed-in account · Auto-saves cleanly."
            : "Browser storage unavailable; changes kept in session memory."}
        </p>
      </div>

      {/* Shared Virtual Meter switches & controls for confirmed appliances */}
      <DeviceControls embedded onManage={openMeter} />

      <InventorySummarySection
        items={items}
        onEditItem={handleEditItem}
        onRemoveItem={handleRemoveItem}
      />

      <ConfirmDialog
        open={confirmAction !== null}
        title={
          confirmAction === "confirm_refs"
            ? "Apply estimated reference wattages?"
            : confirmAction === "reset"
              ? "Reset saved appliance inventory?"
              : "Clear all selected appliances?"
        }
        message={
          confirmAction === "confirm_refs"
            ? "Reference wattages are standard household estimates, not measured telemetry from your home. Confirm to apply these reference wattages to your inventory calculations and Virtual Smart Meter."
            : confirmAction === "reset"
              ? "This will erase your saved appliance inventory and remove its data from this browser's local storage."
              : "This will remove all selected appliances from your current home inventory list. You can re-select them at any time."
        }
        confirmLabel={
          confirmAction === "confirm_refs"
            ? "Confirm & Apply"
            : confirmAction === "reset"
              ? "Reset Inventory"
              : "Clear All"
        }
        onConfirm={handleConfirmDialog}
        onCancel={() => setConfirmAction(null)}
      />
    </div>
  );
}
