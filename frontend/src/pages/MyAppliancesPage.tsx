import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle } from "lucide-react";
import { PageHeader } from "../components/ui/Primitives";
import { CATALOGUE_BY_ID, getCatalogueCounts } from "../features/myAppliances/catalogue";
import { CatalogueBrowser } from "../features/myAppliances/components/CatalogueBrowser";
import { ConfigurePanel } from "../features/myAppliances/components/ConfigurePanel";
import { ConfirmDialog } from "../features/myAppliances/components/ConfirmDialog";
import { InventorySummarySection } from "../features/myAppliances/components/InventorySummarySection";
import { SummaryCards } from "../features/myAppliances/components/SummaryCards";
import {
  clearMyAppliancesStorage,
  loadMyAppliancesFromStorage,
  saveMyAppliancesToStorage,
} from "../features/myAppliances/storage";
import type { MyApplianceInventoryItem } from "../features/myAppliances/types";

export interface MyAppliancesPageProps {
  /** Stable per-account storage scope (org_id:user_id), preventing shared-browser cross-account exposure. */
  accountScope?: string;
}

export default function MyAppliancesPage({ accountScope }: MyAppliancesPageProps) {
  const [restoring, setRestoring] = useState(true);
  const [items, setItems] = useState<MyApplianceInventoryItem[]>([]);
  const [savedAt, setSavedAt] = useState<string | null>(null);
  const [storageAvailable, setStorageAvailable] = useState(true);
  const [storageNotice, setStorageNotice] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [confirmAction, setConfirmAction] = useState<"clear" | "reset" | null>(null);

  const configAnchorRef = useRef<HTMLDivElement | null>(null);
  const counts = useMemo(() => getCatalogueCounts(), []);

  useEffect(() => {
    setRestoring(true);
    setEditingId(null);
    const loaded = loadMyAppliancesFromStorage(accountScope);
    setItems(loaded.items);
    setSavedAt(loaded.savedAt);
    setStorageAvailable(loaded.storageAvailable);
    setStorageNotice(loaded.notice);
    setRestoring(false);
  }, [accountScope]);

  const persistNext = useCallback(
    (nextItems: MyApplianceInventoryItem[]) => {
      setItems(nextItems);
      const saved = saveMyAppliancesToStorage(nextItems, accountScope);
      setStorageAvailable(saved.storageAvailable);
      setSavedAt(saved.savedAt);
      if (saved.notice) {
        setStorageNotice(saved.notice);
      }
    },
    [accountScope]
  );

  const itemsById = useMemo(
    () => new Map(items.map((item) => [item.catalogueId, item])),
    [items]
  );

  const editingItem = editingId ? itemsById.get(editingId) ?? null : null;

  const handleToggleSelect = useCallback(
    (catalogueId: string) => {
      const meta = CATALOGUE_BY_ID.get(catalogueId);
      if (!meta) return;
      const exists = items.some((it) => it.catalogueId === catalogueId);
      if (exists) {
        const next = items.filter((it) => it.catalogueId !== catalogueId);
        if (editingId === catalogueId) setEditingId(null);
        persistNext(next);
      } else {
        const created: MyApplianceInventoryItem = {
          catalogueId,
          quantity: 1,
          roomId: meta.defaultRoomId,
        };
        persistNext([...items, created]);
      }
    },
    [items, editingId, persistNext]
  );

  const handleSaveItem = useCallback(
    (updated: MyApplianceInventoryItem) => {
      const next = items.map((it) => (it.catalogueId === updated.catalogueId ? updated : it));
      persistNext(next);
    },
    [items, persistNext]
  );

  const handleRemoveItem = useCallback(
    (catalogueId: string) => {
      if (editingId === catalogueId) setEditingId(null);
      persistNext(items.filter((it) => it.catalogueId !== catalogueId));
    },
    [items, editingId, persistNext]
  );

  const handleEditItem = useCallback((catalogueId: string) => {
    setEditingId(catalogueId);
    configAnchorRef.current?.scrollIntoView?.({ behavior: "smooth", block: "nearest" });
  }, []);

  const handleJumpToSummary = useCallback(() => {
    document.getElementById("my-home-inventory-summary")?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }, []);

  const handleConfirmClearOrReset = useCallback(() => {
    if (confirmAction === "clear") {
      setEditingId(null);
      persistNext([]);
      setStorageNotice("Cleared all selected appliances from your home inventory.");
    } else if (confirmAction === "reset") {
      setEditingId(null);
      setItems([]);
      const res = clearMyAppliancesStorage(accountScope);
      setStorageAvailable(res.storageAvailable);
      setSavedAt(null);
      setStorageNotice(res.notice ?? "Browser-saved inventory has been reset.");
    }
    setConfirmAction(null);
  }, [accountScope, confirmAction, persistNext]);

  const totalQuantity = useMemo(
    () => items.reduce((sum, item) => sum + item.quantity, 0),
    [items]
  );

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="HOUSEHOLD INVENTORY"
        title="My Appliances"
        subtitle="Build my own household appliance inventory by room with optional wattage and daily usage estimates. Completely separate from facility meter NILM circuit disaggregation, forecasts, and billing."
      />

      {restoring && (
        <div role="status" className="rounded-xl border border-hairline bg-card/70 px-4 py-2.5 text-xs text-muted-foreground">
          Restoring saved household appliance inventory…
        </div>
      )}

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
            onClick={() => setStorageNotice(null)}
            className="rounded-lg border border-amber/40 px-2.5 py-1 text-[11px] font-medium hover:bg-amber/10"
          >
            Dismiss
          </button>
        </div>
      )}

      <SummaryCards
        totalCatalogue={counts.total}
        basicCatalogue={counts.basic}
        luxuryCatalogue={counts.luxury}
        selectedCount={items.length}
        totalQuantity={totalQuantity}
        savedAt={savedAt}
        storageAvailable={storageAvailable}
        onClearAll={() => setConfirmAction("clear")}
        onReset={() => setConfirmAction("reset")}
      />

      <div ref={configAnchorRef}>
        <ConfigurePanel
          item={editingItem}
          onSave={handleSaveItem}
          onRemove={handleRemoveItem}
          onClose={() => setEditingId(null)}
        />
      </div>

      <CatalogueBrowser
        itemsById={itemsById}
        editingId={editingId}
        onToggleSelect={handleToggleSelect}
        onEditItem={handleEditItem}
        onJumpToSummary={handleJumpToSummary}
      />

      <InventorySummarySection
        items={items}
        onEditItem={handleEditItem}
        onRemoveItem={handleRemoveItem}
      />

      <ConfirmDialog
        open={confirmAction !== null}
        title={confirmAction === "reset" ? "Reset saved appliance inventory?" : "Clear all selected appliances?"}
        message={
          confirmAction === "reset"
            ? "This will erase your saved appliance inventory and remove its data from this browser's local storage."
            : "This will remove all selected appliances from your current home inventory list. You can re-select them at any time."
        }
        confirmLabel={confirmAction === "reset" ? "Reset Inventory" : "Clear All"}
        onConfirm={handleConfirmClearOrReset}
        onCancel={() => setConfirmAction(null)}
      />
    </div>
  );
}
