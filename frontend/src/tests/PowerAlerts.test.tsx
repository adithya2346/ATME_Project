import {
  act,
  fireEvent,
  render,
  renderHook,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { validLimit, zone, useMeterAlerts } from "../hooks/useMeterAlerts";
import { VirtualMeterProvider } from "../context/VirtualMeterContext";
import { AlertCenter, LimitCard } from "../components/AlertCenter";
import { DeviceGrid } from "../features/myAppliances/components/DeviceControls";
import { saveMyAppliancesToStorage } from "../features/myAppliances/storage";
import type { VirtualMeterAiAnalysis } from "../types/virtualMeter";

beforeEach(() => {
  localStorage.clear();
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  localStorage.clear();
});
const pass = (ms: number) =>
  act(() => {
    vi.advanceTimersByTime(ms);
  });

it("classifies unrounded watt boundaries and validates the backend range", () => {
  expect(zone(79999, 100000)).toBe("normal");
  expect(zone(80000, 100000)).toBe("high");
  expect(zone(100000, 100000)).toBe("high");
  expect(zone(1001, 1000)).toBe("overload");
  for (const n of [0, 1.5, -1, NaN, Infinity, 100001])
    expect(validLimit(n)).toBe(false);
  expect(validLimit(100000)).toBe(true);
});

it("debounces spikes, latches warnings and re-arms only after recovery", () => {
  const { result, rerender } = renderHook(
    (w: number) =>
      useMeterAlerts({
        wattsNow: w,
        appliances: [],
        connection: "disconnected",
      }),
    { initialProps: 4100 },
  );
  pass(1000);
  rerender(3200);
  pass(1500);
  expect(result.current.alerts.map((a) => a.kind)).toEqual(["high"]);
  rerender(4020);
  pass(1500);
  expect(result.current.automatic).toBe(true);
  rerender(3980);
  pass(500);
  rerender(4010);
  pass(3000);
  expect(result.current.automatic).toBe(false);
  expect(
    result.current.alerts.filter((a) => a.kind === "overload"),
  ).toHaveLength(1);
  rerender(2500);
  pass(1600);
  rerender(4500);
  pass(1600);
  expect(result.current.automatic).toBe(true);
  expect(result.current.alerts.map((a) => a.kind)).toEqual([
    "overload",
    "clear",
    "overload",
    "high",
  ]);
  act(() => result.current.dismiss(true));
  pass(599999);
  expect(result.current.automatic).toBe(false);
  pass(1);
  expect(result.current.automatic).toBe(true);
  act(() => result.current.dismiss(false));
  pass(601000);
  expect(result.current.automatic).toBe(false);
});

it("only records positive model results once and suppresses repeated connection failures", () => {
  const { result, rerender } = renderHook(
    (connection: string) =>
      useMeterAlerts({ wattsNow: 0, appliances: [], connection }),
    { initialProps: "connected" },
  );
  rerender("error");
  rerender("connecting");
  rerender("error");
  const data = {
    anomaly_detection: {
      timestamp: "2026-12-18T06:00:00Z",
      anomaly_detected: false,
    },
  } as VirtualMeterAiAnalysis;
  act(() => result.current.reportAnalysis(data));
  expect(result.current.alerts).toHaveLength(2);
  data.anomaly_detection.anomaly_detected = true;
  act(() => {
    result.current.reportAnalysis(data);
    result.current.reportAnalysis(data);
  });
  expect(result.current.alerts.map((a) => a.kind)).toEqual([
    "anomaly",
    "offline",
    "online",
  ]);
});

it("shares limits, ranks loads, requires explicit switch-off and isolates saved inboxes", () => {
  saveMyAppliancesToStorage(
    [
      {
        catalogueId: "led-light",
        roomId: "bedroom",
        quantity: 1,
        ratedPowerW: 20,
      },
      {
        catalogueId: "basic-ceiling-fan",
        roomId: "bedroom",
        quantity: 1,
        ratedPowerW: 80,
        limitW: 60,
      },
    ],
    "test:a",
  );
  function view(scope: string) {
    return (
      <VirtualMeterProvider accountScope={scope}>
        <AlertCenter />
        <LimitCard />
        <DeviceGrid />
      </VirtualMeterProvider>
    );
  }
  const { rerender } = render(view("test:a"));
  const click = (name: string) =>
    fireEvent.click(screen.getByRole("button", { name }));
  click("Edit limit");
  fireEvent.change(screen.getByLabelText("Maximum power (W)"), {
    target: { value: "90" },
  });
  click("Save limit");
  const fan = screen.getByRole("switch", { name: "Toggle Ceiling Fan" });
  const light = screen.getByRole("switch", { name: "Toggle LED Light" });
  fireEvent.click(light);
  fireEvent.click(fan);
  pass(1600);
  const modal = within(screen.getByRole("dialog"));
  expect(
    modal.getAllByRole("button", { name: /Switch off/ })[0],
  ).toHaveAccessibleName("Switch off Ceiling Fan");
  expect(fan).toHaveAttribute("aria-checked", "true");
  click("Acknowledge");
  expect(fan).toHaveAttribute("aria-checked", "true");
  click("Review load");
  click("Switch off Ceiling Fan");
  expect(fan).toHaveAttribute("aria-checked", "false");
  expect(light).toHaveAttribute("aria-checked", "true");
  pass(1600);
  fireEvent.click(screen.getByRole("button", { name: /Notifications,/ }));
  expect(screen.getByText("Appliance above limit")).toBeVisible();
  click("Mark all read");
  click("Close inbox");
  rerender(view("test:b"));
  expect(screen.getByText(/4,000 W/)).toBeVisible();
  rerender(view("test:a"));
  expect(screen.getByText("0 W / 90 W")).toBeVisible();
  click("Notifications, 0 unread");
  expect(screen.getByText("Overload")).toBeVisible();
});
