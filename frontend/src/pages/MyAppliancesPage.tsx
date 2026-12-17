import { useEffect, useMemo, useState, type FormEvent } from "react";
import { House } from "lucide-react";
import {
  BASIC_COUNT,
  CATALOG,
  LUXURY_COUNT,
  ROOMS,
  TIER_LABELS,
  type CatalogAppliance,
  type Tier,
} from "../lib/applianceCatalog";
import {
  dailyEnergyKwh,
  energyByRoom,
  loadInventory,
  parseQuantityInput,
  parseRatedPowerInput,
  parseUsageHoursInput,
  saveInventory,
  totalDailyEnergyKwh,
  type InventoryItem,
} from "../lib/applianceInventory";

/** Kept for backwards compatibility with earlier importers of this page's type. */
export type InventoryAppliance = InventoryItem;

interface Draft {
  name: string;
  category: string;
  ratedPowerW: string;
  quantity: string;
  usageHours: string;
  notes: string;
}

const EMPTY_DRAFT: Draft = {
  name: "",
  category: "",
  ratedPowerW: "",
  quantity: "",
  usageHours: "",
  notes: "",
};

const NOT_PROVIDED = "Not provided";
/** Placeholder for the estimation columns, which are populated only when inputs are complete. */
const MISSING = "—";
const NOT_YET_ESTIMATED = "not yet estimated";

const FIELD_CLASS = "w-full rounded-xl border border-hairline bg-background px-3 py-2 text-sm";

function optionalText(value: string): string | null {
  const trimmed = value.trim();
  return trimmed === "" ? null : trimmed;
}

/** Existing recorded columns keep their original rendering: a blank value reads as missing. */
function display(value: string | number | null): string {
  if (value === null) return NOT_PROVIDED;
  return `${value}`;
}

function estimated(value: number | null): string {
  if (value === null) return MISSING;
  return `${value.toFixed(2)} kWh`;
}

/** Derive a collision-free id even when a previous inventory was restored from storage. */
function nextId(existing: InventoryItem[]): string {
  const highest = existing.reduce((max, item) => {
    const match = /^appliance-(\d+)$/.exec(item.id);
    return match ? Math.max(max, Number(match[1])) : max;
  }, 0);
  return `appliance-${highest + 1}`;
}

/**
 * Household appliance inventory backed by the specified 50-appliance catalogue.
 *
 * Intentionally takes no props: it is independent of the authenticated session, the selected
 * facility, BDG2 data, forecasts, model metrics, recommendations and the existing
 * "Circuit NILM" feature.
 *
 * Honesty contract:
 * - Values are user-entered. Nothing is measured, metered, verified or inferred.
 * - A field the user leaves blank stays missing. It is never recorded as 0.
 * - Estimated energy is computed only when every required input is present.
 * - If the browser refuses to store the inventory, that failure is shown rather than hidden.
 */
export default function MyAppliancesPage() {
  const [items, setItems] = useState<InventoryItem[]>(() => loadInventory());
  const [draft, setDraft] = useState<Draft>(EMPTY_DRAFT);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [saveFailed, setSaveFailed] = useState(false);

  const [query, setQuery] = useState("");
  const [roomFilter, setRoomFilter] = useState<string>("all");
  const [tierFilter, setTierFilter] = useState<string>("all");

  const isEditing = editingId !== null;

  // Persist on every change and report the real outcome, so a failed write is never
  // presented as a successful save.
  useEffect(() => {
    setSaveFailed(!saveInventory(items));
  }, [items]);

  const filteredCatalog = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return CATALOG.filter((entry) => {
      if (needle !== "" && !entry.name.toLowerCase().includes(needle)) return false;
      if (roomFilter !== "all" && entry.room !== roomFilter) return false;
      if (tierFilter !== "all" && entry.tier !== tierFilter) return false;
      return true;
    });
  }, [query, roomFilter, tierFilter]);

  const tierCounts = useMemo(
    () => ({
      basic: items.filter((item) => item.tier === "basic").length,
      luxury: items.filter((item) => item.tier === "luxury").length,
      unspecified: items.filter((item) => item.tier === null).length,
    }),
    [items],
  );

  const totalEnergy = totalDailyEnergyKwh(items);

  const roomSummary = useMemo(() => {
    return energyByRoom(items).map((room) => {
      const hasEstimate = items.some(
        (item) => (item.category ?? "Unassigned") === room.room && dailyEnergyKwh(item) !== null,
      );
      return { ...room, hasEstimate };
    });
  }, [items]);

  const resetForm = () => {
    setDraft(EMPTY_DRAFT);
    setEditingId(null);
    setFormError(null);
  };

  const addFromCatalog = (entry: CatalogAppliance) => {
    setItems((previous) => [
      ...previous,
      {
        id: nextId(previous),
        name: entry.name,
        category: entry.room,
        tier: entry.tier,
        catalog_id: entry.id,
        // Wattage and usage are deliberately null until the user enters them.
        rated_power_w: null,
        quantity: null,
        usage_hours: null,
        notes: null,
      },
    ]);
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    const quantity = parseQuantityInput(draft.quantity);
    const ratedPower = parseRatedPowerInput(draft.ratedPowerW);
    const usageHours = parseUsageHoursInput(draft.usageHours);

    if (Number.isNaN(quantity) || Number.isNaN(ratedPower) || Number.isNaN(usageHours)) {
      setFormError(
        "Please correct the highlighted numbers: quantity must be a whole number of 1 or more, rated power must not be negative, and daily usage hours must be greater than 0 and no more than 24.",
      );
      return;
    }

    const fields = {
      name: optionalText(draft.name),
      category: optionalText(draft.category),
      rated_power_w: ratedPower,
      quantity,
      usage_hours: usageHours,
      notes: optionalText(draft.notes),
    };

    if (editingId !== null) {
      setItems((previous) => previous.map((item) => (item.id === editingId ? { ...item, ...fields } : item)));
    } else {
      setItems((previous) => [...previous, { id: nextId(previous), tier: null, catalog_id: null, ...fields }]);
    }

    resetForm();
  };

  const startEditing = (item: InventoryItem) => {
    setFormError(null);
    setEditingId(item.id);
    setDraft({
      name: item.name ?? "",
      category: item.category ?? "",
      ratedPowerW: item.rated_power_w === null ? "" : String(item.rated_power_w),
      quantity: item.quantity === null ? "" : String(item.quantity),
      usageHours: item.usage_hours === null ? "" : String(item.usage_hours),
      notes: item.notes ?? "",
    });
  };

  const removeItem = (id: string) => {
    setItems((previous) => previous.filter((item) => item.id !== id));
    if (editingId === id) resetForm();
  };

  const tierLabel = (tier: Tier | null) => (tier === null ? MISSING : TIER_LABELS[tier]);

  return (
    <div className="space-y-6">
      <section className="glass-panel rounded-3xl p-5 space-y-3">
        <div className="flex items-center gap-2">
          <House className="size-4 text-glow" />
          <h2 className="text-base font-semibold">My Appliances</h2>
        </div>
        <p className="text-xs text-muted-foreground">
          A household appliance inventory that you maintain yourself. These are values you type in — they are not
          measured, metered, verified or inferred from any dataset.
        </p>
        <div className="rounded-2xl border border-hairline bg-card/60 p-3 text-xs text-muted-foreground space-y-1">
          <p>
            <strong className="text-foreground">Nothing here is derived from your facility.</strong> This list is
            independent of the selected building, BDG2 data, forecasts, model metrics, recommendations and the
            existing Circuit NILM feature. No device is connected, monitored or controlled.
          </p>
          <p>
            <strong className="text-foreground">Saved in this browser.</strong> Entries are kept in this browser's
            own local storage under a versioned key, so they survive navigating away, refreshing and reopening the
            browser. Nothing is sent to the backend. Clearing this site's browser data removes them.
          </p>
          <p>
            <strong className="text-foreground">Blank stays blank.</strong> Any field you leave empty is kept as
            missing and displayed as “{NOT_PROVIDED}”. It is never recorded as 0.
          </p>
          <p>
            <strong className="text-foreground">Estimates, not measurements.</strong> Daily energy is calculated from
            the numbers you enter, using rated power (W) × quantity × daily usage hours ÷ 1000. It is a user-input
            estimate, not metered consumption, and it feeds nothing else in the application.
          </p>
        </div>
        {saveFailed && (
          <p role="status" className="rounded-2xl border border-destructive/40 bg-destructive/10 p-3 text-xs">
            Your browser blocked local storage, so your latest changes were <strong>not saved</strong>. They remain
            visible on this page for now, but they will be lost when you leave or reload it.
          </p>
        )}
      </section>

      <section className="glass-panel rounded-3xl p-5 space-y-4">
        <div className="space-y-1">
          <h3 className="text-sm font-semibold">Appliance catalogue</h3>
          <p className="text-xs text-muted-foreground">
            {`${CATALOG.length} appliances (${TIER_LABELS.basic}: ${BASIC_COUNT}, ${TIER_LABELS.luxury}: ${LUXURY_COUNT}). `}
            Select only the appliances you actually have. Adding one records its name and room and leaves rated power,
            quantity and daily usage empty until you fill them in.
          </p>
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          <label className="text-xs text-muted-foreground">
            Search
            <input
              aria-label="Search appliances"
              className={`${FIELD_CLASS} mt-1`}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search by appliance name"
            />
          </label>

          <label className="text-xs text-muted-foreground">
            Room
            <select
              aria-label="Filter by room"
              className={`${FIELD_CLASS} mt-1`}
              value={roomFilter}
              onChange={(event) => setRoomFilter(event.target.value)}
            >
              <option value="all">All rooms</option>
              {ROOMS.map((room) => (
                <option key={room} value={room}>
                  {room}
                </option>
              ))}
            </select>
          </label>

          <label className="text-xs text-muted-foreground">
            Tier
            <select
              aria-label="Filter by tier"
              className={`${FIELD_CLASS} mt-1`}
              value={tierFilter}
              onChange={(event) => setTierFilter(event.target.value)}
            >
              <option value="all">All tiers</option>
              <option value="basic">{TIER_LABELS.basic}</option>
              <option value="luxury">{TIER_LABELS.luxury}</option>
            </select>
          </label>
        </div>

        <p className="text-xs text-muted-foreground">
          {`Showing ${filteredCatalog.length} of ${CATALOG.length} appliances.`}
        </p>

        {filteredCatalog.length === 0 ? (
          <p className="text-xs text-muted-foreground">No appliance matches the current search and filters.</p>
        ) : (
          <ul className="max-h-80 space-y-1 overflow-y-auto pr-1">
            {filteredCatalog.map((entry) => (
              <li
                key={entry.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-hairline bg-card/40 px-3 py-2"
              >
                <span className="text-sm">
                  {entry.name}
                  <span className="ml-2 text-xs text-muted-foreground">
                    {`${entry.room} · ${TIER_LABELS[entry.tier]}`}
                  </span>
                </span>
                <button
                  type="button"
                  aria-label={`Add ${entry.name} to inventory`}
                  onClick={() => addFromCatalog(entry)}
                  className="rounded-xl border border-hairline px-2.5 py-1 text-xs hover:border-glow/40"
                >
                  Add
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="glass-panel rounded-3xl p-5 space-y-4">
        <h3 className="text-sm font-semibold">{isEditing ? "Edit appliance" : "Add an appliance"}</h3>

        <form className="grid gap-3 sm:grid-cols-2" onSubmit={handleSubmit}>
          <label className="text-xs text-muted-foreground">
            Name
            <input
              aria-label="Appliance name"
              className={`${FIELD_CLASS} mt-1`}
              value={draft.name}
              onChange={(event) => setDraft({ ...draft, name: event.target.value })}
            />
          </label>

          <label className="text-xs text-muted-foreground">
            Category
            <input
              aria-label="Appliance category"
              className={`${FIELD_CLASS} mt-1`}
              value={draft.category}
              onChange={(event) => setDraft({ ...draft, category: event.target.value })}
            />
          </label>

          <label className="text-xs text-muted-foreground">
            Rated power (W)
            <input
              aria-label="Rated power in watts"
              type="number"
              min="0"
              className={`${FIELD_CLASS} mt-1`}
              value={draft.ratedPowerW}
              onChange={(event) => setDraft({ ...draft, ratedPowerW: event.target.value })}
            />
          </label>

          <label className="text-xs text-muted-foreground">
            Quantity
            <input
              aria-label="Quantity"
              type="number"
              min="1"
              step="1"
              className={`${FIELD_CLASS} mt-1`}
              value={draft.quantity}
              onChange={(event) => setDraft({ ...draft, quantity: event.target.value })}
            />
          </label>

          <label className="text-xs text-muted-foreground">
            Daily usage hours
            <input
              aria-label="Daily usage hours"
              type="number"
              min="0"
              max="24"
              step="0.25"
              className={`${FIELD_CLASS} mt-1`}
              value={draft.usageHours}
              onChange={(event) => setDraft({ ...draft, usageHours: event.target.value })}
            />
          </label>

          <label className="text-xs text-muted-foreground">
            Notes
            <textarea
              aria-label="Notes"
              rows={2}
              className={`${FIELD_CLASS} mt-1`}
              value={draft.notes}
              onChange={(event) => setDraft({ ...draft, notes: event.target.value })}
            />
          </label>

          {formError !== null && (
            <p role="alert" className="text-xs text-destructive sm:col-span-2">
              {formError}
            </p>
          )}

          <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
            <button
              type="submit"
              className="rounded-xl bg-glow px-3.5 py-2 text-xs font-semibold text-black hover:opacity-90"
            >
              {isEditing ? "Save changes" : "Add appliance"}
            </button>
            {isEditing && (
              <button
                type="button"
                onClick={resetForm}
                className="rounded-xl border border-hairline px-3.5 py-2 text-xs hover:border-glow/40"
              >
                Cancel
              </button>
            )}
          </div>
        </form>
      </section>

      <section className="glass-panel rounded-3xl p-5 space-y-3">
        <h3 className="text-sm font-semibold">Inventory ({items.length})</h3>

        {items.length === 0 ? (
          <p className="text-xs text-muted-foreground">
            No appliances yet. This inventory starts empty and is never pre-filled with assumed equipment.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <caption className="sr-only">Household appliance inventory entries</caption>
              <thead>
                <tr className="text-xs text-muted-foreground">
                  <th scope="col" className="py-2 pr-3 font-medium">Name</th>
                  <th scope="col" className="py-2 pr-3 font-medium">Category</th>
                  <th scope="col" className="py-2 pr-3 font-medium">Tier</th>
                  <th scope="col" className="py-2 pr-3 font-medium">Rated power (W)</th>
                  <th scope="col" className="py-2 pr-3 font-medium">Quantity</th>
                  <th scope="col" className="py-2 pr-3 font-medium">Usage (h/day)</th>
                  <th scope="col" className="py-2 pr-3 font-medium">Est. daily kWh</th>
                  <th scope="col" className="py-2 pr-3 font-medium">Notes</th>
                  <th scope="col" className="py-2 font-medium">Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.id} className="border-t border-hairline align-top">
                    <td className="py-2 pr-3">{display(item.name)}</td>
                    <td className="py-2 pr-3">{display(item.category)}</td>
                    <td className="py-2 pr-3">{tierLabel(item.tier)}</td>
                    <td className="py-2 pr-3">{display(item.rated_power_w)}</td>
                    <td className="py-2 pr-3">{display(item.quantity)}</td>
                    <td className="py-2 pr-3">{item.usage_hours === null ? MISSING : display(item.usage_hours)}</td>
                    <td className="py-2 pr-3">{estimated(dailyEnergyKwh(item))}</td>
                    <td className="py-2 pr-3 text-muted-foreground">{display(item.notes)}</td>
                    <td className="py-2">
                      <div className="flex gap-2 text-xs">
                        <button
                          type="button"
                          aria-label={`Edit ${item.name ?? "appliance"}`}
                          onClick={() => startEditing(item)}
                          className="rounded-xl border border-hairline px-2.5 py-1 hover:border-glow/40"
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          aria-label={`Remove ${item.name ?? "appliance"}`}
                          onClick={() => removeItem(item.id)}
                          className="rounded-xl border border-hairline px-2.5 py-1 hover:border-destructive/40"
                        >
                          Remove
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <p className="text-xs text-muted-foreground">
          “{MISSING}” means a value you have not provided yet. Values above are entered by you and are not measured
          data. This inventory does not feed forecasts, savings estimates or NILM disaggregation.
        </p>
      </section>

      <section className="glass-panel rounded-3xl p-5 space-y-3">
        <h3 className="text-sm font-semibold">Inventory summary</h3>

        {items.length === 0 ? (
          <p className="text-xs text-muted-foreground">Nothing to summarise until you add appliances.</p>
        ) : (
          <>
            <ul className="space-y-1 text-xs text-muted-foreground">
              <li>{`Appliances recorded: ${items.length}`}</li>
              <li>{`${TIER_LABELS.basic}: ${tierCounts.basic} · ${TIER_LABELS.luxury}: ${tierCounts.luxury} · Not specified: ${tierCounts.unspecified}`}</li>
              <li>
                {`Total estimated daily energy: ${totalEnergy === null ? NOT_YET_ESTIMATED : estimated(totalEnergy)}`}
              </li>
            </ul>

            <h4 className="text-xs font-semibold">Room-wise distribution</h4>
            <ul className="space-y-1 text-xs text-muted-foreground">
              {roomSummary.map((room) => (
                <li key={room.room}>
                  {`${room.room} · ${room.count} ${room.count === 1 ? "appliance" : "appliances"} · ${
                    room.hasEstimate ? estimated(room.kwh) : NOT_YET_ESTIMATED
                  }`}
                </li>
              ))}
            </ul>

            <p className="text-xs text-muted-foreground">
              Totals are estimates derived from the values you entered, not measured consumption. Rows shown as “
              {NOT_YET_ESTIMATED}” are waiting for a rated power, quantity and daily usage entry.
            </p>
          </>
        )}
      </section>
    </div>
  );
}
