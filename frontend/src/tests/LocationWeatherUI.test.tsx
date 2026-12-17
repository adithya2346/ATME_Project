import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "../App";
import LocationWeatherCard from "../components/LocationWeatherCard";
import { LocationWeatherProvider } from "../context/LocationWeatherContext";
import { ApiError, api } from "../lib/api";
import { WeatherService } from "../lib/weatherService";

const origGeo = navigator.geolocation;
const origPerm = navigator.permissions;
const origSecure = window.isSecureContext;

beforeEach(() => {
  Object.defineProperty(window, "isSecureContext", { configurable: true, value: true });
  Object.defineProperty(navigator, "permissions", {
    configurable: true,
    value: { query: vi.fn().mockResolvedValue({ state: "prompt" }) },
  });
});

afterEach(() => {
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: origGeo });
  Object.defineProperty(navigator, "permissions", { configurable: true, value: origPerm });
  Object.defineProperty(window, "isSecureContext", { configurable: true, value: origSecure });
  localStorage.clear();
  sessionStorage.clear();
  vi.restoreAllMocks();
});

function sampleWeatherJson(overrides: Record<string, unknown> = {}, tz = "Asia/Kolkata") {
  return {
    latitude: 12.97,
    longitude: 77.59,
    utc_offset_seconds: 19800,
    timezone: tz,
    current: {
      time: "2026-12-17T21:45",
      temperature_2m: 22.5,
      relative_humidity_2m: 60,
      apparent_temperature: 23.0,
      precipitation: 0,
      rain: 0,
      weather_code: 1,
      cloud_cover: 20,
      wind_speed_10m: 9.4,
      wind_direction_10m: 180,
      ...overrides,
    },
  };
}

it("Workflow A & C: enables location, handles reverse geocode & missing key gracefully, and renders partial weather + attribution", async () => {
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: {
      getCurrentPosition: (ok: PositionCallback) =>
        ok({
          coords: { latitude: 12.971654, longitude: 77.594612, accuracy: 25, altitude: null, altitudeAccuracy: null, heading: null, speed: null, toJSON: () => ({}) },
          timestamp: 1700000000000,
          toJSON: () => ({}),
        }),
    },
  });

  // First test Workflow C (503 missing key) + partial weather field (apparent_temperature null, precipitation 0)
  vi.spyOn(api, "reverseGeocode").mockRejectedValueOnce(new ApiError(503, "unconfigured"));
  const fetcher = vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    json: async () => sampleWeatherJson({ apparent_temperature: null }),
  } as unknown as Response);
  const svc = new WeatherService({ fetcher, refreshCooldownMs: 0 });

  render(
    <LocationWeatherProvider token="tok-1" cooldownMs={0} weatherService={svc}>
      <LocationWeatherCard selectedBuildingLabel="Hog Casandra" />
    </LocationWeatherProvider>
  );

  expect(screen.getByText("Enable location to view local weather and location information.")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Enable Location" }));

  await waitFor(() => expect(screen.getByText("22.5 °C")).toBeInTheDocument());
  expect(screen.getAllByText("Location detected, address unavailable.").length).toBeGreaterThanOrEqual(1);
  // Missing field shows "Not available", zero precipitation shows "0.0 mm"
  expect(screen.getByText("Not available")).toBeInTheDocument();
  expect(screen.getByText("0.0 mm")).toBeInTheDocument();
  // Precise coordinates never rendered by default
  expect(screen.queryByText(/12\.971654/)).not.toBeInTheDocument();

  // Open expandable details & check attribution
  fireEvent.click(screen.getByRole("button", { name: /Location & weather details/ }));
  expect(screen.getByRole("link", { name: "Weather data by Open-Meteo.com" })).toHaveAttribute("href", "https://open-meteo.com");

  // Workflow A: Refresh Location with valid Google response populates city/region
  vi.spyOn(api, "reverseGeocode").mockResolvedValueOnce({
    status: "ok",
    locality: "Bengaluru",
    city: "Bengaluru",
    region: "Karnataka",
    country: "India",
    country_code: "IN",
    place_label: "Bengaluru, Karnataka, IN",
    provider: "google_geocoding",
  });
  fireEvent.click(screen.getByRole("button", { name: "Refresh location" }));
  expect(await screen.findByText("Bengaluru, Karnataka, IN")).toBeInTheDocument();
});

it("Workflow B, D, F & H: handles denied permission, manual curated vs label-only without weather, stale retry, and clear location", async () => {
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: {
      getCurrentPosition: (_ok: PositionCallback, err?: PositionErrorCallback | null) =>
        err?.({ code: 1, message: "denied", PERMISSION_DENIED: 1, POSITION_UNAVAILABLE: 2, TIMEOUT: 3 }),
    },
  });

  const fetcher = vi.fn().mockRejectedValueOnce(new Error("timeout"));
  const svc = new WeatherService({ fetcher, cacheTtlMs: 0, maxStaleAgeMs: 60_000, refreshCooldownMs: 0, maxRetries: 0 });

  render(
    <LocationWeatherProvider token="tok-1" cooldownMs={0} weatherService={svc}>
      <LocationWeatherCard />
    </LocationWeatherProvider>
  );

  // Workflow B: Deny permission -> shows guidance & 0 weather fetches
  fireEvent.click(screen.getByRole("button", { name: "Enable Location" }));
  expect(await screen.findAllByText("Location access is disabled.")).not.toHaveLength(0);
  expect(fetcher).not.toHaveBeenCalled();

  // Workflow H: Manual label-only -> zero weather fetches
  fireEvent.click(screen.getByRole("button", { name: "Choose Location Manually" }));
  fireEvent.click(screen.getByRole("button", { name: "Label Only (No Weather)" }));
  fireEvent.change(screen.getByLabelText("Manual city label"), { target: { value: "Mysuru" } });
  fireEvent.click(screen.getByRole("button", { name: "Set Label Only" }));
  expect(await screen.findByText("Mysuru")).toBeInTheDocument();
  expect(screen.getByText("Manually selected location")).toBeInTheDocument();
  expect(fetcher).not.toHaveBeenCalled();

  // Switch to curated city preset -> provider fails first (Workflow D unavailable + Retry)
  fireEvent.click(screen.getByRole("button", { name: "Choose Location Manually" }));
  fireEvent.click(screen.getByRole("button", { name: "Verified City Presets" }));
  fireEvent.click(screen.getByRole("button", { name: "Apply Location" }));
  expect(await screen.findByText(/Weather is unavailable right now\./)).toBeInTheDocument();

  // Retry succeeds -> shows real 18.0 °C
  fetcher.mockResolvedValueOnce({
    ok: true,
    status: 200,
    json: async () => sampleWeatherJson({ temperature_2m: 18.0 }),
  } as unknown as Response);
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("18.0 °C")).toBeInTheDocument();

  // Fail next refresh -> serves stale cached banner
  fetcher.mockRejectedValueOnce(new Error("down"));
  fireEvent.click(screen.getByRole("button", { name: "Refresh weather" }));
  expect(await screen.findByText(/may be out of date\./)).toBeInTheDocument();

  // Workflow F: Clear Location returns cleanly to initial state
  fireEvent.click(screen.getByRole("button", { name: "Clear location" }));
  expect(await screen.findByText("Enable location to view local weather and location information.")).toBeInTheDocument();
  expect(screen.queryByText("18.0 °C")).not.toBeInTheDocument();
});

it("Workflow G & I: integrates inside App, preserves existing energy navigation, and clears location on logout", async () => {
  localStorage.setItem(
    "energix_session",
    JSON.stringify({
      token: "tok-app",
      user: { id: "u1", email: "lead@energix.test", full_name: "Deekshith", org_id: "org1", role: "owner" },
    })
  );
  vi.spyOn(api, "dbHealth").mockResolvedValue({ database: "postgresql", status: "ok", buildings: 1, readings: 240 });
  vi.spyOn(api, "historicalMetrics").mockResolvedValue({ mape: 9.673, baseline_mape: 11.887 });
  vi.spyOn(api, "listBuildings").mockResolvedValue({
    organization_id: "org1",
    buildings: [
      {
        building_id: "B1",
        organization_id: "org1",
        display_name: "Hog Casandra",
        building_category: "Education",
        building_subcategory: null,
        timezone: "UTC",
        floor_area_m2: 1200,
        model_applicable: true,
        forecasting_level: 2,
        history_hours: 240,
      },
    ],
  });
  vi.spyOn(api, "listMeters").mockResolvedValue({ meters: [] });
  vi.spyOn(api, "getDatasets").mockResolvedValue({ datasets: [] });
  vi.spyOn(api, "getModels").mockResolvedValue({ models: [] });
  vi.spyOn(api, "getTariffs").mockResolvedValue({ tariffs: [] });
  vi.spyOn(api, "getReadings").mockResolvedValue({ building_id: "B1", count: 0, readings: [] });
  vi.spyOn(api, "latestForecast").mockRejectedValue(new Error("No forecast yet"));
  vi.spyOn(api, "personalizationStatus").mockResolvedValue({ building_id: "B1", eligibility: {}, personalized_registry: null });
  vi.spyOn(api, "industrialAnalytics").mockResolvedValue({});
  vi.spyOn(api, "getAnomalies").mockResolvedValue({ building_id: "B1", count: 0, anomalies: [] });
  vi.spyOn(api, "getRecommendations").mockResolvedValue({
    building_id: "B1",
    building_category: "Education",
    tariff_summary: { tariff_type: "flat", currency: "INR", flat_rate_per_kwh: 8, peak_rate_per_kwh: null, offpeak_rate_per_kwh: null, carbon_factor_kg_per_kwh: 0.71, assumption_source: "Default" },
    recommendations: [],
    disclaimer: "Illustrative estimates",
  });
  vi.spyOn(api, "nilmEligibility").mockResolvedValue({ building_id: "B1", eligible: false, status_code: "NOT_ELIGIBLE", building_domain: "Education", sampling_interval_seconds: 3600, reasons: [], provenance_disclosure: "" });
  vi.spyOn(api, "nilmLatest").mockRejectedValue(new Error("None"));
  vi.spyOn(api, "nilmMetrics").mockResolvedValue({});
  vi.spyOn(api, "listAppliances").mockResolvedValue({ appliances: [], supported_catalog: [] });
  vi.spyOn(api, "logout").mockResolvedValue({ status: "logged_out" });

  render(<App />);

  // Overview renders lazy OverviewPage + lazy LocationWeatherCard alongside Hog Benchmark cleanly
  expect(
    await screen.findByText("Enable location to view local weather and location information.", {}, { timeout: 4000 })
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Choose Location Manually" }));
  fireEvent.click(screen.getByRole("button", { name: "Label Only (No Weather)" }));
  fireEvent.change(screen.getByLabelText("Manual city label"), { target: { value: "Bengaluru Office" } });
  fireEvent.click(screen.getByRole("button", { name: "Set Label Only" }));
  expect(await screen.findByText("Bengaluru Office", {}, { timeout: 4000 })).toBeInTheDocument();

  // Navigate to Forecasting tab (Workflow I regression check) & back
  fireEvent.click(screen.getByRole("button", { name: "Forecasting" }));
  expect(await screen.findByText("24-Hour Day-Ahead Forecasting", {}, { timeout: 4000 })).toBeInTheDocument();

  // Logout clears location state cleanly
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(await screen.findByRole("button", { name: "Access Live Platform" })).toBeInTheDocument();
  expect(localStorage.getItem("energix_session")).toBeNull();
});

it("handles partial notice, manual validation, cooldown preserving fresh cache, HTTP 429, and account switch reset", async () => {
  const fetcher = vi.fn().mockResolvedValueOnce({
    ok: true,
    status: 200,
    json: async () => sampleWeatherJson({ wind_speed_10m: null }),
  } as unknown as Response);
  const svc = new WeatherService({ fetcher, cacheTtlMs: 600_000, refreshCooldownMs: 30_000, maxRetries: 0 });

  const { rerender } = render(
    <LocationWeatherProvider token="tok-user-a" cooldownMs={30_000} weatherService={svc}>
      <LocationWeatherCard />
    </LocationWeatherProvider>
  );

  // Open manual mode & validate aria-pressed + out-of-range coordinate rejection
  fireEvent.click(screen.getByRole("button", { name: "Choose Location Manually" }));
  const coordsBtn = screen.getByRole("button", { name: "Coordinates" });
  expect(coordsBtn).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(coordsBtn);
  expect(coordsBtn).toHaveAttribute("aria-pressed", "true");

  fireEvent.change(screen.getByLabelText("Manual latitude"), { target: { value: "95" } });
  fireEvent.change(screen.getByLabelText("Manual longitude"), { target: { value: "77.5" } });
  fireEvent.click(screen.getByRole("button", { name: "Apply Coordinates" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("latitude [-90, 90]");

  // Switch to preset -> renders partial banner + weather data
  fireEvent.click(screen.getByRole("button", { name: "Verified City Presets" }));
  fireEvent.click(screen.getByRole("button", { name: "Apply Location" }));
  expect(await screen.findByText("22.5 °C")).toBeInTheDocument();
  expect(screen.getByText(/Partial weather update/)).toBeInTheDocument();

  // Trigger manual refresh within cooldown -> preserves ready data (does NOT show stale warning) and displays cooldown message
  fireEvent.click(screen.getByRole("button", { name: "Refresh weather" }));
  expect(await screen.findByText(/wait briefly before refreshing weather again/i)).toBeInTheDocument();
  expect(screen.queryByText(/may be out of date/i)).not.toBeInTheDocument();
  expect(screen.getByText("22.5 °C")).toBeInTheDocument();

  // Switch to a different city with HTTP 429 provider failure -> shows clear rate-limit error
  fetcher.mockResolvedValueOnce({
    ok: false,
    status: 429,
    headers: new Headers({ "Retry-After": "60" }),
  } as unknown as Response);
  fireEvent.click(screen.getByRole("button", { name: "Choose Location Manually" }));
  fireEvent.change(screen.getByLabelText("Verified city preset"), { target: { value: "mumbai" } });
  fireEvent.click(screen.getByRole("button", { name: "Apply Location" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/rate limit/i);

  // Switching auth token (account switch) clears all location & cache immediately
  rerender(
    <LocationWeatherProvider token="tok-user-b" cooldownMs={30_000} weatherService={svc}>
      <LocationWeatherCard />
    </LocationWeatherProvider>
  );
  expect(await screen.findByText("Enable location to view local weather and location information.")).toBeInTheDocument();
  expect(svc.getCacheSize()).toBe(0);
});
