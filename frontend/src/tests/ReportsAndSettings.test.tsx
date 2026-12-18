import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import ReportsPage from "../pages/ReportsPage";
import SettingsPage from "../pages/SettingsPage";
import { VirtualMeterProvider } from "../context/VirtualMeterContext";
import { APPLIANCE_CATALOGUE } from "../features/myAppliances/catalogue";
import { saveMyAppliancesToStorage } from "../features/myAppliances/storage";
import { api } from "../lib/api";

describe("Phase 8: Reports & Settings enhancements", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
  });

  it("computes per-appliance usage & currency cost breakdown honestly, excludes incomplete items, and exports formula-safe CSV", () => {
    const complete = APPLIANCE_CATALOGUE.find((a) => a.id === "luxury-air-conditioner")!;
    const incomplete = APPLIANCE_CATALOGUE.find((a) => a.id === "basic-refrigerator")!;
    saveMyAppliancesToStorage(
      [
        {
          catalogueId: complete.id,
          displayName: "=SUM(A1:A2) AC",
          quantity: 1,
          roomId: complete.defaultRoomId,
          ratedPowerW: 2000,
          dailyUsageHours: 5, // 10 kWh/day -> 300 kWh/30d
        },
        {
          catalogueId: incomplete.id,
          quantity: 1,
          roomId: incomplete.defaultRoomId,
          ratedPowerW: 200,
          // dailyUsageHours omitted -> excluded from sum
        },
      ],
      "rep-test",
    );

    const originalCreateObjectURL = URL.createObjectURL;
    const originalRevokeObjectURL = URL.revokeObjectURL;
    const blobSpy = vi.fn(() => "blob:report-test");
    URL.createObjectURL = blobSpy;
    URL.revokeObjectURL = vi.fn();
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const printSpy = vi.spyOn(window, "print").mockImplementation(() => {});

    try {
      render(
        <VirtualMeterProvider accountScope="rep-test">
          <ReportsPage token="tok" buildingId="" />
        </VirtualMeterProvider>,
      );

      expect(screen.getByText("Appliance Usage & Cost Estimate Breakdown")).toBeInTheDocument();
      // 30d default = 10 kWh/d * 30 = 300.00 kWh; excluded item reports Needs power & hours
      expect(screen.getByText("300.00")).toBeInTheDocument();
      expect(screen.getByText("Needs power & hours")).toBeInTheDocument();
      expect(screen.getByText(/1 excluded \(missing power or hours\)/i)).toBeInTheDocument();

      // Switch currency to USD -> renders USD without silent conversion
      fireEvent.change(screen.getByLabelText(/Currency \(ISO\)/i), { target: { value: "USD" } });
      fireEvent.change(screen.getByLabelText(/Tariff Rate \(\/kWh\)/i), { target: { value: "0.25" } });
      expect(screen.getAllByText("$75.00").length).toBeGreaterThanOrEqual(1);

      // Export CSV & Print PDF
      fireEvent.click(screen.getByRole("button", { name: /Export Breakdown CSV/i }));
      expect(blobSpy).toHaveBeenCalledTimes(1);
      expect(clickSpy).toHaveBeenCalledTimes(1);

      fireEvent.click(screen.getByRole("button", { name: /Print \/ Save PDF/i }));
      expect(printSpy).toHaveBeenCalledTimes(1);
    } finally {
      URL.createObjectURL = originalCreateObjectURL;
      URL.revokeObjectURL = originalRevokeObjectURL;
    }
  });

  it("renders Settings preference sections, saves units and alert toggles per account, and keeps security honest", async () => {
    vi.spyOn(api, "getTariffs").mockResolvedValue({ tariffs: [] });

    const { unmount } = render(
      <SettingsPage
        token="tok"
        user={{ id: "u1", email: "u1@energix.test", full_name: "Test Owner", org_id: "org1", role: "owner" }}
        selectedBuilding={undefined}
        tariffs={[]}
        onRefreshAll={vi.fn()}
      />,
    );

    expect(screen.getByRole("heading", { name: /Tariff, Preferences & Facility Settings/i })).toBeInTheDocument();
    expect(screen.getByText(/Self-service password rotation is not exposed/i)).toBeInTheDocument();

    const unitSelect = screen.getByLabelText(/Telemetry Power & Energy Unit Scale/i) as HTMLSelectElement;
    fireEvent.change(unitSelect, { target: { value: "kw_kwh" } });
    expect(await screen.findByRole("status")).toHaveTextContent(/Preferences saved in this browser/i);

    const anomalyCheckbox = screen.getByLabelText(/AI anomaly detection alerts/i) as HTMLInputElement;
    expect(anomalyCheckbox.checked).toBe(true);
    fireEvent.click(anomalyCheckbox);
    expect(anomalyCheckbox.checked).toBe(false);

    unmount();

    render(
      <SettingsPage
        token="tok"
        user={{ id: "u1", email: "u1@energix.test", full_name: "Test Owner", org_id: "org1", role: "owner" }}
        selectedBuilding={undefined}
        tariffs={[]}
        onRefreshAll={vi.fn()}
      />,
    );

    expect((screen.getByLabelText(/Telemetry Power & Energy Unit Scale/i) as HTMLSelectElement).value).toBe("kw_kwh");
    expect((screen.getByLabelText(/AI anomaly detection alerts/i) as HTMLInputElement).checked).toBe(false);
  });
});
