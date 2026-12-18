import { describe, expect, it } from "vitest";
import { buildRouteUrl, parseLocationToRoute } from "../lib/router";

describe("URL router (F-02)", () => {
  it("parses root and /app/<page> routes with building and job query params", () => {
    expect(parseLocationToRoute("/", "")).toEqual({
      page: "overview",
      buildingId: null,
      jobId: null,
      invalidPath: null,
    });
    expect(parseLocationToRoute("/app/forecasting", "?building=Hog_Casandra")).toEqual({
      page: "forecasting",
      buildingId: "Hog_Casandra",
      jobId: null,
      invalidPath: null,
    });
    expect(parseLocationToRoute("/energy-intelligence", "?job=energy_123")).toEqual({
      page: "energy-intelligence",
      buildingId: null,
      jobId: "energy_123",
      invalidPath: null,
    });
  });

  it("flags unknown routes cleanly instead of silently ignoring them", () => {
    const res = parseLocationToRoute("/does-not-exist", "");
    expect(res.invalidPath).toBe("/does-not-exist");
    expect(res.page).toBe("overview");
  });

  it("builds collision-free /app/ URLs preserving building & job params", () => {
    expect(buildRouteUrl("buildings", { buildingId: "B1" })).toBe("/app/buildings?building=B1");
    expect(buildRouteUrl("energy-intelligence", { buildingId: "B1", jobId: "j_9" })).toBe(
      "/app/energy-intelligence?building=B1&job=j_9"
    );
    expect(buildRouteUrl("forecasting", { buildingId: "B1", jobId: "j_9" })).toBe("/app/forecasting?building=B1");
  });
});
