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
  { id: "basic-refrigerator", name: "Refrigerator", category: "basic", defaultRoomId: "kitchen", iconKey: "refrigerator" },
  { id: "basic-mixer-grinder", name: "Mixer Grinder", category: "basic", defaultRoomId: "kitchen", iconKey: "cup-soda" },
  { id: "basic-water-purifier-ro", name: "Water Purifier (RO)", category: "basic", defaultRoomId: "kitchen", iconKey: "droplets" },
  { id: "basic-electric-rice-cooker", name: "Electric Rice Cooker", category: "basic", defaultRoomId: "kitchen", iconKey: "cooking-pot" },
  { id: "basic-induction-cooktop", name: "Induction Cooktop", category: "basic", defaultRoomId: "kitchen", iconKey: "flame" },
  { id: "basic-electric-kettle", name: "Electric Kettle", category: "basic", defaultRoomId: "kitchen", iconKey: "coffee" },
  { id: "basic-toaster", name: "Toaster", category: "basic", defaultRoomId: "kitchen", iconKey: "utensils" },
  { id: "basic-wet-grinder", name: "Wet Grinder", category: "basic", defaultRoomId: "kitchen", iconKey: "cup-soda" },

  // Drawing Room / Living Room (4)
  { id: "basic-television", name: "Television", category: "basic", defaultRoomId: "drawing-room", iconKey: "tv" },
  { id: "basic-ceiling-fan", name: "Ceiling Fan", category: "basic", defaultRoomId: "drawing-room", iconKey: "fan" },
  { id: "basic-wifi-router", name: "Wi-Fi Router", category: "basic", defaultRoomId: "drawing-room", iconKey: "wifi" },
  { id: "basic-set-top-box", name: "Set-Top Box", category: "basic", defaultRoomId: "drawing-room", iconKey: "radio" },

  // Bedroom (4)
  { id: "basic-bedside-lamp", name: "Bedside Lamp", category: "basic", defaultRoomId: "bedroom", iconKey: "lamp" },
  { id: "basic-digital-alarm-clock", name: "Digital Alarm Clock", category: "basic", defaultRoomId: "bedroom", iconKey: "alarm-clock" },
  { id: "basic-mobile-charger", name: "Mobile Charger", category: "basic", defaultRoomId: "bedroom", iconKey: "smartphone" },
  { id: "basic-emergency-light", name: "Emergency Light", category: "basic", defaultRoomId: "bedroom", iconKey: "flashlight" },

  // Study Room / Home Office (6)
  { id: "basic-laptop", name: "Laptop", category: "basic", defaultRoomId: "study-room", iconKey: "laptop" },
  { id: "basic-desktop-computer", name: "Desktop Computer", category: "basic", defaultRoomId: "study-room", iconKey: "monitor" },
  { id: "basic-computer-monitor", name: "Computer Monitor", category: "basic", defaultRoomId: "study-room", iconKey: "monitor" },
  { id: "basic-printer", name: "Printer", category: "basic", defaultRoomId: "study-room", iconKey: "printer" },
  { id: "basic-ups", name: "UPS", category: "basic", defaultRoomId: "study-room", iconKey: "battery-charging" },
  { id: "basic-headphones", name: "Headphones", category: "basic", defaultRoomId: "study-room", iconKey: "headphones" },

  // Bathroom (2)
  { id: "basic-electric-water-heater-geyser", name: "Electric Water Heater (Geyser)", category: "basic", defaultRoomId: "bathroom", iconKey: "shower-head" },
  { id: "basic-exhaust-fan", name: "Exhaust Fan", category: "basic", defaultRoomId: "bathroom", iconKey: "wind" },

  // Balcony / Utility Area (2)
  { id: "basic-washing-machine", name: "Washing Machine", category: "basic", defaultRoomId: "balcony-utility", iconKey: "washing-machine" },
  { id: "basic-water-pump-motor", name: "Water Pump Motor", category: "basic", defaultRoomId: "balcony-utility", iconKey: "waves" },

  // Main Entrance / Common Household (4)
  { id: "basic-electric-doorbell", name: "Electric Doorbell", category: "basic", defaultRoomId: "main-entrance", iconKey: "bell-ring" },
  { id: "basic-home-inverter", name: "Home Inverter", category: "basic", defaultRoomId: "main-entrance", iconKey: "battery" },
  { id: "basic-extension-board", name: "Extension Board", category: "basic", defaultRoomId: "main-entrance", iconKey: "plug" },
  { id: "basic-voltage-stabilizer", name: "Voltage Stabilizer", category: "basic", defaultRoomId: "main-entrance", iconKey: "shield-check" },

  // ========================
  // LUXURY (20)
  // ========================
  // Kitchen (5)
  { id: "luxury-dishwasher", name: "Dishwasher", category: "luxury", defaultRoomId: "kitchen", iconKey: "sparkles" },
  { id: "luxury-microwave-oven", name: "Microwave Oven", category: "luxury", defaultRoomId: "kitchen", iconKey: "microwave" },
  { id: "luxury-built-in-electric-oven", name: "Built-in Electric Oven", category: "luxury", defaultRoomId: "kitchen", iconKey: "flame" },
  { id: "luxury-automatic-coffee-machine", name: "Automatic Coffee Machine", category: "luxury", defaultRoomId: "kitchen", iconKey: "coffee" },
  { id: "luxury-smart-cooking-hob", name: "Smart Cooking Hob", category: "luxury", defaultRoomId: "kitchen", iconKey: "cooking-pot" },

  // Drawing Room / Living Room (6)
  { id: "luxury-home-theatre-system", name: "Home Theatre System", category: "luxury", defaultRoomId: "drawing-room", iconKey: "volume-2" },
  { id: "luxury-soundbar", name: "Soundbar", category: "luxury", defaultRoomId: "drawing-room", iconKey: "speaker" },
  { id: "luxury-gaming-console", name: "Gaming Console", category: "luxury", defaultRoomId: "drawing-room", iconKey: "gamepad-2" },
  { id: "luxury-projector-with-projection-screen", name: "Projector with Projection Screen", category: "luxury", defaultRoomId: "drawing-room", iconKey: "projector" },
  { id: "luxury-air-purifier", name: "Air Purifier", category: "luxury", defaultRoomId: "drawing-room", iconKey: "wind" },
  { id: "luxury-smart-home-automation-hub", name: "Smart Home Automation Hub", category: "luxury", defaultRoomId: "drawing-room", iconKey: "home" },

  // Bedroom (4)
  { id: "luxury-air-conditioner", name: "Air Conditioner", category: "luxury", defaultRoomId: "bedroom", iconKey: "air-vent" },
  { id: "luxury-smart-curtains", name: "Smart Curtains", category: "luxury", defaultRoomId: "bedroom", iconKey: "blinds" },
  { id: "luxury-smart-mirror", name: "Smart Mirror", category: "luxury", defaultRoomId: "bedroom", iconKey: "scan-face" },
  { id: "luxury-smart-lighting-control-system", name: "Smart Lighting Control System", category: "luxury", defaultRoomId: "bedroom", iconKey: "sliders" },

  // Study Room / Home Office (3)
  { id: "luxury-3d-printer", name: "3D Printer", category: "luxury", defaultRoomId: "study-room", iconKey: "box" },
  { id: "luxury-network-attached-storage-nas", name: "Network Attached Storage (NAS)", category: "luxury", defaultRoomId: "study-room", iconKey: "hard-drive" },
  { id: "luxury-professional-video-conferencing-system", name: "Professional Video Conferencing System", category: "luxury", defaultRoomId: "study-room", iconKey: "video" },

  // Bathroom (1)
  { id: "luxury-smart-toilet", name: "Smart Toilet", category: "luxury", defaultRoomId: "bathroom", iconKey: "sparkles" },

  // Main Entrance / Common Household (1)
  { id: "luxury-digital-door-lock", name: "Digital Door Lock", category: "luxury", defaultRoomId: "main-entrance", iconKey: "key-round" },
] as const;

// Extra options for the virtual meter outside the original 50-item room guide.
const additionalTypes: CatalogueAppliance[] = [
  {id:"led-light",name:"LED Light",category:"basic",defaultRoomId:"bedroom",iconKey:"lamp"},
  {id:"other",name:"Other",category:"basic",defaultRoomId:"main-entrance",iconKey:"plug"},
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
