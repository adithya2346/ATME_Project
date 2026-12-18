import type { ApplianceCategory, CatalogueAppliance, RoomDefinition, RoomId } from "./types";

export const ROOMS: readonly RoomDefinition[] = [
  { id: "kitchen", label: "Kitchen" },
  { id: "drawing-room", label: "Drawing Room / Living Room" },
  { id: "bedroom", label: "Bedroom" },
  { id: "study-room", label: "Study Room / Home Office" },
  { id: "bathroom", label: "Bathroom" },
  { id: "balcony-utility", label: "Balcony / Utility Area" },
  { id: "main-entrance", label: "Main Entrance / Common Household" },
] as const;

export const ROOM_LABEL_BY_ID: Record<RoomId, string> = {
  kitchen: "Kitchen",
  "drawing-room": "Drawing Room / Living Room",
  bedroom: "Bedroom",
  "study-room": "Study Room / Home Office",
  bathroom: "Bathroom",
  "balcony-utility": "Balcony / Utility Area",
  "main-entrance": "Main Entrance / Common Household",
};

export const VALID_ROOM_IDS = new Set<RoomId>(ROOMS.map((room) => room.id));

export const CATEGORY_ORDER: readonly ApplianceCategory[] = ["basic", "luxury"] as const;

export const CATEGORY_LABELS: Record<ApplianceCategory, string> = {
  basic: "Basic",
  luxury: "Luxury",
};

export const APPLIANCE_CATALOGUE: readonly CatalogueAppliance[] = [
  // ========================
  // BASIC (30)
  // ========================
  // Kitchen (8)
  { id: "basic-refrigerator", name: "Refrigerator", category: "basic", defaultRoomId: "kitchen", iconKey: "refrigerator", referencePowerW: 150 },
  { id: "basic-mixer-grinder", name: "Mixer Grinder", category: "basic", defaultRoomId: "kitchen", iconKey: "cup-soda", referencePowerW: 750 },
  { id: "basic-water-purifier-ro", name: "Water Purifier (RO)", category: "basic", defaultRoomId: "kitchen", iconKey: "droplets", referencePowerW: 40 },
  { id: "basic-electric-rice-cooker", name: "Electric Rice Cooker", category: "basic", defaultRoomId: "kitchen", iconKey: "cooking-pot", referencePowerW: 700 },
  { id: "basic-induction-cooktop", name: "Induction Cooktop", category: "basic", defaultRoomId: "kitchen", iconKey: "flame", referencePowerW: 2000 },
  { id: "basic-electric-kettle", name: "Electric Kettle", category: "basic", defaultRoomId: "kitchen", iconKey: "coffee", referencePowerW: 1500 },
  { id: "basic-toaster", name: "Toaster", category: "basic", defaultRoomId: "kitchen", iconKey: "utensils", referencePowerW: 800 },
  { id: "basic-wet-grinder", name: "Wet Grinder", category: "basic", defaultRoomId: "kitchen", iconKey: "cup-soda", referencePowerW: 200 },

  // Drawing Room / Living Room (4)
  { id: "basic-television", name: "Television", category: "basic", defaultRoomId: "drawing-room", iconKey: "tv", referencePowerW: 100 },
  { id: "basic-ceiling-fan", name: "Ceiling Fan", category: "basic", defaultRoomId: "drawing-room", iconKey: "fan", referencePowerW: 65 },
  { id: "basic-wifi-router", name: "Wi-Fi Router", category: "basic", defaultRoomId: "drawing-room", iconKey: "wifi", referencePowerW: 12 },
  { id: "basic-set-top-box", name: "Set-Top Box", category: "basic", defaultRoomId: "drawing-room", iconKey: "radio", referencePowerW: 15 },

  // Bedroom (4)
  { id: "basic-bedside-lamp", name: "Bedside Lamp", category: "basic", defaultRoomId: "bedroom", iconKey: "lamp", referencePowerW: 9 },
  { id: "basic-digital-alarm-clock", name: "Digital Alarm Clock", category: "basic", defaultRoomId: "bedroom", iconKey: "alarm-clock", referencePowerW: 3 },
  { id: "basic-mobile-charger", name: "Mobile Charger", category: "basic", defaultRoomId: "bedroom", iconKey: "smartphone", referencePowerW: 25 },
  { id: "basic-emergency-light", name: "Emergency Light", category: "basic", defaultRoomId: "bedroom", iconKey: "flashlight", referencePowerW: 10 },

  // Study Room / Home Office (6)
  { id: "basic-laptop", name: "Laptop", category: "basic", defaultRoomId: "study-room", iconKey: "laptop", referencePowerW: 65 },
  { id: "basic-desktop-computer", name: "Desktop Computer", category: "basic", defaultRoomId: "study-room", iconKey: "monitor", referencePowerW: 300 },
  { id: "basic-computer-monitor", name: "Computer Monitor", category: "basic", defaultRoomId: "study-room", iconKey: "monitor", referencePowerW: 40 },
  { id: "basic-printer", name: "Printer", category: "basic", defaultRoomId: "study-room", iconKey: "printer", referencePowerW: 100 },
  { id: "basic-ups", name: "UPS", category: "basic", defaultRoomId: "study-room", iconKey: "battery-charging", referencePowerW: 15 },
  { id: "basic-headphones", name: "Headphones", category: "basic", defaultRoomId: "study-room", iconKey: "headphones", referencePowerW: 2 },

  // Bathroom (2)
  { id: "basic-electric-water-heater-geyser", name: "Electric Water Heater (Geyser)", category: "basic", defaultRoomId: "bathroom", iconKey: "shower-head", referencePowerW: 2000 },
  { id: "basic-exhaust-fan", name: "Exhaust Fan", category: "basic", defaultRoomId: "bathroom", iconKey: "wind", referencePowerW: 35 },

  // Balcony / Utility Area (2)
  { id: "basic-washing-machine", name: "Washing Machine", category: "basic", defaultRoomId: "balcony-utility", iconKey: "washing-machine", referencePowerW: 500 },
  { id: "basic-water-pump-motor", name: "Water Pump Motor", category: "basic", defaultRoomId: "balcony-utility", iconKey: "waves", referencePowerW: 750 },

  // Main Entrance / Common Household (4)
  { id: "basic-electric-doorbell", name: "Electric Doorbell", category: "basic", defaultRoomId: "main-entrance", iconKey: "bell-ring", referencePowerW: 5 },
  { id: "basic-home-inverter", name: "Home Inverter", category: "basic", defaultRoomId: "main-entrance", iconKey: "battery", referencePowerW: 25 },
  { id: "basic-extension-board", name: "Extension Board", category: "basic", defaultRoomId: "main-entrance", iconKey: "plug", referencePowerW: 0 },
  { id: "basic-voltage-stabilizer", name: "Voltage Stabilizer", category: "basic", defaultRoomId: "main-entrance", iconKey: "shield-check", referencePowerW: 20 },

  // ========================
  // LUXURY (20)
  // ========================
  // Kitchen (5)
  { id: "luxury-dishwasher", name: "Dishwasher", category: "luxury", defaultRoomId: "kitchen", iconKey: "sparkles", referencePowerW: 1800 },
  { id: "luxury-microwave-oven", name: "Microwave Oven", category: "luxury", defaultRoomId: "kitchen", iconKey: "microwave", referencePowerW: 1400 },
  { id: "luxury-built-in-electric-oven", name: "Built-in Electric Oven", category: "luxury", defaultRoomId: "kitchen", iconKey: "flame", referencePowerW: 2500 },
  { id: "luxury-automatic-coffee-machine", name: "Automatic Coffee Machine", category: "luxury", defaultRoomId: "kitchen", iconKey: "coffee", referencePowerW: 1500 },
  { id: "luxury-smart-cooking-hob", name: "Smart Cooking Hob", category: "luxury", defaultRoomId: "kitchen", iconKey: "cooking-pot", referencePowerW: 3500 },

  // Drawing Room / Living Room (6)
  { id: "luxury-home-theatre-system", name: "Home Theatre System", category: "luxury", defaultRoomId: "drawing-room", iconKey: "volume-2", referencePowerW: 250 },
  { id: "luxury-soundbar", name: "Soundbar", category: "luxury", defaultRoomId: "drawing-room", iconKey: "speaker", referencePowerW: 80 },
  { id: "luxury-gaming-console", name: "Gaming Console", category: "luxury", defaultRoomId: "drawing-room", iconKey: "gamepad-2", referencePowerW: 200 },
  { id: "luxury-projector-with-projection-screen", name: "Projector with Projection Screen", category: "luxury", defaultRoomId: "drawing-room", iconKey: "projector", referencePowerW: 250 },
  { id: "luxury-air-purifier", name: "Air Purifier", category: "luxury", defaultRoomId: "drawing-room", iconKey: "wind", referencePowerW: 50 },
  { id: "luxury-smart-home-automation-hub", name: "Smart Home Automation Hub", category: "luxury", defaultRoomId: "drawing-room", iconKey: "home", referencePowerW: 8 },

  // Bedroom (4)
  { id: "luxury-air-conditioner", name: "Air Conditioner", category: "luxury", defaultRoomId: "bedroom", iconKey: "air-vent", referencePowerW: 1500 },
  { id: "luxury-smart-curtains", name: "Smart Curtains", category: "luxury", defaultRoomId: "bedroom", iconKey: "blinds", referencePowerW: 45 },
  { id: "luxury-smart-mirror", name: "Smart Mirror", category: "luxury", defaultRoomId: "bedroom", iconKey: "scan-face", referencePowerW: 50 },
  { id: "luxury-smart-lighting-control-system", name: "Smart Lighting Control System", category: "luxury", defaultRoomId: "bedroom", iconKey: "sliders", referencePowerW: 10 },

  // Study Room / Home Office (3)
  { id: "luxury-3d-printer", name: "3D Printer", category: "luxury", defaultRoomId: "study-room", iconKey: "box", referencePowerW: 250 },
  { id: "luxury-network-attached-storage-nas", name: "Network Attached Storage (NAS)", category: "luxury", defaultRoomId: "study-room", iconKey: "hard-drive", referencePowerW: 45 },
  { id: "luxury-professional-video-conferencing-system", name: "Professional Video Conferencing System", category: "luxury", defaultRoomId: "study-room", iconKey: "video", referencePowerW: 120 },

  // Bathroom (1)
  { id: "luxury-smart-toilet", name: "Smart Toilet", category: "luxury", defaultRoomId: "bathroom", iconKey: "sparkles", referencePowerW: 1000 },

  // Main Entrance / Common Household (1)
  { id: "luxury-digital-door-lock", name: "Digital Door Lock", category: "luxury", defaultRoomId: "main-entrance", iconKey: "key-round", referencePowerW: 1 },
] as const;

// Extra options for the virtual meter outside the original 50-item room guide.
const additionalTypes: CatalogueAppliance[] = [
  { id: "led-light", name: "LED Light", category: "basic", defaultRoomId: "bedroom", iconKey: "lamp", referencePowerW: 9 },
  { id: "other", name: "Other", category: "basic", defaultRoomId: "main-entrance", iconKey: "plug", referencePowerW: 0 },
];

export const CATALOGUE_BY_ID: ReadonlyMap<string, CatalogueAppliance> = new Map(
  [...APPLIANCE_CATALOGUE,...additionalTypes].map((item) => [item.id, item])
);

export function getCatalogueCounts(): { total: number; basic: number; luxury: number } {
  let basic = 0;
  let luxury = 0;
  for (const entry of APPLIANCE_CATALOGUE) {
    if (entry.category === "basic") basic += 1;
    else luxury += 1;
  }
  return { total: APPLIANCE_CATALOGUE.length, basic, luxury };
}
