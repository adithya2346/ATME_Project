import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { VirtualMeterProvider } from "../../context/VirtualMeterContext";
import {
  DeviceControls,
  DeviceGrid,
} from "../../features/myAppliances/components/DeviceControls";
import { loadMyAppliancesFromStorage } from "../../features/myAppliances/storage";

it("shares configured groups, virtual switches and warnings without auto-shutoff", () => {
  const view = render(
    <VirtualMeterProvider accountScope="shared-test">
      <DeviceControls />
      <section aria-label="Meter view">
        <DeviceGrid />
      </section>
    </VirtualMeterProvider>,
  );
  const home = within(screen.getByLabelText("Virtual appliance controls"));
  const meter = within(screen.getByLabelText("Meter view"));
  expect(meter.queryByRole("switch")).toBeNull();
  fireEvent.click(home.getByText("Add appliance"));
  const form = within(screen.getByRole("dialog"));
  fireEvent.change(form.getByLabelText("Name"), {
    target: { value: "Studio fans" },
  });
  fireEvent.change(form.getByLabelText("Rated watts each"), {
    target: { value: "65" },
  });
  fireEvent.change(form.getByLabelText("Limit each (W)"), {
    target: { value: "60" },
  });
  fireEvent.change(form.getByLabelText("Quantity"), { target: { value: "2" } });
  fireEvent.click(form.getByText("Save appliance"));
  expect(loadMyAppliancesFromStorage("shared-test").items[0]).toMatchObject({
    displayName: "Studio fans",
    ratedPowerW: 65,
    limitW: 60,
    quantity: 2,
  });
  fireEvent.click(home.getByRole("switch"));
  expect(meter.getByText("130 W")).toBeVisible();
  expect(meter.getByText(/Above limit/)).toBeVisible();
  expect(meter.getByRole("switch")).toHaveAttribute("aria-checked", "true");
  fireEvent.click(home.getByRole("button", { name: "Configure Studio fans" }));
  fireEvent.change(screen.getByLabelText("Rated watts each"), {
    target: { value: "75" },
  });
  fireEvent.click(screen.getByText("Save changes"));
  expect(meter.getByText("150 W")).toBeVisible();
  fireEvent.click(meter.getByRole("switch"));
  expect(home.getByRole("switch")).toHaveAttribute("aria-checked", "false");
  fireEvent.click(home.getByRole("button", { name: "Delete Studio fans" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByText("Remove"));
  expect(meter.queryByRole("switch")).toBeNull();
  expect(loadMyAppliancesFromStorage("shared-test").items).toEqual([]);
  view.unmount();
});
