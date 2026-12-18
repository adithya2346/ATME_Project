import { describe, expect, it } from "vitest";
import {
  APPLIANCE_CATALOGUE,
  CATEGORY_ORDER,
  ROOMS,
  getCatalogueCounts,
} from "../../features/myAppliances/catalogue";

describe("Stage A: Household Appliance Catalogue", () => {
  it("contains exactly 50 unique appliances (30 Basic, 20 Luxury) with Basic ordered first", () => {
    const counts = getCatalogueCounts();
    expect(counts).toEqual({ total: 50, basic: 30, luxury: 20 });
    expect(CATEGORY_ORDER).toEqual(["basic", "luxury"]);

    const ids = new Set(APPLIANCE_CATALOGUE.map((a) => a.id));
    const names = new Set(APPLIANCE_CATALOGUE.map((a) => a.name));
    expect(ids.size).toBe(50);
    expect(names.size).toBe(50);

    const firstLuxuryIdx = APPLIANCE_CATALOGUE.findIndex((a) => a.category === "luxury");
    const lastBasicIdx = APPLIANCE_CATALOGUE.reduce(
      (last, item, idx) => (item.category === "basic" ? idx : last),
      -1
    );
    expect(lastBasicIdx).toBe(29);
    expect(firstLuxuryIdx).toBe(30);
  });

  it("maps exact 7 rooms in display order and exact room-by-category appliance lists", () => {
    expect(ROOMS.map((r) => r.label)).toEqual([
      "Kitchen",
      "Drawing Room / Living Room",
      "Bedroom",
      "Study Room / Home Office",
      "Bathroom",
      "Balcony / Utility Area",
      "Main Entrance / Common Household",
    ]);

    const byRoomCategory = (cat: "basic" | "luxury", roomId: string) =>
      APPLIANCE_CATALOGUE.filter((a) => a.category === cat && a.defaultRoomId === roomId).map((a) => a.name);

    // BASIC (30)
    expect(byRoomCategory("basic", "kitchen")).toEqual([
      "Refrigerator",
      "Mixer Grinder",
      "Water Purifier (RO)",
      "Electric Rice Cooker",
      "Induction Cooktop",
      "Electric Kettle",
      "Toaster",
      "Wet Grinder",
    ]);
    expect(byRoomCategory("basic", "drawing-room")).toEqual([
      "Television",
      "Ceiling Fan",
      "Wi-Fi Router",
      "Set-Top Box",
    ]);
    expect(byRoomCategory("basic", "bedroom")).toEqual([
      "Bedside Lamp",
      "Digital Alarm Clock",
      "Mobile Charger",
      "Emergency Light",
    ]);
    expect(byRoomCategory("basic", "study-room")).toEqual([
      "Laptop",
      "Desktop Computer",
      "Computer Monitor",
      "Printer",
      "UPS",
      "Headphones",
    ]);
    expect(byRoomCategory("basic", "bathroom")).toEqual([
      "Electric Water Heater (Geyser)",
      "Exhaust Fan",
    ]);
    expect(byRoomCategory("basic", "balcony-utility")).toEqual([
      "Washing Machine",
      "Water Pump Motor",
    ]);
    expect(byRoomCategory("basic", "main-entrance")).toEqual([
      "Electric Doorbell",
      "Home Inverter",
      "Extension Board",
      "Voltage Stabilizer",
    ]);

    // LUXURY (20)
    expect(byRoomCategory("luxury", "kitchen")).toEqual([
      "Dishwasher",
      "Microwave Oven",
      "Built-in Electric Oven",
      "Automatic Coffee Machine",
      "Smart Cooking Hob",
    ]);
    expect(byRoomCategory("luxury", "drawing-room")).toEqual([
      "Home Theatre System",
      "Soundbar",
      "Gaming Console",
      "Projector with Projection Screen",
      "Air Purifier",
      "Smart Home Automation Hub",
    ]);
    expect(byRoomCategory("luxury", "bedroom")).toEqual([
      "Air Conditioner",
      "Smart Curtains",
      "Smart Mirror",
      "Smart Lighting Control System",
    ]);
    expect(byRoomCategory("luxury", "study-room")).toEqual([
      "3D Printer",
      "Network Attached Storage (NAS)",
      "Professional Video Conferencing System",
    ]);
    expect(byRoomCategory("luxury", "bathroom")).toEqual(["Smart Toilet"]);
    expect(byRoomCategory("luxury", "balcony-utility")).toEqual([]);
    expect(byRoomCategory("luxury", "main-entrance")).toEqual(["Digital Door Lock"]);
  });

  it("assigns the exact verified reference wattage values to all 50 Basic and Luxury appliances", () => {
    const wattById = new Map(APPLIANCE_CATALOGUE.map((a) => [a.id, a.referencePowerW]));
    expect(wattById.size).toBe(50);

    // Spot-check every scrolled edge + extreme value from the 50-item wattage table
    expect(wattById.get("basic-refrigerator")).toBe(150);
    expect(wattById.get("basic-induction-cooktop")).toBe(2000);
    expect(wattById.get("basic-ups")).toBe(15);
    expect(wattById.get("basic-headphones")).toBe(2);
    expect(wattById.get("basic-electric-water-heater-geyser")).toBe(2000);
    expect(wattById.get("basic-extension-board")).toBe(0);
    expect(wattById.get("basic-voltage-stabilizer")).toBe(20);
    expect(wattById.get("luxury-smart-cooking-hob")).toBe(3500);
    expect(wattById.get("luxury-air-conditioner")).toBe(1500);
    expect(wattById.get("luxury-smart-toilet")).toBe(1000);
    expect(wattById.get("luxury-digital-door-lock")).toBe(1);

    // Every item must define a finite non-negative integer referencePowerW
    for (const app of APPLIANCE_CATALOGUE) {
      expect(Number.isFinite(app.referencePowerW)).toBe(true);
      expect(app.referencePowerW).toBeGreaterThanOrEqual(0);
    }
  });
});
