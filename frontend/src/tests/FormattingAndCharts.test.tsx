import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { RechartsEnergyChart } from "../components/RechartsEnergyChart";
import { computeMapeBarWidthPct, formatCurrency, formatTimestampWithZone } from "../lib/format";

describe("Formatting, MAPE bar scale, and accessible chart table (F-05, F-07, F-08, F-09)", () => {
  it("normalizes sub-1% and all-zero MAPE bars cleanly without 1.0 clamp distortion", () => {
    expect(computeMapeBarWidthPct(0.4, 0.8)).toBeCloseTo(50, 4);
    expect(computeMapeBarWidthPct(0.8, 0.8)).toBeCloseTo(100, 4);
    expect(computeMapeBarWidthPct(0, 0)).toBe(0);
    expect(computeMapeBarWidthPct(0, 0.5)).toBe(0);
  });

  it("formats INR with Indian grouping and preserves foreign currencies without silent conversion", () => {
    expect(formatCurrency(125000, "INR", 0)).toMatch(/₹\s?1,25,000/);
    const usd = formatCurrency(420.5, "USD", 2);
    expect(usd).toContain("420.50");
    expect(usd).not.toContain("₹");
    expect(formatCurrency(null, "INR")).toBe("Not available");
  });

  it("formats facility-local timezone alongside UTC provenance cleanly", () => {
    const out = formatTimestampWithZone("2026-02-01T00:30:00Z", "Asia/Kolkata");
    expect(out).toContain("Asia/Kolkata");
    expect(out).toContain("06:00");
    expect(out).toContain("00:30 UTC");
  });

  it("toggles an accessible tabular data alternative on RechartsEnergyChart", () => {
    render(
      <RechartsEnergyChart
        data={[
          { t: "2026-02-01T00:00:00Z", actual: 12.5, forecast: null },
          { t: "2026-02-01T01:00:00Z", actual: null, forecast: 14.2 },
        ]}
        title="Test Load Curve"
      />
    );
    const btn = screen.getByRole("button", { name: /View Data Table/i });
    expect(btn).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(btn);
    expect(btn).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("12.50")).toBeInTheDocument();
    expect(screen.getByText("14.20")).toBeInTheDocument();
  });
});
