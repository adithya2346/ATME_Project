import Papa from "papaparse";
import type { CsvClientPreview, CsvDataQualityReport } from "../types/energyAnalysis";

export const MAX_CSV_BYTES = 5 * 1024 * 1024; // 5 MB (matches backend MAX_ANALYZE_CSV_BYTES)
export const MAX_CSV_ROWS = 120_000; // Matches backend MAX_ANALYZE_CSV_ROWS

const TIMESTAMP_CANDIDATES = ["timestamp_utc", "timestamp", "datetime", "time"];
const ENERGY_KWH_CANDIDATES = ["energy_kwh", "kwh", "consumption_kwh", "kwh_consumed"];
const POWER_KW_CANDIDATES = ["global_active_power", "power_kw", "kw"];
const POWER_W_CANDIDATES = ["power_w", "watts", "w", "value"];

function detectValueColumn(lowerMap: Map<string, number>): {
  idx: number | undefined;
  unit: "kWh" | "kW" | "W" | null;
} {
  for (const c of ENERGY_KWH_CANDIDATES) {
    const idx = lowerMap.get(c);
    if (idx !== undefined) return { idx, unit: "kWh" };
  }
  for (const c of POWER_KW_CANDIDATES) {
    const idx = lowerMap.get(c);
    if (idx !== undefined) return { idx, unit: "kW" };
  }
  for (const c of POWER_W_CANDIDATES) {
    const idx = lowerMap.get(c);
    if (idx !== undefined) return { idx, unit: "W" };
  }
  return { idx: undefined, unit: null };
}

function parseTimestampMs(raw: string): number | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  // Normalize space-separated ISO-like timestamps (e.g. "2026-01-01 00:00:00") to UTC if no TZ suffix
  const hasTz = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(trimmed);
  const isoCandidate = /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}/.test(trimmed)
    ? `${trimmed.replace(" ", "T")}${hasTz ? "" : "Z"}`
    : trimmed;
  const ms = Date.parse(isoCandidate);
  return Number.isFinite(ms) ? ms : null;
}

function representativeIntervalSec(values: number[]): number | null {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  // Lower-middle percentile avoids misclassifying a short series with one gap (e.g. [3600, 7200]) as multi-hour cadence
  return sorted[Math.floor((sorted.length - 1) / 2)];
}

export function analyzeCsvText(
  rawText: string,
  filename: string,
  fileSizeBytes: number,
  parsedVia: "worker" | "main-thread" = "main-thread",
): CsvClientPreview {
  const makeQuality = (partial: Partial<CsvDataQualityReport> = {}): CsvDataQualityReport => ({
    validRows: 0,
    missingValues: 0,
    invalidTimestamps: 0,
    negativeValues: 0,
    duplicateTimestamps: 0,
    gapCount: 0,
    samplingIntervalSeconds: null,
    startUtc: null,
    endUtc: null,
    parsedVia,
    ...partial,
  });

  const baseFail = (
    error: string,
    headers: string[] = [],
    overrides: Partial<CsvClientPreview> = {},
  ): CsvClientPreview => ({
    valid: false,
    filename: filename || "unknown.csv",
    fileSizeBytes,
    headers,
    rowCount: 0,
    missingValueCount: 0,
    detectedTimestampCol: null,
    detectedValueCol: null,
    detectedValueUnit: null,
    quality: makeQuality(),
    previewRows: [],
    error,
    ...overrides,
  });

  if (!filename.toLowerCase().endsWith(".csv")) {
    return baseFail("Invalid file format. Upload a .csv electricity consumption file.");
  }
  if (fileSizeBytes <= 0) {
    return baseFail("Selected CSV file is empty (0 bytes).");
  }
  if (fileSizeBytes > MAX_CSV_BYTES) {
    return baseFail("File size exceeds the 5 MB upload limit.");
  }

  const cleaned = rawText.replace(/^\uFEFF/, "").trim();
  if (!cleaned) {
    return baseFail("Uploaded CSV file contains no rows.");
  }

  const parsed = Papa.parse<string[]>(cleaned, {
    header: false,
    skipEmptyLines: "greedy",
  });

  const fatalParseErr = parsed.errors.find((e) => e.type === "Quotes");
  if (fatalParseErr) {
    return baseFail(`Unable to parse CSV format (row ${fatalParseErr.row ?? 0}): ${fatalParseErr.message}`);
  }

  const rows = parsed.data.filter((r) => Array.isArray(r) && r.some((cell) => String(cell ?? "").trim() !== ""));
  if (rows.length < 2) {
    return baseFail("CSV must contain a header row and at least 2 data rows.");
  }

  const headers = rows[0].map((h) => String(h ?? "").trim());
  const lowerMap = new Map<string, number>();
  headers.forEach((h, idx) => {
    const key = h.toLowerCase();
    if (key && !lowerMap.has(key)) lowerMap.set(key, idx);
  });

  const dateIdx = lowerMap.get("date");
  const timeIdx = lowerMap.get("time");
  const explicitNonTimeIdx = TIMESTAMP_CANDIDATES.filter((c) => c !== "time")
    .map((c) => lowerMap.get(c))
    .find((v) => v !== undefined);
  const usingSplitDateTime = explicitNonTimeIdx === undefined && dateIdx !== undefined && timeIdx !== undefined;
  const tsIdx = usingSplitDateTime ? dateIdx : explicitNonTimeIdx ?? timeIdx;

  const detectedTsCol =
    tsIdx !== undefined
      ? usingSplitDateTime
        ? `${headers[dateIdx!]} + ${headers[timeIdx!]}`
        : headers[tsIdx]
      : null;

  const { idx: valIdx, unit: detectedValUnit } = detectValueColumn(lowerMap);
  const detectedValCol = valIdx !== undefined ? headers[valIdx] : null;

  if (tsIdx === undefined) {
    return baseFail(
      "Missing timestamp column. Expected 'timestamp', 'timestamp_utc', 'datetime', 'time', or paired 'Date' + 'Time'.",
      headers,
    );
  }
  if (valIdx === undefined) {
    return baseFail(
      "Missing consumption column. Expected 'kwh', 'energy_kwh', 'global_active_power', 'power_kw', 'power_w', 'watts', or 'value'.",
      headers,
    );
  }

  const dataRows = rows.slice(1);
  if (dataRows.length < 2) {
    return baseFail("CSV must contain at least 2 meter data rows.", headers);
  }
  if (dataRows.length > MAX_CSV_ROWS) {
    return baseFail(
      `CSV exceeds the maximum supported ${MAX_CSV_ROWS.toLocaleString()} data rows (found ${dataRows.length.toLocaleString()}).`,
      headers,
      { rowCount: dataRows.length, detectedTimestampCol: detectedTsCol, detectedValueCol: detectedValCol, detectedValueUnit: detectedValUnit },
    );
  }

  let missingValues = 0;
  let invalidTimestamps = 0;
  let negativeValues = 0;
  const validTimestampMs: number[] = [];
  const previewRows: Array<Record<string, string>> = [];

  for (let i = 0; i < dataRows.length; i += 1) {
    const cells = dataRows[i];
    const tsRaw = usingSplitDateTime
      ? `${String(cells[dateIdx!] ?? "").trim()} ${String(cells[timeIdx!] ?? "").trim()}`.trim()
      : String(cells[tsIdx] ?? "").trim();
    const valRaw = String(cells[valIdx] ?? "").trim();

    const tsMs = parseTimestampMs(tsRaw);
    if (tsMs === null) {
      invalidTimestamps += 1;
    }

    const numVal = valRaw === "" ? Number.NaN : Number(valRaw);
    if (!Number.isFinite(numVal)) {
      missingValues += 1;
    } else if (numVal < 0) {
      negativeValues += 1;
    }

    if (tsMs !== null && Number.isFinite(numVal) && numVal >= 0) {
      validTimestampMs.push(tsMs);
    }

    if (previewRows.length < 5) {
      const obj: Record<string, string> = {};
      headers.forEach((h, hIdx) => {
        obj[h] = String(cells[hIdx] ?? "").trim();
      });
      previewRows.push(obj);
    }
  }

  // Deduplicate & analyze cadence/gaps on valid timestamps sorted chronologically
  const sortedMs = [...validTimestampMs].sort((a, b) => a - b);
  const uniqueMs: number[] = [];
  let duplicateTimestamps = 0;
  for (const ms of sortedMs) {
    if (uniqueMs.length && uniqueMs[uniqueMs.length - 1] === ms) {
      duplicateTimestamps += 1;
    } else {
      uniqueMs.push(ms);
    }
  }

  const positiveDiffSec: number[] = [];
  for (let i = 1; i < uniqueMs.length; i += 1) {
    const diffSec = (uniqueMs[i] - uniqueMs[i - 1]) / 1000;
    if (diffSec > 0) positiveDiffSec.push(diffSec);
  }
  const medianDiff = representativeIntervalSec(positiveDiffSec);
  const samplingIntervalSeconds = medianDiff !== null ? Math.max(1, Math.round(medianDiff)) : null;

  let gapCount = 0;
  if (samplingIntervalSeconds !== null) {
    const gapThreshold = samplingIntervalSeconds * 1.5;
    for (const d of positiveDiffSec) {
      if (d > gapThreshold) gapCount += 1;
    }
  }

  const validRows = uniqueMs.length;
  const startUtc = uniqueMs.length ? new Date(uniqueMs[0]).toISOString().replace(".000Z", "Z") : null;
  const endUtc = uniqueMs.length ? new Date(uniqueMs[uniqueMs.length - 1]).toISOString().replace(".000Z", "Z") : null;
  const combinedBadCount = missingValues + invalidTimestamps;

  const quality = makeQuality({
    validRows,
    missingValues,
    invalidTimestamps,
    negativeValues,
    duplicateTimestamps,
    gapCount,
    samplingIntervalSeconds,
    startUtc,
    endUtc,
  });

  if (negativeValues > 0) {
    return baseFail(
      `Consumption values cannot contain negative readings (${negativeValues} negative rows found).`,
      headers,
      {
        rowCount: dataRows.length,
        missingValueCount: combinedBadCount,
        detectedTimestampCol: detectedTsCol,
        detectedValueCol: detectedValCol,
        detectedValueUnit: detectedValUnit,
        quality,
        previewRows,
      },
    );
  }

  if (validRows < 2) {
    return baseFail(
      "At least 2 valid chronological meter readings with parseable timestamps are required.",
      headers,
      {
        rowCount: dataRows.length,
        missingValueCount: combinedBadCount,
        detectedTimestampCol: detectedTsCol,
        detectedValueCol: detectedValCol,
        detectedValueUnit: detectedValUnit,
        quality,
        previewRows,
      },
    );
  }

  if (combinedBadCount / dataRows.length > 0.5) {
    return baseFail(
      `Too many invalid or missing cells (${combinedBadCount} of ${dataRows.length} rows). Check numeric values and timestamps.`,
      headers,
      {
        rowCount: dataRows.length,
        missingValueCount: combinedBadCount,
        detectedTimestampCol: detectedTsCol,
        detectedValueCol: detectedValCol,
        detectedValueUnit: detectedValUnit,
        quality,
        previewRows,
      },
    );
  }

  if (samplingIntervalSeconds !== null && samplingIntervalSeconds > 3600) {
    return baseFail(
      `Hourly or finer data is required (detected sampling interval ${samplingIntervalSeconds}s exceeds 3600s).`,
      headers,
      {
        rowCount: dataRows.length,
        missingValueCount: combinedBadCount,
        detectedTimestampCol: detectedTsCol,
        detectedValueCol: detectedValCol,
        detectedValueUnit: detectedValUnit,
        quality,
        previewRows,
      },
    );
  }

  return {
    valid: true,
    filename,
    fileSizeBytes,
    headers,
    rowCount: dataRows.length,
    missingValueCount: combinedBadCount,
    detectedTimestampCol: detectedTsCol,
    detectedValueCol: detectedValCol,
    detectedValueUnit: detectedValUnit,
    quality,
    previewRows,
    error: null,
  };
}
