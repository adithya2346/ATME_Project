import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import App from "../App";
import { api, setCsrfFallback } from "../lib/api";

afterEach(() => {
  setCsrfFallback(null);
  localStorage.clear();
  window.history.replaceState({}, "", "/");
  vi.restoreAllMocks();
});

it("sends credentials: include, X-Auth-Transport: cookie, and X-CSRF-Token on wire fetch calls", async () => {
  const calls: Array<{ url: string; method: string; credentials?: RequestCredentials; headers: Record<string, string> }> = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = (init?.method || "GET").toUpperCase();
    const hdrs = (init?.headers || {}) as Record<string, string>;
    calls.push({ url, method, credentials: init?.credentials, headers: hdrs });

    if (url.endsWith("/api/v1/auth/login")) {
      return new Response(
        JSON.stringify({
          token_type: "cookie",
          csrf_token: "csrf-wire-abc",
          user: { id: "u1", email: "w@e.test", full_name: "Wire", org_id: "o1", role: "owner" },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    return new Response(JSON.stringify({ building_id: "B_WIRE" }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  });

  const loginRes = await api.login("w@e.test", "StrongPass!123");
  expect(loginRes.user.org_id).toBe("o1");
  expect(calls[0].credentials).toBe("include");
  expect(calls[0].headers["X-Auth-Transport"]).toBe("cookie");

  await api.registerBuilding("cookie:o1:u1", {
    building_id: "B_WIRE",
    display_name: "Wire Building",
    building_category: "Commercial",
    timezone: "UTC",
  });
  expect(calls[1].credentials).toBe("include");
  expect(calls[1].headers["Authorization"]).toBeUndefined();
  expect(calls[1].headers["X-CSRF-Token"]).toBe("csrf-wire-abc");
});

it("supports deep links, Back/Forward popstate, 404 invalid route recovery, and mobile menu Escape", async () => {
  window.history.replaceState({}, "", "/app/buildings?building=B_ALPHA");
  vi.spyOn(api, "me").mockResolvedValue({
    actor_id: "u1",
    org_id: "org1",
    role: "owner",
    credential_type: "cookie_jwt",
    email: "lead@energix.test",
    full_name: "Nav Owner",
  });
  vi.spyOn(api, "dbHealth").mockResolvedValue({ database: "postgresql", status: "ok", buildings: 1, readings: 100 });
  vi.spyOn(api, "historicalMetrics").mockResolvedValue({ mape: 9.6, baseline_mape: 11.8 });
  vi.spyOn(api, "listBuildings").mockResolvedValue({
    organization_id: "org1",
    buildings: [
      {
        building_id: "B_ALPHA",
        organization_id: "org1",
        display_name: "Alpha Facility",
        building_category: "Commercial",
        building_subcategory: null,
        timezone: "UTC",
        floor_area_m2: 900,
        model_applicable: true,
        forecasting_level: 2,
        history_hours: 200,
      },
    ],
  });
  vi.spyOn(api, "listMeters").mockResolvedValue({ meters: [] });
  vi.spyOn(api, "getDatasets").mockResolvedValue({ datasets: [] });
  vi.spyOn(api, "getModels").mockResolvedValue({ models: [] });
  vi.spyOn(api, "getTariffs").mockResolvedValue({ tariffs: [] });
  vi.spyOn(api, "historicalCatalog").mockResolvedValue({ datasets: [], external_blocked: [], canonical_archive_available: false });
  vi.spyOn(api, "getReadings").mockResolvedValue({ building_id: "B_ALPHA", count: 0, readings: [] });
  vi.spyOn(api, "latestForecast").mockRejectedValue(new Error("none"));
  vi.spyOn(api, "personalizationStatus").mockResolvedValue({ building_id: "B_ALPHA", eligibility: {}, personalized_registry: null });
  vi.spyOn(api, "industrialAnalytics").mockResolvedValue({});
  vi.spyOn(api, "getAnomalies").mockResolvedValue({ building_id: "B_ALPHA", count: 0, anomalies: [] });
  vi.spyOn(api, "getRecommendations").mockResolvedValue({
    building_id: "B_ALPHA",
    building_category: "Commercial",
    tariff_summary: { tariff_type: "flat", currency: "INR", flat_rate_per_kwh: 8, peak_rate_per_kwh: null, offpeak_rate_per_kwh: null, carbon_factor_kg_per_kwh: 0.71, assumption_source: "Default" },
    recommendations: [],
    disclaimer: "Est",
  });
  vi.spyOn(api, "nilmEligibility").mockResolvedValue({ building_id: "B_ALPHA", eligible: false, status_code: "NOT_ELIGIBLE", building_domain: "Commercial", sampling_interval_seconds: 3600, reasons: [], provenance_disclosure: "" });
  vi.spyOn(api, "nilmLatest").mockRejectedValue(new Error("none"));
  vi.spyOn(api, "nilmMetrics").mockResolvedValue({});
  vi.spyOn(api, "listAppliances").mockResolvedValue({ appliances: [], supported_catalog: [] });

  render(<App />);
  expect(await screen.findByRole("heading", { name: "Buildings, Meters & Historical Import" }, { timeout: 4000 })).toBeInTheDocument();

  // Navigate to Forecasting -> updates URL
  fireEvent.click(screen.getByRole("button", { name: "Forecasting" }));
  expect(await screen.findByRole("heading", { name: "24-Hour Day-Ahead Forecasting" }, { timeout: 4000 })).toBeInTheDocument();
  expect(window.location.pathname).toBe("/app/forecasting");

  // Simulate browser Back to unknown route cleanly -> shows explicit recovery notice
  window.history.pushState({}, "", "/nonexistent-route");
  fireEvent(window, new PopStateEvent("popstate"));
  expect(await screen.findByText(/Route “\/nonexistent-route” was not found/i)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Go to Overview" }));
  expect(await screen.findByRole("heading", { name: /Energy Overview/i }, { timeout: 4000 })).toBeInTheDocument();

  // Mobile drawer opens & closes on Escape cleanly
  fireEvent.click(screen.getByRole("button", { name: "Open navigation menu" }));
  expect(screen.getByRole("dialog", { name: "Mobile navigation" })).toBeInTheDocument();
  fireEvent.keyDown(window, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Mobile navigation" })).not.toBeInTheDocument());
});
