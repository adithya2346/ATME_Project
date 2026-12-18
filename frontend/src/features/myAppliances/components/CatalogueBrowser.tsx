import { useId, useMemo, useState } from "react";
import { Check, ChevronDown, ChevronRight, Pencil, Plus, Search, SlidersHorizontal, X } from "lucide-react";
import { EmptyState } from "../../../components/ui/Primitives";
import {
  APPLIANCE_CATALOGUE,
  CATEGORY_LABELS,
  CATEGORY_ORDER,
  ROOMS,
  ROOM_LABEL_BY_ID,
} from "../catalogue";
import type { ApplianceCategory, MyApplianceInventoryItem, RoomId } from "../types";
import { ApplianceIcon } from "./ApplianceIcon";

export function CatalogueBrowser({
  itemsById,
  editingId,
  onToggleSelect,
  onEditItem,
  onJumpToSummary,
}: {
  itemsById: ReadonlyMap<string, MyApplianceInventoryItem>;
  editingId: string | null;
  onToggleSelect: (catalogueId: string) => void;
  onEditItem: (catalogueId: string) => void;
  onJumpToSummary: () => void;
}) {
  const [searchQuery, setSearchQuery] = useState("");
  const [categoryFilter, setCategoryFilter] = useState<"all" | ApplianceCategory>("all");
  const [roomFilter, setRoomFilter] = useState<"all" | RoomId>("all");
  const [selectedOnly, setSelectedOnly] = useState(false);

  const [collapsedRooms, setCollapsedRooms] = useState<Record<string, boolean>>({});

  const searchId = useId();
  const roomSelectId = useId();
  const catSelectId = useId();

  const normalizedQuery = searchQuery.trim().toLowerCase();

  const filteredByCategory = useMemo(() => {
    const categories = categoryFilter === "all" ? CATEGORY_ORDER : [categoryFilter];
    return categories.map((cat) => {
      const catAllCount = APPLIANCE_CATALOGUE.filter((a) => a.category === cat).length;
      const rooms = ROOMS.map((room) => {
        const appliances = APPLIANCE_CATALOGUE.filter((app) => {
          if (app.category !== cat || app.defaultRoomId !== room.id) return false;
          if (roomFilter !== "all" && app.defaultRoomId !== roomFilter) return false;
          if (selectedOnly && !itemsById.has(app.id)) return false;
          if (normalizedQuery && !app.name.toLowerCase().includes(normalizedQuery)) return false;
          return true;
        });
        return { room, appliances };
      }).filter((group) => group.appliances.length > 0);

      const visibleCount = rooms.reduce((acc, grp) => acc + grp.appliances.length, 0);
      return {
        category: cat,
        label: CATEGORY_LABELS[cat],
        totalCount: catAllCount,
        visibleCount,
        rooms,
      };
    });
  }, [categoryFilter, roomFilter, selectedOnly, normalizedQuery, itemsById]);

  const totalMatches = filteredByCategory.reduce((acc, c) => acc + c.visibleCount, 0);
  const basicTotal = useMemo(() => APPLIANCE_CATALOGUE.filter((a) => a.category === "basic").length, []);
  const luxuryTotal = useMemo(() => APPLIANCE_CATALOGUE.filter((a) => a.category === "luxury").length, []);

  const toggleRoom = (key: string) => {
    setCollapsedRooms((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const resetFilters = () => {
    setSearchQuery("");
    setCategoryFilter("all");
    setRoomFilter("all");
    setSelectedOnly(false);
  };

  return (
    <section aria-label="Browse household appliance catalogue" className="glass-panel rounded-2xl p-5 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-foreground">Select Appliances in Your Home</h2>
          <p className="text-xs text-muted-foreground">
            Browse Basic ({basicTotal}) then Luxury ({luxuryTotal}) grouped by room. Select any tile to add it to your household inventory.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Quick category filter">
          <button
            type="button"
            aria-pressed={categoryFilter === "all"}
            onClick={() => setCategoryFilter("all")}
            className={`min-h-[36px] rounded-xl border px-3 py-1.5 text-xs font-medium transition-colors ${
              categoryFilter === "all"
                ? "border-glow bg-glow/15 text-glow"
                : "border-hairline bg-surface/60 text-muted-foreground hover:text-foreground"
            }`}
          >
            All ({APPLIANCE_CATALOGUE.length})
          </button>
          <button
            type="button"
            aria-pressed={categoryFilter === "basic"}
            onClick={() => setCategoryFilter("basic")}
            className={`min-h-[36px] rounded-xl border px-3 py-1.5 text-xs font-medium transition-colors ${
              categoryFilter === "basic"
                ? "border-glow bg-glow/15 text-glow"
                : "border-hairline bg-surface/60 text-muted-foreground hover:text-foreground"
            }`}
          >
            Basic ({basicTotal})
          </button>
          <button
            type="button"
            aria-pressed={categoryFilter === "luxury"}
            onClick={() => setCategoryFilter("luxury")}
            className={`min-h-[36px] rounded-xl border px-3 py-1.5 text-xs font-medium transition-colors ${
              categoryFilter === "luxury"
                ? "border-glow bg-glow/15 text-glow"
                : "border-hairline bg-surface/60 text-muted-foreground hover:text-foreground"
            }`}
          >
            Luxury ({luxuryTotal})
          </button>
        </div>
      </div>

      {/* Filter bar */}
      <div className="grid gap-3 md:grid-cols-12 items-end">
        <div className="md:col-span-5 space-y-1">
          <label htmlFor={searchId} className="block text-xs text-muted-foreground">
            Search appliance by name
          </label>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <input
              id={searchId}
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="e.g., Refrigerator, Wi-Fi Router, AC…"
              className="min-h-[38px] w-full rounded-xl border border-hairline bg-background pl-9 pr-8 py-1.5 text-xs text-foreground placeholder:text-muted-foreground"
            />
            {searchQuery && (
              <button
                type="button"
                aria-label="Clear search query"
                onClick={() => setSearchQuery("")}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md p-1 text-muted-foreground hover:text-foreground"
              >
                <X className="size-3.5" aria-hidden="true" />
              </button>
            )}
          </div>
        </div>

        <div className="md:col-span-3 space-y-1">
          <label htmlFor={roomSelectId} className="block text-xs text-muted-foreground">
            Filter by room
          </label>
          <select
            id={roomSelectId}
            value={roomFilter}
            onChange={(e) => setRoomFilter(e.target.value as "all" | RoomId)}
            className="min-h-[38px] w-full rounded-xl border border-hairline bg-background px-3 py-1.5 text-xs text-foreground"
          >
            <option value="all">All rooms ({ROOMS.length})</option>
            {ROOMS.map((r) => (
              <option key={r.id} value={r.id}>
                {r.label}
              </option>
            ))}
          </select>
        </div>

        <div className="md:col-span-2 space-y-1">
          <label htmlFor={catSelectId} className="block text-xs text-muted-foreground">
            Category
          </label>
          <select
            id={catSelectId}
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value as "all" | ApplianceCategory)}
            className="min-h-[38px] w-full rounded-xl border border-hairline bg-background px-3 py-1.5 text-xs text-foreground"
          >
            <option value="all">Basic &amp; Luxury</option>
            <option value="basic">Basic ({basicTotal})</option>
            <option value="luxury">Luxury ({luxuryTotal})</option>
          </select>
        </div>

        <div className="md:col-span-2 flex items-center gap-2">
          <button
            type="button"
            aria-pressed={selectedOnly}
            onClick={() => setSelectedOnly((v) => !v)}
            className={`inline-flex min-h-[38px] w-full items-center justify-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition-colors ${
              selectedOnly
                ? "border-glow bg-glow/15 text-glow"
                : "border-hairline bg-background text-muted-foreground hover:text-foreground"
            }`}
          >
            <SlidersHorizontal className="size-3.5" aria-hidden="true" />
            Selected only
          </button>
        </div>
      </div>

      {/* Category & Room Sections */}
      {totalMatches === 0 ? (
        <EmptyState
          title="No matching appliances"
          description={
            selectedOnly && itemsById.size === 0
              ? "You have not selected any appliances yet. Turn off 'Selected only' to pick items from the catalogue."
              : "No appliances match your current search or room filter."
          }
          action={
            <button
              type="button"
              onClick={resetFilters}
              className="min-h-[36px] rounded-xl border border-hairline bg-surface/60 px-4 py-1.5 text-xs font-medium text-foreground hover:border-glow/40"
            >
              Show all appliances
            </button>
          }
        />
      ) : (
        <div className="space-y-6">
          {filteredByCategory.map((group) => {
            if (group.visibleCount === 0) return null;
            return (
              <div key={group.category} className="space-y-3" data-testid={`category-section-${group.category}`}>
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline pb-2">
                  <div className="flex items-center gap-2">
                    <h3 className="text-sm font-semibold text-foreground">
                      {group.label} ({group.totalCount})
                    </h3>
                    {group.visibleCount !== group.totalCount && (
                      <span className="font-mono text-[11px] text-muted-foreground">
                        Showing {group.visibleCount}
                      </span>
                    )}
                  </div>
                  {itemsById.size > 0 && (
                    <button
                      type="button"
                      onClick={onJumpToSummary}
                      className="text-xs font-medium text-glow hover:underline"
                    >
                      Review My Home Summary ({itemsById.size})
                    </button>
                  )}
                </div>

                <div className="space-y-3">
                  {group.rooms.map(({ room, appliances }) => {
                    const collapseKey = `${group.category}:${room.id}`;
                    const isCollapsed = Boolean(collapsedRooms[collapseKey]) && !normalizedQuery;
                    const selectedInRoom = appliances.filter((a) => itemsById.has(a.id)).length;

                    return (
                      <div key={collapseKey} className="rounded-xl border border-hairline bg-background/50">
                        <button
                          type="button"
                          aria-expanded={!isCollapsed}
                          onClick={() => toggleRoom(collapseKey)}
                          className="flex w-full items-center justify-between gap-3 px-4 py-2.5 text-left hover:bg-surface/40"
                        >
                          <span className="flex items-center gap-2 text-xs font-medium text-foreground">
                            {isCollapsed ? (
                              <ChevronRight className="size-3.5 text-muted-foreground" aria-hidden="true" />
                            ) : (
                              <ChevronDown className="size-3.5 text-muted-foreground" aria-hidden="true" />
                            )}
                            <span>{room.label}</span>
                            <span className="font-mono text-[11px] text-muted-foreground">
                              ({appliances.length})
                            </span>
                          </span>
                          {selectedInRoom > 0 && (
                            <span className="rounded-full border border-glow/40 bg-glow/10 px-2 py-0.5 font-mono text-[11px] text-glow">
                              {selectedInRoom} selected
                            </span>
                          )}
                        </button>

                        {!isCollapsed && (
                          <div className="grid grid-cols-1 gap-2 border-t border-hairline/70 p-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                            {appliances.map((app) => {
                              const entry = itemsById.get(app.id);
                              const isSelected = Boolean(entry);
                              const isEditing = editingId === app.id;
                              const customRoomMoved = entry && entry.roomId !== app.defaultRoomId;

                              return (
                                <div
                                  key={app.id}
                                  className={`flex flex-col justify-between rounded-xl border p-3 transition-colors ${
                                    isEditing
                                      ? "border-forecast bg-forecast/10"
                                      : isSelected
                                      ? "border-glow/60 bg-glow/10"
                                      : "border-hairline bg-surface/50 hover:border-glow/30"
                                  }`}
                                >
                                  <button
                                    type="button"
                                    aria-pressed={isSelected}
                                    onClick={() => onToggleSelect(app.id)}
                                    className="flex w-full items-start justify-between gap-2 text-left"
                                  >
                                    <span className="flex min-w-0 items-start gap-2.5">
                                      <span
                                        className={`mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-lg border ${
                                          isSelected
                                            ? "border-glow/40 bg-glow/20 text-glow"
                                            : "border-hairline bg-background text-muted-foreground"
                                        }`}
                                      >
                                        <ApplianceIcon iconKey={app.iconKey} className="size-3.5" />
                                      </span>
                                      <span className="min-w-0 space-y-0.5">
                                        <span className="block text-xs font-medium leading-snug text-foreground">
                                          {app.name}
                                        </span>
                                        <span className="block text-[11px] text-muted-foreground">
                                          {customRoomMoved
                                            ? `Assigned: ${ROOM_LABEL_BY_ID[entry.roomId]}`
                                            : room.label}
                                        </span>
                                      </span>
                                    </span>

                                    <span
                                      className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 font-mono text-[10px] font-medium ${
                                        isSelected
                                          ? "border-glow/50 bg-glow text-black"
                                          : "border-hairline bg-background text-muted-foreground"
                                      }`}
                                    >
                                      {isSelected ? (
                                        <>
                                          <Check className="size-3" aria-hidden="true" />
                                          <span>Selected</span>
                                          {entry && entry.quantity > 1 && <span>· ×{entry.quantity}</span>}
                                        </>
                                      ) : (
                                        <>
                                          <Plus className="size-3" aria-hidden="true" />
                                          <span>Add</span>
                                        </>
                                      )}
                                    </span>
                                  </button>

                                  {isSelected && entry && (
                                    <div className="mt-2.5 flex items-center justify-between gap-2 border-t border-hairline/60 pt-2 text-[11px]">
                                      <span className="font-mono text-muted-foreground tabular-nums">
                                        Qty: <strong className="text-foreground">{entry.quantity}</strong>
                                      </span>
                                      <button
                                        type="button"
                                        onClick={() => onEditItem(app.id)}
                                        className="inline-flex min-h-[28px] items-center gap-1 rounded-lg border border-hairline bg-background px-2.5 py-1 text-[11px] font-medium text-foreground hover:border-glow/40"
                                      >
                                        <Pencil className="size-3" aria-hidden="true" />
                                        Edit
                                      </button>
                                    </div>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
