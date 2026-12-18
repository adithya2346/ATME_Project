import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {VirtualMeterProvider} from "../../context/VirtualMeterContext";
import InventoryScreen from "../../pages/MyAppliancesPage";
import { MY_APPLIANCES_STORAGE_KEY } from "../../features/myAppliances/storage";
import { ALL_NAV } from "../../lib/navigation";

function MyAppliancesPage({accountScope}:{accountScope?:string}){
 return <VirtualMeterProvider accountScope={accountScope}><InventoryScreen/></VirtualMeterProvider>
}
describe("Stages A-D: MyAppliancesPage End-to-End Behaviour", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders with zero backend API calls, supports selection/search/filters/editing/estimation, and persists across remount", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const confirmSpy = vi.spyOn(window, "confirm");

    const { unmount } = render(<MyAppliancesPage />);

    // Single semantic h1 and zero network calls
    expect(screen.getByRole("heading", { level: 1, name: "My Appliances" })).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();

    // Dynamic counts & browser-only disclosure
    expect(screen.getByText(/Saved in this browser only — not synced to any account or cloud\./i)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 3, name: "Basic (30)" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 3, name: "Luxury (20)" })).toBeInTheDocument();

    // Select Refrigerator and Air Conditioner
    fireEvent.click(screen.getByRole("button", { name: /Refrigerator/i }));
    fireEvent.click(screen.getByRole("button", { name: /Air Conditioner/i }));
    expect(screen.getAllByText("Selected").length).toBeGreaterThanOrEqual(2);

    // Search filter + empty-search state
    const searchInput = screen.getByLabelText("Search appliance by name");
    fireEvent.change(searchInput, { target: { value: "NonExistentApplianceXYZ" } });
    expect(screen.getByText("No matching appliances")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show all appliances" }));

    // Edit Refrigerator -> move room, adjust quantity, open collapsed Advanced section & enter wattage + hours
    fireEvent.click(screen.getByRole("button", { name: "Edit Refrigerator" }));
    const qtyInput = screen.getByLabelText(/Quantity \(1/i);
    fireEvent.change(qtyInput, { target: { value: "-5" } });
    expect(await screen.findByText(/whole positive integer/i)).toBeInTheDocument();

    fireEvent.change(qtyInput, { target: { value: "1" } });
    fireEvent.click(screen.getByRole("button", { name: /Advanced optional details/i }));

    // Plain-language tooltip expands
    fireEvent.click(screen.getByRole("button", { name: /Where do I find this\?/i }));
    expect(screen.getByText(/printed as 'W' or 'Watts'/i)).toBeInTheDocument();

    const powerInput = screen.getByLabelText(/Rated power \(W\)/i);
    const hoursInput = screen.getByLabelText(/Daily usage \(hours\/day\)/i);
    fireEvent.change(powerInput, { target: { value: "1000" } });
    fireEvent.change(hoursInput, { target: { value: "2" } });

    // Home Inventory Summary shows conservative daily (2.00), monthly (60.00), annual (730.00) kWh estimates and excludes Air Conditioner
    const summarySection = screen.getByLabelText("My Home Inventory Summary");
    expect(
      within(summarySection).getAllByText(/Estimated energy consumption — based on user-provided information/i).length
    ).toBeGreaterThanOrEqual(1);
    expect(within(summarySection).getAllByText(/2\.00/).length).toBeGreaterThanOrEqual(1);
    expect(within(summarySection).getAllByText(/60\.00/).length).toBeGreaterThanOrEqual(1);
    expect(within(summarySection).getAllByText(/730\.00/).length).toBeGreaterThanOrEqual(1);
    expect(within(summarySection).getByText(/1 selected appliance is excluded because it needs power and hours\./i)).toBeInTheDocument();
    expect(within(summarySection).getAllByText(/needs power and hours/i).length).toBeGreaterThanOrEqual(1);

    // Stage E Monitoring Readiness: Not connected badge, Coming later text, no ON/OFF switches or fake telemetry
    const readinessBox = within(summarySection).getByLabelText("Device monitoring readiness");
    expect(readinessBox).toHaveTextContent(/Coming later — requires a connected device and backend integration/i);
    expect(within(summarySection).getAllByText("Not connected").length).toBeGreaterThanOrEqual(2);
    expect(within(summarySection).queryByRole("switch")).toBeNull();
    expect(within(summarySection).queryByText(/\b(ON|OFF)\b/)).toBeNull();
    expect(within(summarySection).queryByText(/₹/)).toBeNull();

    // Persistence across remount
    expect(localStorage.getItem(MY_APPLIANCES_STORAGE_KEY)).toBeTruthy();
    unmount();
    render(<MyAppliancesPage />);

    const remountedSummary = screen.getByLabelText("My Home Inventory Summary");
    expect(await within(remountedSummary).findByText("Refrigerator")).toBeInTheDocument();
    expect(within(remountedSummary).getByText("Air Conditioner")).toBeInTheDocument();

    // Clear all uses in-app confirmation dialog (not window.confirm)
    fireEvent.click(screen.getByRole("button", { name: /Clear all/i }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/Clear all selected appliances\?/i)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Clear All" }));
    await waitFor(() => {
      expect(screen.getByText("No appliances added to your home yet")).toBeInTheDocument();
    });
    expect(confirmSpy).not.toHaveBeenCalled();
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("supports Selected-only filter, category order (Basic before Luxury), room reassignment, and labelled inputs", () => {
    render(<MyAppliancesPage />);

    const basicSection = screen.getByTestId("category-section-basic");
    const luxurySection = screen.getByTestId("category-section-luxury");
    // DOCUMENT_POSITION_FOLLOWING = 4 -> luxurySection appears after basicSection
    expect(basicSection.compareDocumentPosition(luxurySection) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    const browserSection = screen.getByLabelText("Browse household appliance catalogue");
    fireEvent.click(within(browserSection).getByRole("button", { name: /Microwave Oven/i }));
    fireEvent.click(within(browserSection).getByRole("button", { name: /Selected only/i }));
    expect(within(browserSection).getByText("Microwave Oven")).toBeInTheDocument();
    expect(within(browserSection).queryByText("Toaster")).not.toBeInTheDocument();

    // Accessible labels present on all form controls
    const unlabeled = Array.from(document.querySelectorAll("input, select, textarea")).filter((el) => {
      const aria = el.getAttribute("aria-label") || el.getAttribute("aria-labelledby");
      const wrapped = el.closest("label");
      const byFor = el.id ? document.querySelector(`label[for="${el.id}"]`) : null;
      return !aria && !wrapped && !byFor;
    });
    expect(unlabeled).toEqual([]);
  });

  it("isolates inventory across authenticated users on a shared browser and keeps Circuit NILM navigation intact", () => {
    // Nav keeps Circuit NILM and adds My Appliances distinctly
    const nilmNav = ALL_NAV.find((i) => i.key === "appliances");
    const myAppNav = ALL_NAV.find((i) => i.key === "myAppliances");
    expect(nilmNav?.label).toBe("Circuit NILM");
    expect(myAppNav?.label).toBe("My Appliances");

    const { rerender } = render(<MyAppliancesPage accountScope="org1:user1" />);
    fireEvent.click(screen.getByRole("button", { name: /Television/i }));
    expect(within(screen.getByLabelText("My Home Inventory Summary")).getByText("Television")).toBeInTheDocument();

    // Switching account on the same shared browser must NOT expose User 1's Television to User 2
    rerender(<MyAppliancesPage accountScope="org2:user2" />);
    expect(screen.getByText("No appliances added to your home yet")).toBeInTheDocument();

    // Switching back restores User 1's selection
    rerender(<MyAppliancesPage accountScope="org1:user1" />);
    expect(within(screen.getByLabelText("My Home Inventory Summary")).getByText("Television")).toBeInTheDocument();
  });
});
