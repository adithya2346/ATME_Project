import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import SettingsPage from "../pages/SettingsPage";
import { api, V1Building } from "../lib/api";

const B1: V1Building = {
  building_id: "B1",
  organization_id: "org1",
  display_name: "Tower One",
  building_category: "Commercial",
  building_subcategory: null,
  timezone: "UTC",
  floor_area_m2: 1000,
  model_applicable: true,
  forecasting_level: 2,
  history_hours: 200,
};

const B2: V1Building = {
  ...B1,
  building_id: "B2",
  display_name: "Plant Two",
};

describe("SettingsPage tariff persistence & reload guard (Task 16)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("disables Save until loaded, populates saved tariff, and reloads on building change", async () => {
    let resolveFirst!: (val: { tariffs: Array<Record<string, unknown>> }) => void;
    const firstPromise = new Promise<{ tariffs: Array<Record<string, unknown>> }>((r) => {
      resolveFirst = r;
    });

    const spy = vi
      .spyOn(api, "getTariffs")
      .mockReturnValueOnce(firstPromise)
      .mockResolvedValueOnce({
        tariffs: [
          {
            id: "tariff_B1",
            building_id: "B1",
            tariff_type: "tou",
            currency: "USD",
            flat_rate_per_kwh: 12.5,
            peak_rate_per_kwh: 18.0,
            offpeak_rate_per_kwh: 7.5,
            carbon_factor_kg_per_kwh: 0.45,
          },
          {
            id: "tariff_B2",
            building_id: "B2",
            tariff_type: "flat",
            currency: "EUR",
            flat_rate_per_kwh: 9.2,
            peak_rate_per_kwh: null,
            offpeak_rate_per_kwh: null,
            carbon_factor_kg_per_kwh: 0.32,
          },
        ],
      });

    const { rerender } = render(
      <SettingsPage
        token="tok"
        user={{ id: "u", email: "u@e.test", full_name: "U", org_id: "org1", role: "owner" }}
        selectedBuilding={B1}
        tariffs={[]}
        onRefreshAll={vi.fn()}
      />
    );

    const saveBtn = screen.getByRole("button", { name: /Save Tariff Schedule/i });
    expect(saveBtn).toBeDisabled();

    resolveFirst({
      tariffs: [
        {
          id: "tariff_B1",
          building_id: "B1",
          tariff_type: "tou",
          currency: "USD",
          flat_rate_per_kwh: 12.5,
          peak_rate_per_kwh: 18.0,
          offpeak_rate_per_kwh: 7.5,
          carbon_factor_kg_per_kwh: 0.45,
        },
      ],
    });

    await waitFor(() => expect(saveBtn).toBeEnabled());
    expect(screen.getByLabelText(/Currency/i)).toHaveValue("USD");
    expect(screen.getByLabelText(/Flat Rate/i)).toHaveValue(12.5);
    expect(screen.getByLabelText(/^Peak Rate/i)).toHaveValue(18.0);
    expect(screen.getByLabelText(/^Off-Peak Rate/i)).toHaveValue(7.5);

    rerender(
      <SettingsPage
        token="tok"
        user={{ id: "u", email: "u@e.test", full_name: "U", org_id: "org1", role: "owner" }}
        selectedBuilding={B2}
        tariffs={[]}
        onRefreshAll={vi.fn()}
      />
    );

    await waitFor(() => expect(spy).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.getByLabelText(/Currency/i)).toHaveValue("EUR"));
    expect(screen.getByLabelText(/Flat Rate/i)).toHaveValue(9.2);
  });

  it("keeps Save disabled and displays error if tariff load fails", async () => {
    vi.spyOn(api, "getTariffs").mockRejectedValueOnce(new Error("Tariff DB unreachable"));
    render(
      <SettingsPage
        token="tok"
        user={{ id: "u", email: "u@e.test", full_name: "U", org_id: "org1", role: "owner" }}
        selectedBuilding={B1}
        tariffs={[]}
        onRefreshAll={vi.fn()}
      />
    );
    expect(await screen.findByText(/Tariff DB unreachable/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Save Tariff Schedule/i })).toBeDisabled();
  });
});
