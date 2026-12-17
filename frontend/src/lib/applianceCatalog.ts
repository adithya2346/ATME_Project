/**
 * Authoritative household appliance catalogue for the "My Appliances" inventory.
 *
 * Coverage: exactly 50 entries — 30 Basic and 20 Luxury — with the exact appliance names and
 * room assignments defined by the My Appliances feature specification.
 *
 * Scope limits, stated deliberately:
 * - No rated wattage is stored here. Wattage is a user input and stays null until entered.
 * - No daily usage hours are stored here. Usage is a user input and stays null until entered.
 * - A room here is the specified grouping, not a verified fact about any real home.
 */

export type Tier = "basic" | "luxury";

export interface CatalogAppliance {
  id: string;
  name: string;
  tier: Tier;
  room: string;
}

export const TIER_LABELS: Record<Tier, string> = {
  basic: "Basic",
  luxury: "Luxury",
};

/** Room names exactly as specified. */
export const ROOM_NAMES = {
  kitchen: "Kitchen",
  livingRoom: "Drawing Room / Living Room",
  bedroom: "Bedroom",
  studyRoom: "Study Room / Home Office",
  bathroom: "Bathroom",
  balcony: "Balcony / Utility Area",
  mainEntranceCommon: "Main Entrance / Common Household",
  mainEntrance: "Main Entrance",
} as const;

export const CATALOG: readonly CatalogAppliance[] = [
  // =============================================================== Basic (30)
  // Kitchen (8)
  { id: "refrigerator", name: "Refrigerator", tier: "basic", room: ROOM_NAMES.kitchen },
  { id: "mixer-grinder", name: "Mixer Grinder", tier: "basic", room: ROOM_NAMES.kitchen },
  { id: "water-purifier-ro", name: "Water Purifier (RO)", tier: "basic", room: ROOM_NAMES.kitchen },
  { id: "electric-rice-cooker", name: "Electric Rice Cooker", tier: "basic", room: ROOM_NAMES.kitchen },
  { id: "induction-cooktop", name: "Induction Cooktop", tier: "basic", room: ROOM_NAMES.kitchen },
  { id: "electric-kettle", name: "Electric Kettle", tier: "basic", room: ROOM_NAMES.kitchen },
  { id: "toaster", name: "Toaster", tier: "basic", room: ROOM_NAMES.kitchen },
  { id: "wet-grinder", name: "Wet Grinder", tier: "basic", room: ROOM_NAMES.kitchen },

  // Drawing Room / Living Room (4)
  { id: "television", name: "Television", tier: "basic", room: ROOM_NAMES.livingRoom },
  { id: "ceiling-fan", name: "Ceiling Fan", tier: "basic", room: ROOM_NAMES.livingRoom },
  { id: "wifi-router", name: "Wi-Fi Router", tier: "basic", room: ROOM_NAMES.livingRoom },
  { id: "set-top-box", name: "Set-Top Box", tier: "basic", room: ROOM_NAMES.livingRoom },

  // Bedroom (4)
  { id: "bedside-lamp", name: "Bedside Lamp", tier: "basic", room: ROOM_NAMES.bedroom },
  { id: "digital-alarm-clock", name: "Digital Alarm Clock", tier: "basic", room: ROOM_NAMES.bedroom },
  { id: "mobile-charger", name: "Mobile Charger", tier: "basic", room: ROOM_NAMES.bedroom },
  { id: "emergency-light", name: "Emergency Light", tier: "basic", room: ROOM_NAMES.bedroom },

  // Study Room / Home Office (6)
  { id: "laptop", name: "Laptop", tier: "basic", room: ROOM_NAMES.studyRoom },
  { id: "desktop-computer", name: "Desktop Computer", tier: "basic", room: ROOM_NAMES.studyRoom },
  { id: "computer-monitor", name: "Computer Monitor", tier: "basic", room: ROOM_NAMES.studyRoom },
  { id: "printer", name: "Printer", tier: "basic", room: ROOM_NAMES.studyRoom },
  { id: "ups", name: "UPS", tier: "basic", room: ROOM_NAMES.studyRoom },
  { id: "headphones", name: "Headphones", tier: "basic", room: ROOM_NAMES.studyRoom },

  // Bathroom (2)
  { id: "electric-water-heater-geyser", name: "Electric Water Heater (Geyser)", tier: "basic", room: ROOM_NAMES.bathroom },
  { id: "exhaust-fan", name: "Exhaust Fan", tier: "basic", room: ROOM_NAMES.bathroom },

  // Balcony / Utility Area (2)
  { id: "washing-machine", name: "Washing Machine", tier: "basic", room: ROOM_NAMES.balcony },
  { id: "water-pump-motor", name: "Water Pump Motor", tier: "basic", room: ROOM_NAMES.balcony },

  // Main Entrance / Common Household (4)
  { id: "electric-doorbell", name: "Electric Doorbell", tier: "basic", room: ROOM_NAMES.mainEntranceCommon },
  { id: "home-inverter", name: "Home Inverter", tier: "basic", room: ROOM_NAMES.mainEntranceCommon },
  { id: "extension-board", name: "Extension Board", tier: "basic", room: ROOM_NAMES.mainEntranceCommon },
  { id: "voltage-stabilizer", name: "Voltage Stabilizer", tier: "basic", room: ROOM_NAMES.mainEntranceCommon },

  // ============================================================== Luxury (20)
  // Kitchen (5)
  { id: "dishwasher", name: "Dishwasher", tier: "luxury", room: ROOM_NAMES.kitchen },
  { id: "microwave-oven", name: "Microwave Oven", tier: "luxury", room: ROOM_NAMES.kitchen },
  { id: "built-in-electric-oven", name: "Built-in Electric Oven", tier: "luxury", room: ROOM_NAMES.kitchen },
  { id: "automatic-coffee-machine", name: "Automatic Coffee Machine", tier: "luxury", room: ROOM_NAMES.kitchen },
  { id: "smart-cooking-hob", name: "Smart Cooking Hob", tier: "luxury", room: ROOM_NAMES.kitchen },

  // Drawing Room / Living Room (6)
  { id: "home-theatre-system", name: "Home Theatre System", tier: "luxury", room: ROOM_NAMES.livingRoom },
  { id: "soundbar", name: "Soundbar", tier: "luxury", room: ROOM_NAMES.livingRoom },
  { id: "gaming-console", name: "Gaming Console", tier: "luxury", room: ROOM_NAMES.livingRoom },
  { id: "projector-with-projection-screen", name: "Projector with Projection Screen", tier: "luxury", room: ROOM_NAMES.livingRoom },
  { id: "air-purifier", name: "Air Purifier", tier: "luxury", room: ROOM_NAMES.livingRoom },
  { id: "smart-home-automation-hub", name: "Smart Home Automation Hub", tier: "luxury", room: ROOM_NAMES.livingRoom },

  // Bedroom (4)
  { id: "air-conditioner", name: "Air Conditioner", tier: "luxury", room: ROOM_NAMES.bedroom },
  { id: "smart-curtains", name: "Smart Curtains", tier: "luxury", room: ROOM_NAMES.bedroom },
  { id: "smart-mirror", name: "Smart Mirror", tier: "luxury", room: ROOM_NAMES.bedroom },
  { id: "smart-lighting-control-system", name: "Smart Lighting Control System", tier: "luxury", room: ROOM_NAMES.bedroom },

  // Study Room / Home Office (3)
  { id: "three-d-printer", name: "3D Printer", tier: "luxury", room: ROOM_NAMES.studyRoom },
  { id: "network-attached-storage-nas", name: "Network Attached Storage (NAS)", tier: "luxury", room: ROOM_NAMES.studyRoom },
  { id: "professional-video-conferencing-system", name: "Professional Video Conferencing System", tier: "luxury", room: ROOM_NAMES.studyRoom },

  // Bathroom (1)
  { id: "smart-toilet", name: "Smart Toilet", tier: "luxury", room: ROOM_NAMES.bathroom },

  // Main Entrance (1)
  { id: "digital-door-lock", name: "Digital Door Lock", tier: "luxury", room: ROOM_NAMES.mainEntrance },
];

export const BASIC_COUNT = CATALOG.filter((entry) => entry.tier === "basic").length;
export const LUXURY_COUNT = CATALOG.filter((entry) => entry.tier === "luxury").length;

/** Distinct rooms present in the catalogue, alphabetically ordered. */
export const ROOMS: readonly string[] = [...new Set(CATALOG.map((entry) => entry.room))].sort();

export function findCatalogEntry(id: string): CatalogAppliance | undefined {
  return CATALOG.find((entry) => entry.id === id);
}
