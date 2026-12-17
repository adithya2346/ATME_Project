import { describe, expect, it } from "vitest";
import {
  calculateItemDailyKwh,
  calculateMonthlyAndAnnualKwh,
  summarizeInventory,
  validateDraftInputs,
} from "../../features/myAppliances/validation";

describe("Stages B & D: Validation & Conservative Energy Estimation", () => {
  it("calculates kWh/day = ratedPowerW * quantity * dailyUsageHours / 1000 plus 30d/365d estimates cleanly", () => {
    expect(
      calculateItemDailyKwh({
        catalogueId: "basic-refrigerator",
        quantity: 1,
        roomId: "kitchen",
        ratedPowerW: 1000,
        dailyUsageHours: 2,
      })
    ).toBe(2);

    expect(calculateMonthlyAndAnnualKwh(2)).toEqual({
      monthlyKwh: 60,
      annualKwh: 730,
    });

    expect(
      calculateItemDailyKwh({
        catalogueId: "basic-ceiling-fan",
        quantity: 3,
        roomId: "drawing-room",
        ratedPowerW: 75,
        dailyUsageHours: 8,
      })
    ).toBeCloseTo(1.8, 6);
  });

  it("returns null and excludes items missing either power or hours without coercing missing values to 0", () => {
    const missingHours = {
      catalogueId: "basic-refrigerator",
      quantity: 1,
      roomId: "kitchen" as const,
      ratedPowerW: 200,
    };
    const missingPower = {
      catalogueId: "basic-television",
      quantity: 1,
      roomId: "drawing-room" as const,
      dailyUsageHours: 4,
    };
    const validAc = {
      catalogueId: "luxury-air-conditioner",
      quantity: 2,
      roomId: "bedroom" as const,
      ratedPowerW: 1500,
      dailyUsageHours: 6,
    };

    expect(calculateItemDailyKwh(missingHours)).toBeNull();
    expect(calculateItemDailyKwh(missingPower)).toBeNull();

    const summary = summarizeInventory([missingHours, missingPower, validAc]);
    expect(summary).toEqual({
      selectedTypesCount: 3,
      totalQuantity: 4,
      basicSelectedCount: 2,
      luxurySelectedCount: 1,
      includedInEstimateCount: 1,
      excludedMissingInputsCount: 2,
      totalEstimatedDailyKwh: 18,
      totalEstimatedMonthlyKwh: 540,
      totalEstimatedAnnualKwh: 6570,
    });
  });

  it("treats empty optional fields as undefined and rejects invalid inputs without silent coercion", () => {
    const validEmptyOptional = validateDraftInputs("basic-refrigerator", {
      quantityText: "2",
      roomId: "kitchen",
      ratedPowerText: "",
      dailyUsageHoursText: " ",
    });
    expect(validEmptyOptional.errors).toEqual({});
    expect(validEmptyOptional.parsed).toEqual({
      catalogueId: "basic-refrigerator",
      quantity: 2,
      roomId: "kitchen",
    });
    expect("ratedPowerW" in (validEmptyOptional.parsed ?? {})).toBe(false);
    expect("dailyUsageHours" in (validEmptyOptional.parsed ?? {})).toBe(false);

    // Zero / fractional / out-of-range quantity rejected
    for (const badQty of ["0", "-2", "1.5", "100", "abc", ""]) {
      const res = validateDraftInputs("basic-laptop", {
        quantityText: badQty,
        roomId: "study-room",
        ratedPowerText: "",
        dailyUsageHoursText: "",
      });
      expect(res.parsed).toBeNull();
      expect(res.errors.quantity).toBeTruthy();
    }

    // Negative, NaN, or oversized rated power rejected
    for (const badPower of ["-1", "100001", "NaN", "watts"]) {
      const res = validateDraftInputs("basic-laptop", {
        quantityText: "1",
        roomId: "study-room",
        ratedPowerText: badPower,
        dailyUsageHoursText: "4",
      });
      expect(res.parsed).toBeNull();
      expect(res.errors.ratedPowerW).toBeTruthy();
    }

    // Negative or >24 hours rejected
    for (const badHours of ["-0.5", "24.1", "abc"]) {
      const res = validateDraftInputs("basic-laptop", {
        quantityText: "1",
        roomId: "study-room",
        ratedPowerText: "65",
        dailyUsageHoursText: badHours,
      });
      expect(res.parsed).toBeNull();
      expect(res.errors.dailyUsageHours).toBeTruthy();
    }
  });
});
