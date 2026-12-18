import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { VirtualMeterProvider } from "../context/VirtualMeterContext";
import VirtualSmartMeterPage from "../pages/VirtualSmartMeterPage";

import {APPLIANCE_CATALOGUE} from "../features/myAppliances/catalogue";
import {saveMyAppliancesToStorage} from "../features/myAppliances/storage";
describe("VirtualSmartMeterPage", () => {
  it("renders 15 appliances, toggles ON/OFF with power in Watts, and supports Start/Stop Simulation", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ accepted: true }),
      }),
    );

    const devices=[...APPLIANCE_CATALOGUE.slice(0,14),APPLIANCE_CATALOGUE.find(a=>a.id==="luxury-air-conditioner")!];
    saveMyAppliancesToStorage(devices.map(a=>({catalogueId:a.id,quantity:1,roomId:a.defaultRoomId,ratedPowerW:1950})), "meter-test");
    render(
      <VirtualMeterProvider accountScope="meter-test">
        <VirtualSmartMeterPage />
      </VirtualMeterProvider>,
    );

    // Header and WebSocket status
    expect(screen.getByRole("heading", { name: "Virtual Smart Meter" })).toBeInTheDocument();
    expect(screen.getByText(/WebSocket:/i)).toBeInTheDocument();

    // All 15 household appliances rendered
    for (const app of devices) {
      expect(screen.getByText(app.name)).toBeInTheDocument();
    }

    // Toggle Air Conditioner ON -> switches from OFF to ON and updates total load
    const acToggle = screen.getByRole("switch", { name: "Toggle Air Conditioner" });
    expect(acToggle).toHaveAttribute("aria-checked", "false");
    fireEvent.click(acToggle);
    expect(acToggle).toHaveAttribute("aria-checked", "true");
    expect(screen.getByText("1950 W")).toBeInTheDocument();

    // Stop Simulation & Start Simulation footer controls
    const startBtn = screen.getByRole("button", { name: /Start Simulation/i });
    const stopBtn = screen.getByRole("button", { name: /Stop Simulation/i });
    expect(startBtn).toBeDisabled();
    expect(stopBtn).toBeEnabled();

    fireEvent.click(stopBtn);
    expect(screen.getByText(/Simulation stopped/i)).toBeInTheDocument();
    expect(startBtn).toBeEnabled();

    fireEvent.click(startBtn);
    expect(screen.getByText(/Transmitting readings every/i)).toBeInTheDocument();

    vi.unstubAllGlobals();
  });
});
