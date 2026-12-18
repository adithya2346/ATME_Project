import { useEffect, useRef, useState } from "react";
import {
  Pencil,
  Plus,
  Trash2,
  X,
  Power,
  PlugZap,
  TriangleAlert,
} from "lucide-react";
import { useVirtualMeter } from "../../../context/VirtualMeterContext";
import { CATALOGUE_BY_ID, ROOMS, ROOM_LABEL_BY_ID } from "../catalogue";
import { validateDraftInputs, isValidRatedPowerW } from "../validation";
import type { MyApplianceInventoryItem, RoomId } from "../types";
import { ApplianceIcon } from "./ApplianceIcon";
import { ConfirmDialog } from "./ConfirmDialog";
import "./devices.css";

const quickIds = [
  "basic-ceiling-fan",
  "led-light",
  "basic-television",
  "basic-refrigerator",
  "basic-washing-machine",
  "luxury-air-conditioner",
  "basic-electric-water-heater-geyser",
  "basic-desktop-computer",
  "luxury-microwave-oven",
  "other",
];
const options = [
  ...quickIds,
  ...Array.from(CATALOGUE_BY_ID.keys()).filter((id) => !quickIds.includes(id)),
];
const labels: Record<string, string> = {
  "basic-television": "TV",
  "luxury-air-conditioner": "AC",
  "basic-electric-water-heater-geyser": "Water Heater",
  "basic-desktop-computer": "Computer",
  "luxury-microwave-oven": "Microwave",
};

function Editor({
  item,
  close,
}: {
  item?: MyApplianceInventoryItem;
  close: () => void;
}) {
  const { appliances, updateInventory } = useVirtualMeter();
  const available = options.filter(
    (id) => !appliances.some((a) => a.appliance_id === id),
  );
  const [id, setId] = useState(item?.catalogueId ?? available[0]);
  const meta = CATALOGUE_BY_ID.get(id)!;
  const [room, setRoom] = useState(item?.roomId ?? meta.defaultRoomId);
  const [error, setError] = useState("");
  const modal = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    modal.current?.showModal();
  }, []);
  return (
    <dialog
      className="device-dialog"
      ref={modal}
      aria-labelledby="device-title"
      onCancel={close}
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const fields = new FormData(e.currentTarget);
          const read = (key: string) => String(fields.get(key) ?? "").trim();
          const displayName = read("name");
          if (!displayName) return setError("Enter an appliance name.");
          if (
            appliances.some(
              (a) =>
                a.appliance_id !== id &&
                a.name.toLowerCase() === displayName.toLowerCase(),
            )
          )
            return setError("Choose a different appliance name.");
          const { parsed, errors } = validateDraftInputs(id, {
            roomId: room,
            quantityText: read("quantity"),
            ratedPowerText: read("watts"),
            dailyUsageHoursText: read("hours"),
          });
          if (!parsed?.ratedPowerW)
            return setError(
              Object.values(errors)[0] ?? "Enter a positive power rating.",
            );
          if (parsed.ratedPowerW * parsed.quantity > 100000)
            return setError("Group rating cannot exceed 100,000 W.");
          const limitW = read("limit") ? Number(read("limit")) : undefined;
          if (limitW !== undefined && !isValidRatedPowerW(limitW))
            return setError("Enter a limit from 1 to 100,000 W.");
          const updated = { ...parsed, displayName, limitW };
          const list = appliances.map((a) => a.inventory);
          updateInventory(
            item
              ? list.map((a) => (a.catalogueId === id ? updated : a))
              : [...list, updated],
          );
          close();
        }}
      >
        <header>
          <h2 id="device-title">{item ? "Edit appliance" : "Add appliance"}</h2>
          <button type="button" aria-label="Close editor" onClick={close}>
            <X />
          </button>
        </header>
        <label>
          Appliance type
          <select
            value={id}
            disabled={!!item}
            onChange={(e) => {
              setId(e.target.value);
              setRoom(CATALOGUE_BY_ID.get(e.target.value)!.defaultRoomId);
              setError("");
            }}
          >
            {(item ? [id] : available).map((key) => (
              <option key={key} value={key}>
                {labels[key] ?? CATALOGUE_BY_ID.get(key)!.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Name
          <input
            key={id}
            name="name"
            maxLength={60}
            required
            defaultValue={item?.displayName ?? meta.name}
          />
        </label>
        <label>
          Room
          <select
            value={room}
            onChange={(e) => setRoom(e.target.value as RoomId)}
          >
            {ROOMS.map((r) => (
              <option value={r.id} key={r.id}>
                {r.label}
              </option>
            ))}
          </select>
        </label>
        <div className="device-fields">
          <label>
            Rated watts each
            <input
              name="watts"
              required
              type="number"
              min="1"
              max="100000"
              step="any"
              defaultValue={item?.ratedPowerW}
            />
          </label>
          <label>
            Limit each (W)
            <input
              name="limit"
              type="number"
              min="1"
              max="100000"
              step="any"
              placeholder="Optional"
              defaultValue={item?.limitW}
            />
          </label>
          <label>
            Quantity
            <input
              name="quantity"
              required
              type="number"
              min="1"
              max="99"
              defaultValue={item?.quantity ?? 1}
            />
          </label>
          <label>
            Hours per day
            <input
              name="hours"
              type="number"
              min="0"
              max="24"
              step="any"
              placeholder="Optional"
              defaultValue={item?.dailyUsageHours}
            />
          </label>
        </div>
        <p>
          Units of one type switch together. Limits warn you and never shut off
          devices.
        </p>
        {error && <p role="alert">{error}</p>}
        <button className="action primary" type="submit">
          {item ? "Save changes" : "Save appliance"}
        </button>
      </form>
    </dialog>
  );
}

export function DeviceControls({
  onManage,
  embedded = false,
}: {
  onManage?: () => void;
  embedded?: boolean;
}) {
  const { appliances, activeCount, totalPowerW, updateInventory, runState } =
    useVirtualMeter();
  const [editing, setEditing] = useState<string | null>(null);
  const [remove, setRemove] = useState<string | null>(null);
  const [filter, setFilter] = useState("All");
  const target = appliances.find((a) => a.appliance_id === remove);
  const shown = appliances.filter(
    (a) => filter === "All" || a.status === filter.toUpperCase(),
  );
  return (
    <section className="devices" aria-label="Virtual appliance controls">
      <header>
        <div>
          {embedded ? (
            <h2 className="text-base font-semibold text-foreground">Virtual appliance switches &amp; live load</h2>
          ) : (
            <h1>My Appliances</h1>
          )}
          <p>These switches control virtual appliances only.</p>
        </div>
        <button
          className="primary action"
          disabled={appliances.length === options.length}
          onClick={() => setEditing("new")}
        >
          <Plus /> Add appliance
        </button>
      </header>
      <div className="load-band">
        <div>
          <span>
            <PlugZap /> Virtual load
          </span>
          <strong>
            {totalPowerW.toLocaleString()} <small>W</small>
          </strong>
        </div>
        <div>
          <span>Active groups</span>
          <strong>
            {activeCount} <small>/ {appliances.length}</small>
          </strong>
        </div>
        <div>
          <span>Simulation</span>
          <b>{runState}</b>
          {onManage && <button onClick={onManage}>Open meter →</button>}
        </div>
      </div>
      {totalPowerW > 90000 && (
        <p role="alert">
          High virtual load. Readings outside the meter range of 100,000 W or
          500 A cannot be sent.
        </p>
      )}
      {appliances.length > 0 && (
        <div className="device-filter" aria-label="Filter appliances">
          {["All", "On", "Off"].map((f) => (
            <button
              key={f}
              aria-pressed={filter === f}
              onClick={() => setFilter(f)}
            >
              {f}
            </button>
          ))}
        </div>
      )}
      {!shown.length && (
        <div className="device-empty">
          <Power />
          <h2>
            {appliances.length ? "No matches" : "Add your first appliance"}
          </h2>
          <p>
            {appliances.length
              ? "Choose another filter to see your devices."
              : "Use the wattage on its label to see how it changes your virtual load."}
          </p>
        </div>
      )}
      <DeviceGrid
        ids={new Set(shown.map((a) => a.appliance_id))}
        edit={setEditing}
        remove={setRemove}
      />
      {editing && (
        <Editor
          item={appliances.find((a) => a.appliance_id === editing)?.inventory}
          close={() => {
            setEditing(null);
            setFilter("All");
          }}
        />
      )}
      <ConfirmDialog
        open={!!target}
        title={"Remove " + target?.name + "?"}
        message="This removes the group from your saved inventory and the virtual meter."
        confirmLabel="Remove"
        onConfirm={() => {
          updateInventory(
            appliances
              .filter((a) => a.appliance_id !== remove)
              .map((a) => a.inventory),
          );
          setRemove(null);
          setFilter("All");
        }}
        onCancel={() => setRemove(null)}
      />
    </section>
  );
}

export function DeviceGrid({
  ids,
  edit,
  remove,
  compact = false,
}: {
  ids?: Set<string>;
  edit?: (id: string) => void;
  remove?: (id: string) => void;
  compact?: boolean;
}) {
  const { appliances, toggleAppliance } = useVirtualMeter();
  return (
    <div className={compact ? "grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3" : "device-grid"}>
      {appliances
        .filter((a) => !ids || ids.has(a.appliance_id))
        .map((a) => {
          const item = a.inventory,
            id = a.appliance_id;
          const on = a.status === "ON";
          const limit = item.limitW && item.limitW * item.quantity;
          const over = limit !== undefined && a.currentPowerW > limit;
          return (
            <article
              className={
                compact
                  ? `rounded-2xl border p-3.5 transition-colors ${
                      on ? "border-glow/60 bg-glow/10" : "border-hairline bg-card/85"
                    }`
                  : "device"
              }
              key={id}
              data-on={on}
              aria-label={a.name}
            >
              {compact ? (
                <div className="space-y-2.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2.5">
                      <div className="flex size-8 shrink-0 items-center justify-center rounded-xl bg-surface text-glow">
                        <ApplianceIcon
                          iconKey={CATALOGUE_BY_ID.get(id)!.iconKey}
                          className="size-4"
                        />
                      </div>
                      <div className="min-w-0">
                        <h3 className="truncate text-sm font-medium text-foreground">
                          {a.name}
                          {item.quantity > 1 ? " × " + item.quantity : ""}
                        </h3>
                        <p className="text-[11px] text-muted-foreground">{ROOM_LABEL_BY_ID[item.roomId]}</p>
                      </div>
                    </div>

                    <button
                      type="button"
                      role="switch"
                      aria-label={"Toggle " + a.name}
                      disabled={!a.nominalPowerW}
                      aria-checked={on}
                      onClick={() => toggleAppliance(id)}
                      className={`inline-flex min-h-[32px] shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-[11px] transition-colors disabled:opacity-40 ${
                        on
                          ? "border-glow bg-glow text-black font-semibold"
                          : "border-hairline bg-background text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {on ? "ON" : "OFF"}
                    </button>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-xs tabular-nums">
                    <span className={on ? "font-semibold text-glow" : "text-foreground"}>
                      {a.nominalPowerW ? `${a.currentPowerW} W` : "Confirm wattage"}
                    </span>
                    <span className="text-[11px] text-muted-foreground">
                      {a.nominalPowerW ? `${a.nominalPowerW} W rated` : "Needs confirmation"}
                    </span>
                  </div>

                  {limit !== undefined && (
                    <div className="device-limit !pb-0 text-[11px]" data-over={over}>
                      {over && <TriangleAlert size={14} />}
                      {over ? "Above limit" : "Limit"} · {limit} W
                    </div>
                  )}
                </div>
              ) : (
                <>
                  <header>
                    <div className="device-icon">
                      <ApplianceIcon
                        iconKey={CATALOGUE_BY_ID.get(id)!.iconKey}
                        className="size-6"
                      />
                    </div>
                    <button
                      type="button"
                      role="switch"
                      aria-label={"Toggle " + a.name}
                      disabled={!a.nominalPowerW}
                      aria-checked={on}
                      onClick={() => toggleAppliance(id)}
                    >
                      {on ? "On" : "Off"}
                      <i />
                    </button>
                  </header>
                  <h2>
                    {a.name}
                    {item.quantity > 1 ? " × " + item.quantity : ""}
                  </h2>
                  <p>{ROOM_LABEL_BY_ID[item.roomId]}</p>
                  <div className="device-line">
                    <b>
                      {a.nominalPowerW ? a.currentPowerW + " W" : "Set rated power"}
                    </b>
                    <span>
                      {a.nominalPowerW
                        ? a.nominalPowerW + " W rated"
                        : "Setup needed"}
                    </span>
                  </div>
                  {a.nominalPowerW > 0 && (
                    <div className="device-track" aria-hidden="true" data-over={over}>
                      <span style={{width:Math.min(100,100*a.currentPowerW/(limit??a.nominalPowerW))+"%"}}/>
                    </div>
                  )}
                  {a.history.length>0 && <p>{(a.energyKwh*1000).toFixed(2)} Wh this session</p>}
                  {limit !== undefined && (
                    <div className="device-limit" data-over={over}>
                      {over && <TriangleAlert size={16} />}
                      {over ? "Above limit" : "Limit"} · {limit} W
                    </div>
                  )}
                  {edit && remove && (
                    <footer>
                      <button
                        aria-label={"Configure " + a.name}
                        onClick={() => edit(id)}
                      >
                        <Pencil />
                        Edit
                      </button>
                      <button
                        aria-label={"Delete " + a.name}
                        onClick={() => remove(id)}
                      >
                        <Trash2 />
                        Remove
                      </button>
                    </footer>
                  )}
                </>
              )}
            </article>
          );
        })}
    </div>
  );
}
