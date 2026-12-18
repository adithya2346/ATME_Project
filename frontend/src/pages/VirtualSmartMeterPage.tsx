import { useCallback, useEffect, useMemo, useState } from "react";
import { CheckSquare, ChevronDown, ChevronUp, Play, Radio, Square } from "lucide-react";
import { DeviceGrid } from "../features/myAppliances/components/DeviceControls";
import { CatalogueBrowser } from "../features/myAppliances/components/CatalogueBrowser";
import { ConfigurePanel } from "../features/myAppliances/components/ConfigurePanel";
import { ConfirmDialog } from "../features/myAppliances/components/ConfirmDialog";
import { MeterAnalytics } from "../components/MeterAnalytics";
import {
  confirmReferenceWattagesForItems,
  selectAllCatalogueItems,
  toggleCatalogueSelection,
} from "../features/myAppliances/selectionHelpers";
import type { MyApplianceInventoryItem } from "../features/myAppliances/types";
import "../meter.css";
import { useVirtualMeter } from "../context/VirtualMeterContext";

export default function VirtualSmartMeterPage({
  onManage,
}: {
  onManage?: () => void;
}) {
  const {
    runState,
    appliances,
    updateInventory,
    connectionStatus,
    transmissionIntervalSec,
    setTransmissionIntervalSec,
    startSimulation,
    stopSimulation,
    ensureStarted,
  } = useVirtualMeter();

  const [selectorOpen, setSelectorOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [confirmAction, setConfirmAction] = useState<"clear" | "confirm_refs" | null>(null);

  useEffect(() => {
    ensureStarted();
  }, [ensureStarted]);

  const items = useMemo(() => appliances.map((a) => a.inventory), [appliances]);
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
      updateInventory(next);
    },
    [items, editingId, updateInventory],
  );

  const handleSaveItem = useCallback(
    (updated: MyApplianceInventoryItem) => {
      updateInventory(
        items.map((it) =>
          it.catalogueId === updated.catalogueId
            ? { ...updated, displayName: it.displayName, limitW: it.limitW }
            : it,
        ),
      );
    },
    [items, updateInventory],
  );

  const handleRemoveItem = useCallback(
    (catalogueId: string) => {
      if (editingId === catalogueId) setEditingId(null);
      updateInventory(items.filter((it) => it.catalogueId !== catalogueId));
    },
    [items, editingId, updateInventory],
  );

  const isRunning = runState === "running";
  const configured = appliances.some((a) => a.nominalPowerW > 0);
  const unconfirmedSelectedCount = items.filter((it) => it.ratedPowerW === undefined).length;

  return (
    <div className="meter space-y-6">
      <header>
        <div>
          <h1>Virtual Smart Meter</h1>
          <span
            className="socket"
            data-connected={connectionStatus === "connected"}
            role="status"
          >
            <Radio size={16} /> WebSocket: {connectionStatus}
          </span>
        </div>
        <div className="meter-actions">
          <label>
            Send every{" "}
            <select
              aria-label="Transmission interval"
              value={transmissionIntervalSec}
              onChange={(e) =>
                setTransmissionIntervalSec(Number(e.target.value))
              }
            >
              {[1, 2, 5].map((n) => (
                <option key={n} value={n}>
                  {n}s
                </option>
              ))}
            </select>
          </label>
          <button
            className="action primary"
            disabled={isRunning || !configured}
            onClick={startSimulation}
          >
            <Play /> Start Simulation
          </button>
          <button
            className="action"
            disabled={!isRunning}
            onClick={stopSimulation}
          >
            <Square /> Stop Simulation
          </button>
        </div>
      </header>

      <MeterAnalytics />

      <section aria-label="Selected virtual appliances" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-foreground">
              Virtual appliances ({appliances.length} selected)
            </h2>
            <p className="text-xs text-muted-foreground">
              Toggle selected appliances ON or OFF to drive live wattage in the simulator.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {unconfirmedSelectedCount > 0 && (
              <button
                type="button"
                onClick={() => setConfirmAction("confirm_refs")}
                className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl bg-glow px-3 py-1.5 text-xs font-semibold text-black hover:opacity-95"
              >
                Confirm Reference Wattages ({unconfirmedSelectedCount})
              </button>
            )}
            <button
              type="button"
              aria-expanded={selectorOpen}
              onClick={() => setSelectorOpen((v) => !v)}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl border border-hairline bg-surface/70 px-3 py-1.5 text-xs font-medium text-foreground hover:border-glow/40"
            >
              <CheckSquare className="size-3.5 text-glow" aria-hidden="true" />
              <span>Select Appliances (50)</span>
              {selectorOpen ? <ChevronUp className="size-3.5" aria-hidden="true" /> : <ChevronDown className="size-3.5" aria-hidden="true" />}
            </button>
            {onManage && (
              <button type="button" className="action" onClick={onManage}>
                Manage appliances
              </button>
            )}
          </div>
        </div>

        {!configured && (
          <div className="device-empty">
            <h2>Set up your virtual load</h2>
            <p>
              Select appliances and confirm or customize their reference wattage to start readings.
            </p>
          </div>
        )}

        <DeviceGrid compact />
      </section>

      {selectorOpen && (
        <div className="space-y-4">
          <CatalogueBrowser
            itemsById={itemsById}
            editingId={editingId}
            onToggleSelect={handleToggleSelect}
            onSelectAll={() => updateInventory(selectAllCatalogueItems(items))}
            onClearSelection={() => setConfirmAction("clear")}
            onConfirmReferenceWattages={() => setConfirmAction("confirm_refs")}
            onEditItem={setEditingId}
          />
          <ConfigurePanel
            item={editingItem}
            onSave={handleSaveItem}
            onRemove={handleRemoveItem}
            onClose={() => setEditingId(null)}
          />
        </div>
      )}

      <ConfirmDialog
        open={confirmAction !== null}
        title={
          confirmAction === "confirm_refs"
            ? "Apply estimated reference wattages?"
            : "Clear all selected appliances?"
        }
        message={
          confirmAction === "confirm_refs"
            ? "Reference wattages are standard estimates, not measured telemetry. Confirm to apply them to Virtual Smart Meter switches."
            : "This will remove all selected appliances from your inventory and Virtual Smart Meter."
        }
        confirmLabel={confirmAction === "confirm_refs" ? "Confirm & Apply" : "Clear All"}
        onConfirm={() => {
          if (confirmAction === "confirm_refs") {
            updateInventory(confirmReferenceWattagesForItems(items));
          } else {
            setEditingId(null);
            updateInventory([]);
          }
          setConfirmAction(null);
        }}
        onCancel={() => setConfirmAction(null)}
      />
    </div>
  );
}
