import { APPLIANCE_CATALOGUE, CATALOGUE_BY_ID } from "./catalogue";
import type { MyApplianceInventoryItem } from "./types";

export function toggleCatalogueSelection(
  items: readonly MyApplianceInventoryItem[],
  catalogueId: string,
): MyApplianceInventoryItem[] {
  const meta = CATALOGUE_BY_ID.get(catalogueId);
  if (!meta) return [...items];
  const exists = items.some((it) => it.catalogueId === catalogueId);
  if (exists) {
    return items.filter((it) => it.catalogueId !== catalogueId);
  }
  return [
    ...items,
    {
      catalogueId,
      quantity: 1,
      roomId: meta.defaultRoomId,
    },
  ];
}

export function selectAllCatalogueItems(
  items: readonly MyApplianceInventoryItem[],
): MyApplianceInventoryItem[] {
  const byId = new Map(items.map((it) => [it.catalogueId, it]));
  const next = [...items];
  for (const app of APPLIANCE_CATALOGUE) {
    if (!byId.has(app.id)) {
      next.push({
        catalogueId: app.id,
        quantity: 1,
        roomId: app.defaultRoomId,
      });
    }
  }
  return next;
}

export function confirmReferenceWattagesForItems(
  items: readonly MyApplianceInventoryItem[],
): MyApplianceInventoryItem[] {
  return items.map((it) => {
    if (it.ratedPowerW !== undefined) return it;
    const meta = CATALOGUE_BY_ID.get(it.catalogueId);
    if (!meta) return it;
    return {
      ...it,
      ratedPowerW: meta.referencePowerW,
    };
  });
}
