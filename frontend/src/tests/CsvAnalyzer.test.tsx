import { afterEach, describe, expect, it, vi } from "vitest";
import { analyzeCsvText, MAX_CSV_BYTES, MAX_CSV_ROWS } from "../lib/csvAnalyzer";
import { inspectCsvFile } from "../lib/csvPreview";
import { fireEvent, render, screen } from "@testing-library/react";
import EnergyIntelligencePage from "../pages/EnergyIntelligencePage";
import { LocationWeatherProvider } from "../context/LocationWeatherContext";

describe("Phase 7: CSV analyzer & data-quality contract", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("computes duplicates, missing values, gaps, sampling interval, and UTC span accurately via Papa Parse", () => {
    const csv = [
      '"timestamp_utc","energy_kwh","note"',
      '"2026-01-01T00:00:00Z","1.20","baseline, meter A"',
      '"2026-01-01T01:00:00Z","1.35","normal"',
      '"2026-01-01T01:00:00Z","1.40","duplicate ts"',
      '"2026-01-01T02:00:00Z","","missing kwh"',
      '"2026-01-01T05:00:00Z","1.80","3h gap"',
    ].join("\n");

    const res = analyzeCsvText(csv, "campus_meter.csv", csv.length);
    expect(res.valid).toBe(true);
    expect(res.rowCount).toBe(5);
    expect(res.detectedTimestampCol).toBe("timestamp_utc");
    expect(res.detectedValueCol).toBe("energy_kwh");
    expect(res.detectedValueUnit).toBe("kWh");
    expect(res.quality).toEqual({
      validRows: 3,
      missingValues: 1,
      invalidTimestamps: 0,
      negativeValues: 0,
      duplicateTimestamps: 1,
      gapCount: 1,
      samplingIntervalSeconds: 3600,
      startUtc: "2026-01-01T00:00:00Z",
      endUtc: "2026-01-01T05:00:00Z",
      parsedVia: "main-thread",
    });
    expect(res.previewRows[0].note).toBe("baseline, meter A");
  });

  it("supports paired Date + Time columns and W/kW units", () => {
    const csv = [
      "Date,Time,global_active_power",
      "2026-02-01,00:00:00,2.1",
      "2026-02-01,00:01:00,2.3",
      "2026-02-01,00:02:00,2.0",
    ].join("\n");

    const res = analyzeCsvText(csv, "uci_sample.csv", csv.length);
    expect(res.valid).toBe(true);
    expect(res.detectedTimestampCol).toBe("Date + Time");
    expect(res.detectedValueCol).toBe("global_active_power");
    expect(res.detectedValueUnit).toBe("kW");
    expect(res.quality?.samplingIntervalSeconds).toBe(60);
  });

  it("rejects coarser-than-hourly cadence (> 3600s), negative values, oversized bytes, and excessive rows", () => {
    const dailyCsv = [
      "timestamp_utc,energy_kwh",
      "2026-01-01T00:00:00Z,22.0",
      "2026-01-02T00:00:00Z,24.0",
      "2026-01-03T00:00:00Z,21.5",
    ].join("\n");
    const daily = analyzeCsvText(dailyCsv, "daily.csv", dailyCsv.length);
    expect(daily.valid).toBe(false);
    expect(daily.error).toMatch(/Hourly or finer data is required/i);

    const negCsv = [
      "timestamp_utc,kwh",
      "2026-01-01T00:00:00Z,1.2",
      "2026-01-01T01:00:00Z,-0.5",
    ].join("\n");
    const neg = analyzeCsvText(negCsv, "neg.csv", negCsv.length);
    expect(neg.valid).toBe(false);
    expect(neg.error).toMatch(/cannot contain negative readings/i);

    const tooBig = analyzeCsvText("timestamp_utc,kwh\n", "huge.csv", MAX_CSV_BYTES + 1);
    expect(tooBig.valid).toBe(false);
    expect(tooBig.error).toMatch(/5 MB/);

    const hugeRows = ["timestamp_utc,kwh", ...Array.from({ length: MAX_CSV_ROWS + 1 }, (_, i) => `2026-01-01T00:00:00Z,${i}`)].join("\n");
    const rowLimit = analyzeCsvText(hugeRows, "many.csv", 1024);
    expect(rowLimit.valid).toBe(false);
    expect(rowLimit.error).toMatch(/120,000/);
  });

  it("routes large CSV parsing through Web Worker when available", async () => {
    const terminateMock = vi.fn();
    class FakeWorker {
      onmessage: ((e: MessageEvent) => void) | null = null;
      onerror: ((e: ErrorEvent) => void) | null = null;
      terminate = terminateMock;
      postMessage(payload: { text: string; filename: string; fileSizeBytes: number }) {
        const parsed = analyzeCsvText(payload.text, payload.filename, payload.fileSizeBytes, "worker");
        setTimeout(() => {
          this.onmessage?.({ data: parsed } as MessageEvent);
        }, 0);
      }
    }
    vi.stubGlobal("Worker", FakeWorker);

    const csvText = "timestamp_utc,kwh\n2026-01-01T00:00:00Z,1.1\n2026-01-01T01:00:00Z,1.4\n";
    const file = new File([csvText], "worker_meter.csv", { type: "text/csv" });
    Object.defineProperty(file, "text", { value: async () => csvText });

    const out = await inspectCsvFile(file, { forceWorker: true });
    expect(out.valid).toBe(true);
    expect(out.quality?.parsedVia).toBe("worker");
    expect(terminateMock).toHaveBeenCalledTimes(1);
  });

  it("renders Client Data-Quality Report and supports Clear CSV in EnergyIntelligencePage", async () => {
    render(
      <LocationWeatherProvider token="tok-csv">
        <EnergyIntelligencePage token="tok-csv" defaultFullName="Deekshith G" defaultEmail="deekshith@energix.test" />
      </LocationWeatherProvider>,
    );

    const input = screen.getByLabelText("Upload electricity CSV") as HTMLInputElement;
    const csv = [
      "timestamp_utc,energy_kwh",
      "2026-01-01T00:00:00Z,1.2",
      "2026-01-01T01:00:00Z,1.5",
      "2026-01-01T01:00:00Z,1.5",
      "2026-01-01T03:00:00Z,1.7",
    ].join("\n");
    const f = new File([csv], "quality_test.csv", { type: "text/csv" });
    Object.defineProperty(f, "text", { value: async () => csv });
    fireEvent.change(input, { target: { files: [f] } });

    expect(await screen.findByText(/Client Data-Quality Report/i)).toBeInTheDocument();
    expect(screen.getByText("Validated")).toBeInTheDocument();
    expect(screen.getByText("1 hour (3,600s)")).toBeInTheDocument();
    expect(screen.getByText("Duplicate Timestamps")).toBeInTheDocument();
    expect(screen.getByText("Time Gaps")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Clear CSV/i }));
    expect(screen.queryByText(/Client Data-Quality Report/i)).not.toBeInTheDocument();
  });
});
