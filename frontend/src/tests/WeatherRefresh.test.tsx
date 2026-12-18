import {
  act,
  fireEvent,
  render,
  renderHook,
  screen,
} from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import {
  LocationWeatherProvider,
  useLocationWeather,
  WEATHER_REFRESH_MS,
} from "../context/LocationWeatherContext";
import { CURATED_LOCATIONS } from "../lib/locationService";
import { WeatherService } from "../lib/weatherService";
import { AreaMap } from "../components/location/AreaMap";

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

it("only requests map code after opt-in and displays rounded coordinates", async () => {
  const { container } = render(
    <AreaMap latitude={12.971654} longitude={77.594612} />,
  );
  expect(screen.getByText("12.97°")).toBeVisible();
  expect(screen.getByText("77.59°")).toBeVisible();
  expect(container.querySelector(".map-host")).toBeNull();
  fireEvent.click(screen.getByText("Show map"));
  expect(
    screen.getByRole("region", { name: /Approximate location/ }),
  ).toBeVisible();
  fireEvent.click(screen.getByText("Hide map"));
  expect(container.querySelector(".map-host")).toBeNull();
});

it("refreshes the selected city while visible, catches up after hiding and stops on clear", async () => {
  vi.useFakeTimers();
  const visibility = vi.spyOn(document, "hidden", "get").mockReturnValue(false);
  const online = vi.spyOn(navigator, "onLine", "get").mockReturnValue(true);
  const service = new WeatherService();
  const calls = vi
    .spyOn(service, "getCurrentWeather")
    .mockRejectedValue(new Error("No sample data"));
  const { result } = renderHook(() => useLocationWeather(), {
    wrapper: ({ children }) => (
      <LocationWeatherProvider token="test" weatherService={service}>
        {children}
      </LocationWeatherProvider>
    ),
  });
  const advance = async (ms: number) => {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });
  };
  expect(calls).not.toHaveBeenCalled();
  await act(async () =>
    result.current.selectCuratedLocation(CURATED_LOCATIONS[0]),
  );
  expect(calls).toHaveBeenCalledOnce();
  await advance(WEATHER_REFRESH_MS);
  expect(calls).toHaveBeenCalledTimes(2);
  visibility.mockReturnValue(true);
  act(() => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await advance(2 * WEATHER_REFRESH_MS);
  expect(calls).toHaveBeenCalledTimes(2);
  visibility.mockReturnValue(false);
  await act(async () => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
  expect(calls).toHaveBeenCalledTimes(3);
  online.mockReturnValue(false);
  act(() => {
    window.dispatchEvent(new Event("offline"));
  });
  await advance(WEATHER_REFRESH_MS);
  expect(result.current.weatherError).toMatch(/offline/i);
  expect(calls).toHaveBeenCalledTimes(3);
  online.mockReturnValue(true);
  await act(async () => {
    window.dispatchEvent(new Event("online"));
  });
  expect(calls).toHaveBeenCalledTimes(4);
  act(() => result.current.clearLocation());
  await advance(WEATHER_REFRESH_MS);
  expect(calls).toHaveBeenCalledTimes(4);
});

it("respects a provider Retry-After longer than manual cooldown", async () => {
  let now = 0;
  const fetcher = vi
    .fn()
    .mockImplementation(
      async () =>
        new Response("", { status: 429, headers: { "Retry-After": "120" } }),
    );
  const service = new WeatherService({ fetcher, now: () => now });
  await expect(service.getCurrentWeather(12, 77)).rejects.toMatchObject({
    code: "RATE_LIMITED",
  });
  now = 60000;
  await expect(
    service.getCurrentWeather(12, 77, { forceRefresh: true }),
  ).rejects.toMatchObject({ code: "COOLDOWN" });
  await expect(service.getCurrentWeather(12, 77)).rejects.toMatchObject({
    code: "COOLDOWN",
  });
  expect(fetcher).toHaveBeenCalledOnce();
  now = 120000;
  await expect(service.getCurrentWeather(12, 77)).rejects.toMatchObject({
    code: "RATE_LIMITED",
  });
  expect(fetcher).toHaveBeenCalledTimes(2);
});
