import { useEffect, useId, useRef, useState } from "react";
import { ChevronDown, ChevronRight, HelpCircle, Minus, Plus, Trash2, X } from "lucide-react";
import { CATALOGUE_BY_ID, ROOMS } from "../catalogue";
import type { ApplianceDraftInput, ApplianceFieldErrors, MyApplianceInventoryItem, RoomId } from "../types";
import {
  DAILY_HOURS_MAX,
  DAILY_HOURS_MIN,
  QUANTITY_MAX,
  QUANTITY_MIN,
  RATED_POWER_MAX,
  RATED_POWER_MIN,
  validateDraftInputs,
} from "../validation";
import { ApplianceIcon } from "./ApplianceIcon";

export function ConfigurePanel({
  item,
  onSave,
  onRemove,
  onClose,
}: {
  item: MyApplianceInventoryItem | null;
  onSave: (updated: MyApplianceInventoryItem) => void;
  onRemove: (catalogueId: string) => void;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState<ApplianceDraftInput>({
    quantityText: "1",
    roomId: "kitchen",
    ratedPowerText: "",
    dailyUsageHoursText: "",
  });
  const [errors, setErrors] = useState<ApplianceFieldErrors>({});
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [tooltipOpen, setTooltipOpen] = useState(false);
  const [saveNotice, setSaveNotice] = useState<string | null>(null);

  const qtyId = useId();
  const qtyErrId = useId();
  const roomId = useId();
  const roomErrId = useId();
  const powerId = useId();
  const powerHelpId = useId();
  const powerErrId = useId();
  const hoursId = useId();
  const hoursErrId = useId();
  const lastCatalogueIdRef = useRef<string | null>(null);

  useEffect(() => {
    const nextId = item?.catalogueId ?? null;
    if (!item || !nextId) {
      lastCatalogueIdRef.current = null;
      return;
    }
      if (lastCatalogueIdRef.current !== nextId) {
      lastCatalogueIdRef.current = nextId;
      setDraft({
        quantityText: String(item.quantity),
        roomId: item.roomId,
        ratedPowerText: item.ratedPowerW !== undefined ? String(item.ratedPowerW) : "",
        dailyUsageHoursText: item.dailyUsageHours !== undefined ? String(item.dailyUsageHours) : "",
      });
      setErrors({});
      setSaveNotice(null);
      setAdvancedOpen(true);
      setTooltipOpen(false);
    }
  }, [item]);

  if (!item) return null;
  const meta = CATALOGUE_BY_ID.get(item.catalogueId);
  if (!meta) return null;

  const commitDraft = (nextDraft: ApplianceDraftInput, showSavedBanner = false) => {
    const res = validateDraftInputs(item.catalogueId, nextDraft);
    setErrors(res.errors);
    if (res.parsed) {
      onSave(res.parsed);
      if (showSavedBanner) {
        setSaveNotice(`Saved settings for ${meta.name}.`);
      }
      return true;
    }
    setSaveNotice(null);
    return false;
  };

  const stepQuantity = (delta: number) => {
    const cur = /^\d+$/.test(draft.quantityText.trim()) ? Number(draft.quantityText.trim()) : item.quantity;
    const nextQty = Math.min(QUANTITY_MAX, Math.max(QUANTITY_MIN, cur + delta));
    const nextDraft = { ...draft, quantityText: String(nextQty) };
    setDraft(nextDraft);
    commitDraft(nextDraft);
  };

  return (
    <section
      aria-label={`Configure ${meta.name}`}
      className="glass-panel rounded-2xl border border-forecast/40 p-5 space-y-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-hairline pb-3">
        <div className="flex items-center gap-3">
          <div className="flex size-9 items-center justify-center rounded-xl border border-glow/40 bg-glow/15 text-glow">
            <ApplianceIcon iconKey={meta.iconKey} className="size-4" />
          </div>
          <div>
            <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground">
              CONFIGURE APPLIANCE · {meta.category}
            </p>
            <h2 className="text-base font-semibold text-foreground">{meta.name}</h2>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => onRemove(item.catalogueId)}
            className="inline-flex min-h-[34px] items-center gap-1.5 rounded-xl border border-hairline bg-background px-3 py-1.5 text-xs font-medium text-destructive hover:border-destructive/50"
          >
            <Trash2 className="size-3.5" aria-hidden="true" />
            Remove
          </button>
          <button
            type="button"
            aria-label={`Close configuration for ${meta.name}`}
            onClick={onClose}
            className="inline-flex min-h-[34px] items-center gap-1 rounded-xl border border-hairline bg-background px-2.5 py-1.5 text-xs text-muted-foreground hover:text-foreground"
          >
            <X className="size-3.5" aria-hidden="true" />
            Done
          </button>
        </div>
      </div>

      {saveNotice && (
        <div role="status" className="rounded-xl border border-glow/40 bg-glow/10 px-3 py-2 text-xs text-glow">
          {saveNotice}
        </div>
      )}

      <form
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          commitDraft(draft, true);
        }}
        className="space-y-4"
      >
        <div className="grid gap-4 sm:grid-cols-2">
          {/* Quantity */}
          <div className="space-y-1.5">
            <label htmlFor={qtyId} className="block text-xs font-medium text-foreground">
              Quantity (1–{QUANTITY_MAX})
            </label>
            <div className="flex items-center gap-2">
              <button
                type="button"
                aria-label={`Decrease quantity of ${meta.name}`}
                disabled={item.quantity <= QUANTITY_MIN}
                onClick={() => stepQuantity(-1)}
                className="flex size-9 shrink-0 items-center justify-center rounded-xl border border-hairline bg-background text-foreground hover:border-glow/40 disabled:opacity-40"
              >
                <Minus className="size-3.5" aria-hidden="true" />
              </button>
              <input
                id={qtyId}
                type="text"
                inputMode="numeric"
                value={draft.quantityText}
                aria-invalid={Boolean(errors.quantity)}
                aria-describedby={errors.quantity ? qtyErrId : undefined}
                onChange={(e) => {
                  const nextDraft = { ...draft, quantityText: e.target.value };
                  setDraft(nextDraft);
                  setSaveNotice(null);
                  const check = validateDraftInputs(item.catalogueId, nextDraft);
                  setErrors((prev) => ({ ...prev, quantity: check.errors.quantity }));
                  if (check.parsed) onSave(check.parsed);
                }}
                className="min-h-[38px] w-full rounded-xl border border-hairline bg-background px-3 py-1.5 text-center font-mono text-xs text-foreground tabular-nums"
              />
              <button
                type="button"
                aria-label={`Increase quantity of ${meta.name}`}
                disabled={item.quantity >= QUANTITY_MAX}
                onClick={() => stepQuantity(1)}
                className="flex size-9 shrink-0 items-center justify-center rounded-xl border border-hairline bg-background text-foreground hover:border-glow/40 disabled:opacity-40"
              >
                <Plus className="size-3.5" aria-hidden="true" />
              </button>
            </div>
            {errors.quantity && (
              <p id={qtyErrId} role="alert" className="text-[11px] text-amber">
                {errors.quantity}
              </p>
            )}
          </div>

          {/* Room */}
          <div className="space-y-1.5">
            <label htmlFor={roomId} className="block text-xs font-medium text-foreground">
              Room / Location in Home
            </label>
            <select
              id={roomId}
              value={draft.roomId}
              aria-invalid={Boolean(errors.roomId)}
              aria-describedby={errors.roomId ? roomErrId : undefined}
              onChange={(e) => {
                const nextDraft = { ...draft, roomId: e.target.value as RoomId };
                setDraft(nextDraft);
                setSaveNotice(null);
                commitDraft(nextDraft);
              }}
              className="min-h-[38px] w-full rounded-xl border border-hairline bg-background px-3 py-1.5 text-xs text-foreground"
            >
              {ROOMS.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.label}
                </option>
              ))}
            </select>
            {errors.roomId && (
              <p id={roomErrId} role="alert" className="text-[11px] text-amber">
                {errors.roomId}
              </p>
            )}
          </div>
        </div>

        {/* Advanced section (collapsed by default) */}
        <div className="rounded-xl border border-hairline bg-background/50">
          <button
            type="button"
            aria-expanded={advancedOpen}
            onClick={() => setAdvancedOpen((v) => !v)}
            className="flex w-full items-center justify-between gap-2 px-4 py-2.5 text-left text-xs font-medium text-foreground hover:bg-surface/40"
          >
            <span className="flex items-center gap-2">
              {advancedOpen ? (
                <ChevronDown className="size-3.5 text-muted-foreground" aria-hidden="true" />
              ) : (
                <ChevronRight className="size-3.5 text-muted-foreground" aria-hidden="true" />
              )}
              <span>Advanced optional details (rated wattage &amp; daily hours)</span>
            </span>
            <span className="font-mono text-[11px] text-muted-foreground">
              {item.ratedPowerW !== undefined && item.dailyUsageHours !== undefined
                ? `${item.ratedPowerW} W · ${item.dailyUsageHours} h/day`
                : "Optional · Not set"}
            </span>
          </button>

          {advancedOpen && (
            <div className="grid gap-4 border-t border-hairline/70 p-4 sm:grid-cols-2">
              {/* Rated power W */}
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label htmlFor={powerId} className="text-xs font-medium text-foreground">
                    Rated power (W)
                  </label>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        const nextDraft = { ...draft, ratedPowerText: String(meta.referencePowerW) };
                        setDraft(nextDraft);
                        setSaveNotice(`Applied reference estimate (${meta.referencePowerW.toLocaleString()} W) to draft — click Apply Changes to confirm.`);
                      }}
                      className="inline-flex items-center rounded-md border border-glow/40 bg-glow/10 px-2 py-0.5 font-mono text-[11px] text-glow hover:bg-glow/15"
                    >
                      Use ref ({meta.referencePowerW.toLocaleString()} W)
                    </button>
                    <button
                      type="button"
                      aria-expanded={tooltipOpen}
                      aria-controls={powerHelpId}
                      onClick={() => setTooltipOpen((v) => !v)}
                      className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] text-forecast hover:underline"
                    >
                      <HelpCircle className="size-3.5" aria-hidden="true" />
                      Where do I find this?
                    </button>
                  </div>
                </div>
                <input
                  id={powerId}
                  type="text"
                  inputMode="decimal"
                  placeholder="Optional (e.g., 150)"
                  value={draft.ratedPowerText}
                  aria-invalid={Boolean(errors.ratedPowerW)}
                  aria-describedby={[powerHelpId, errors.ratedPowerW ? powerErrId : ""].filter(Boolean).join(" ")}
                  onChange={(e) => {
                    const nextDraft = { ...draft, ratedPowerText: e.target.value };
                    setDraft(nextDraft);
                    setSaveNotice(null);
                    const check = validateDraftInputs(item.catalogueId, nextDraft);
                    setErrors((prev) => ({ ...prev, ratedPowerW: check.errors.ratedPowerW }));
                    if (check.parsed) onSave(check.parsed);
                  }}
                  className="min-h-[38px] w-full rounded-xl border border-hairline bg-background px-3 py-1.5 font-mono text-xs text-foreground placeholder:text-muted-foreground"
                />
                <p id={powerHelpId} className="text-[11px] text-muted-foreground leading-relaxed">
                  {tooltipOpen
                    ? "Rated power is the maximum electrical power (in Watts, printed as 'W' or 'Watts') shown on the appliance sticker/nameplate on the back, bottom, or inside the manual. Leave blank if unknown — never guessed."
                    : `Optional (${RATED_POWER_MIN} to ${RATED_POWER_MAX.toLocaleString("en-IN")} W). Leave blank if unknown.`}
                </p>
                {errors.ratedPowerW && (
                  <p id={powerErrId} role="alert" className="text-[11px] text-amber">
                    {errors.ratedPowerW}
                  </p>
                )}
              </div>

              {/* Daily usage hours */}
              <div className="space-y-1.5">
                <label htmlFor={hoursId} className="block text-xs font-medium text-foreground">
                  Daily usage (hours/day)
                </label>
                <input
                  id={hoursId}
                  type="text"
                  inputMode="decimal"
                  placeholder="Optional (0 to 24)"
                  value={draft.dailyUsageHoursText}
                  aria-invalid={Boolean(errors.dailyUsageHours)}
                  aria-describedby={errors.dailyUsageHours ? hoursErrId : undefined}
                  onChange={(e) => {
                    const nextDraft = { ...draft, dailyUsageHoursText: e.target.value };
                    setDraft(nextDraft);
                    setSaveNotice(null);
                    const check = validateDraftInputs(item.catalogueId, nextDraft);
                    setErrors((prev) => ({ ...prev, dailyUsageHours: check.errors.dailyUsageHours }));
                    if (check.parsed) onSave(check.parsed);
                  }}
                  className="min-h-[38px] w-full rounded-xl border border-hairline bg-background px-3 py-1.5 font-mono text-xs text-foreground placeholder:text-muted-foreground"
                />
                <p className="text-[11px] text-muted-foreground">
                  Optional ({DAILY_HOURS_MIN} to {DAILY_HOURS_MAX} hours). Both rated wattage and hours are required for a kWh/day estimate.
                </p>
                {errors.dailyUsageHours && (
                  <p id={hoursErrId} role="alert" className="text-[11px] text-amber">
                    {errors.dailyUsageHours}
                  </p>
                )}
              </div>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2">
          <button
            type="submit"
            className="min-h-[36px] rounded-xl bg-glow px-4 py-1.5 text-xs font-semibold text-black hover:opacity-90"
          >
            Apply Changes
          </button>
        </div>
      </form>
    </section>
  );
}
