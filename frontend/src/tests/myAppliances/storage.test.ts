import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  MY_APPLIANCES_STORAGE_KEY,
  clearMyAppliancesStorage,
  loadMyAppliancesFromStorage,
  saveMyAppliancesToStorage,
} from "../../features/myAppliances/storage";

describe("Stage C: My Appliances Browser Storage Persistence", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("saves and reloads valid payload under key energix.myAppliances", () => {
    const saveRes = saveMyAppliancesToStorage([
      {
        catalogueId: "basic-refrigerator",
        quantity: 1,
        roomId: "kitchen",
        ratedPowerW: 180,
        dailyUsageHours: 24,
      },
    ]);
    expect(saveRes.ok).toBe(true);
    expect(saveRes.storageAvailable).toBe(true);

    const raw = JSON.parse(localStorage.getItem(MY_APPLIANCES_STORAGE_KEY) || "{}");
    expect(raw.version).toBe(1);
    expect(typeof raw.savedAt).toBe("string");

    const loaded = loadMyAppliancesFromStorage();
    expect(loaded.notice).toBeNull();
    expect(loaded.items).toEqual([
      {
        catalogueId: "basic-refrigerator",
        quantity: 1,
        roomId: "kitchen",
        ratedPowerW: 180,
        dailyUsageHours: 24,
      },
    ]);

    clearMyAppliancesStorage();
    expect(localStorage.getItem(MY_APPLIANCES_STORAGE_KEY)).toBeNull();
  });

  it("recovers safely from malformed JSON and wrong payload version", () => {
    localStorage.setItem(MY_APPLIANCES_STORAGE_KEY, "{not-valid-json");
    const malformed = loadMyAppliancesFromStorage();
    expect(malformed.items).toEqual([]);
    expect(malformed.notice).toMatch(/malformed/i);
    expect(localStorage.getItem(MY_APPLIANCES_STORAGE_KEY)).toBeNull();

    localStorage.setItem(
      MY_APPLIANCES_STORAGE_KEY,
      JSON.stringify({ version: 99, savedAt: "2026-01-01T00:00:00Z", items: [] })
    );
    const wrongVer = loadMyAppliancesFromStorage();
    expect(wrongVer.items).toEqual([]);
    expect(wrongVer.notice).toMatch(/unsupported version/i);
  });

  it("drops tampered or duplicate entries while retaining valid catalogue items and notifying user", () => {
    localStorage.setItem(
      MY_APPLIANCES_STORAGE_KEY,
      JSON.stringify({
        version: 1,
        savedAt: "2026-12-18T00:00:00Z",
        items: [
          { catalogueId: "basic-laptop", quantity: 2, roomId: "study-room", ratedPowerW: 65 },
          { catalogueId: "basic-laptop", quantity: 5, roomId: "bedroom" }, // duplicate id
          { catalogueId: "unknown-gadget", quantity: 1, roomId: "kitchen" }, // tampered id
          { catalogueId: "luxury-air-conditioner", quantity: -3, roomId: "bedroom" }, // invalid qty
          { catalogueId: "basic-toaster", quantity: 1, roomId: "kitchen", dailyUsageHours: 48 }, // invalid hours
        ],
      })
    );

    const res = loadMyAppliancesFromStorage();
    expect(res.items).toEqual([
      { catalogueId: "basic-laptop", quantity: 2, roomId: "study-room", ratedPowerW: 65 },
    ]);
    expect(res.notice).toMatch(/Removed 4 invalid or tampered/i);
  });

  it("handles unavailable localStorage without throwing", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("Storage disabled", "SecurityError");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("Quota/Security error", "SecurityError");
    });

    const loadRes = loadMyAppliancesFromStorage();
    expect(loadRes.storageAvailable).toBe(false);
    expect(loadRes.items).toEqual([]);
    expect(loadRes.notice).toMatch(/unavailable/i);

    const saveRes = saveMyAppliancesToStorage([
      { catalogueId: "basic-refrigerator", quantity: 1, roomId: "kitchen" },
    ]);
    expect(saveRes.ok).toBe(false);
    expect(saveRes.storageAvailable).toBe(false);
    expect(saveRes.notice).toMatch(/Unable to persist/i);
  });

  it("isolates saved appliance inventories per accountScope on shared browsers", () => {
    saveMyAppliancesToStorage(
      [{ catalogueId: "basic-refrigerator", quantity: 1, roomId: "kitchen" }],
      "orgA:userA"
    );
    saveMyAppliancesToStorage(
      [{ catalogueId: "luxury-air-conditioner", quantity: 2, roomId: "bedroom" }],
      "orgB:userB"
    );

    const aLoaded = loadMyAppliancesFromStorage("orgA:userA");
    const bLoaded = loadMyAppliancesFromStorage("orgB:userB");
    const anonLoaded = loadMyAppliancesFromStorage(null);

    expect(aLoaded.items.map((x) => x.catalogueId)).toEqual(["basic-refrigerator"]);
    expect(bLoaded.items.map((x) => x.catalogueId)).toEqual(["luxury-air-conditioner"]);
    expect(anonLoaded.items).toEqual([]);

    clearMyAppliancesStorage("orgA:userA");
    expect(loadMyAppliancesFromStorage("orgA:userA").items).toEqual([]);
    expect(loadMyAppliancesFromStorage("orgB:userB").items.map((x) => x.catalogueId)).toEqual([
      "luxury-air-conditioner",
    ]);
  });
});
