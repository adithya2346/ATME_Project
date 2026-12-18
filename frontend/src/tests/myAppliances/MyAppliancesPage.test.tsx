import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { VirtualMeterProvider } from "../../context/VirtualMeterContext";
import InventoryScreen from "../../pages/MyAppliancesPage";
import { MY_APPLIANCES_STORAGE_KEY } from "../../features/myAppliances/storage";
import { ALL_NAV } from "../../lib/navigation";

function MyAppliancesPage({ accountScope }: { accountScope?: string }) {
  return (
    <VirtualMeterProvider accountScope={accountScope}>
      <InventoryScreen />
    </VirtualMeterProvider>
  );
}

describe("MyAppliancesPage Checkbox Grid & Reference Wattage Workflow", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders all 50 appliances without accordions/dropdowns, updates counts & reference load live, confirms wattages explicitly, and persists", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const confirmSpy = vi.spyOn(window, "confirm");

    const { unmount } = render(<MyAppliancesPage />);

    // Single semantic h1 and zero network calls
    expect(screen.getByRole("heading", { level: 1, name: "My Appliances" })).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();

    // Container heading, browser-only notice, and both sections visible directly without dropdowns/accordions
    expect(screen.getByRole("heading", { level: 2, name: "Select Your Home Appliances" })).toBeInTheDocument();
    expect(screen.getByText(/Saved in this browser only — not synced to any account or cloud\./i)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 3, name: "Basic Appliances (30)" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 3, name: "Luxury Appliances (20)" })).toBeInTheDocument();

    const browserSection = screen.getByLabelText("Select Your Home Appliances");
    const allCheckboxes = within(browserSection).getAllByRole("checkbox");
    expect(allCheckboxes).toHaveLength(50);

    // Initially 0 selected and 0 W reference load (Extension Board also lists 0 W)
    expect(within(browserSection).getByText("50")).toBeInTheDocument();
    expect(within(browserSection).getAllByText("0 W").length).toBeGreaterThanOrEqual(2);

    // Multi-select Refrigerator (150 W) and Air Conditioner (1,500 W)
    const fridgeBox = within(browserSection).getByRole("checkbox", { name: /Refrigerator/i }) as HTMLInputElement;
    const acBox = within(browserSection).getByRole("checkbox", { name: /Air Conditioner/i }) as HTMLInputElement;
    fireEvent.click(fridgeBox);
    fireEvent.click(acBox);
    expect(fridgeBox.checked).toBe(true);
    expect(acBox.checked).toBe(true);

    // Reference load updates to 1,650 W AND remains unconfirmed (needs power and hours) until confirmed
    expect(within(browserSection).getByText("1,650 W")).toBeInTheDocument();
    const summarySection = screen.getByLabelText("My Home Inventory Summary");
    expect(within(summarySection).getByText(/2 selected appliances are excluded because they need power and hours\./i)).toBeInTheDocument();

    // Edit Refrigerator -> verify quantity validation, Use ref helper, and hours estimate (2.00 / 60.00 / 730.00 kWh)
    fireEvent.click(within(browserSection).getByRole("button", { name: "Edit Refrigerator" }));
    const qtyInput = screen.getByLabelText(/Quantity \(1/i);
    fireEvent.change(qtyInput, { target: { value: "-5" } });
    expect(await screen.findByText(/whole positive integer/i)).toBeInTheDocument();

    fireEvent.change(qtyInput, { target: { value: "1" } });
    expect(screen.getByRole("button", { name: /Use ref \(150 W\)/i })).toBeInTheDocument();
    const powerInput = screen.getByLabelText(/Rated power \(W\)/i);
    const hoursInput = screen.getByLabelText(/Daily usage \(hours\/day\)/i);
    fireEvent.change(powerInput, { target: { value: "1000" } });
    fireEvent.change(hoursInput, { target: { value: "2" } });

    expect(
      within(summarySection).getAllByText(/Estimated energy consumption — based on user-provided information/i).length,
    ).toBeGreaterThanOrEqual(1);
    expect(within(summarySection).getAllByText(/2\.00/).length).toBeGreaterThanOrEqual(1);
    expect(within(summarySection).getAllByText(/60\.00/).length).toBeGreaterThanOrEqual(1);
    expect(within(summarySection).getAllByText(/730\.00/).length).toBeGreaterThanOrEqual(1);
    expect(within(summarySection).getByText(/1 selected appliance is excluded because it needs power and hours\./i)).toBeInTheDocument();

    // Explicit reference-wattage confirmation applies reference W (1,500 W) to Air Conditioner via in-app modal
    fireEvent.click(within(browserSection).getByRole("button", { name: /Confirm Reference Wattages/i }));
    const confirmModal = screen.getByRole("dialog");
    expect(confirmModal).toHaveTextContent(/not measured telemetry/i);
    fireEvent.click(within(confirmModal).getByRole("button", { name: /Confirm & Apply/i }));
    expect(within(browserSection).queryByRole("button", { name: /Confirm Reference Wattages/i })).toBeNull();

    // Stage E Monitoring Readiness: Not connected badge, Coming later text, no ON/OFF switches in inventory summary
    const readinessBox = within(summarySection).getByLabelText("Device monitoring readiness");
    expect(readinessBox).toHaveTextContent(/Coming later — requires a connected device and backend integration/i);
    expect(within(summarySection).getAllByText("Not connected").length).toBeGreaterThanOrEqual(2);
    expect(within(summarySection).queryByRole("switch")).toBeNull();

    // Persistence across remount
    expect(localStorage.getItem(MY_APPLIANCES_STORAGE_KEY)).toBeTruthy();
    unmount();
    render(<MyAppliancesPage />);

    const remountedSummary = screen.getByLabelText("My Home Inventory Summary");
    expect(await within(remountedSummary).findByText("Refrigerator")).toBeInTheDocument();
    expect(within(remountedSummary).getByText("Air Conditioner")).toBeInTheDocument();

    // Select All selects all 50, Clear Selection opens confirmation modal and clears cleanly
    const remountedBrowser = screen.getByLabelText("Select Your Home Appliances");
    fireEvent.click(within(remountedBrowser).getByRole("button", { name: /Select All/i }));
    expect(within(remountedBrowser).getByText("30 selected")).toBeInTheDocument();
    expect(within(remountedBrowser).getByText("20 selected")).toBeInTheDocument();

    fireEvent.click(within(remountedBrowser).getByRole("button", { name: /Clear Selection/i }));
    const clearDialog = screen.getByRole("dialog");
    expect(within(clearDialog).getByText(/Clear all selected appliances\?/i)).toBeInTheDocument();
    fireEvent.click(within(clearDialog).getByRole("button", { name: "Clear All" }));
    await waitFor(() => {
      expect(screen.getByText("No appliances added to your home yet")).toBeInTheDocument();
    });
    expect(confirmSpy).not.toHaveBeenCalled();
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("maintains Basic-before-Luxury section ordering and accessible labels on all form controls", () => {
    render(<MyAppliancesPage />);

    const basicSection = screen.getByTestId("category-section-basic");
    const luxurySection = screen.getByTestId("category-section-luxury");
    expect(basicSection.compareDocumentPosition(luxurySection) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    const unlabeled = Array.from(document.querySelectorAll("input, select, textarea")).filter((el) => {
      const aria = el.getAttribute("aria-label") || el.getAttribute("aria-labelledby");
      const wrapped = el.closest("label");
      const byFor = el.id ? document.querySelector(`label[for="${el.id}"]`) : null;
      return !aria && !wrapped && !byFor;
    });
    expect(unlabeled).toEqual([]);
  });

  it("isolates inventory across authenticated users on a shared browser and keeps Circuit NILM navigation intact", () => {
    const nilmNav = ALL_NAV.find((i) => i.key === "appliances");
    const myAppNav = ALL_NAV.find((i) => i.key === "myAppliances");
    expect(nilmNav?.label).toBe("Circuit NILM");
    expect(myAppNav?.label).toBe("My Appliances");

    const { rerender } = render(<MyAppliancesPage accountScope="org1:user1" />);
    const browserSection = screen.getByLabelText("Select Your Home Appliances");
    fireEvent.click(within(browserSection).getByRole("checkbox", { name: /Television/i }));
    expect(within(screen.getByLabelText("My Home Inventory Summary")).getByText("Television")).toBeInTheDocument();

    // Switching account on the same shared browser must NOT expose User 1's Television to User 2
    rerender(<MyAppliancesPage accountScope="org2:user2" />);
    expect(screen.getByText("No appliances added to your home yet")).toBeInTheDocument();

    // Switching back restores User 1's selection
    rerender(<MyAppliancesPage accountScope="org1:user1" />);
    expect(within(screen.getByLabelText("My Home Inventory Summary")).getByText("Television")).toBeInTheDocument();
  });
});
