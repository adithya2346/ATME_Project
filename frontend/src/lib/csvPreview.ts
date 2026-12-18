import type { CsvClientPreview } from "../types/energyAnalysis";

export const MAX_CSV_BYTES = 5 * 1024 * 1024; // 5 MB

const TIMESTAMP_CANDIDATES = ["timestamp_utc", "timestamp", "datetime", "time"];
const VALUE_CANDIDATES = [
  "energy_kwh",
  "kwh",
  "consumption_kwh",
  "kwh_consumed",
  "global_active_power",
  "power_kw",
  "kw",
  "power_w",
  "watts",
  "w",
  "value",
];

function splitCsvLine(line: string): string[] {
  const out: string[] = [];
  let cur = "";
  let inQuotes = false;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (ch === '"') {
      if (inQuotes && line[i + 1] === '"') {
        cur += '"';
        i += 1;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (ch === "," && !inQuotes) {
      out.push(cur.trim());
      cur = "";
    } else {
      cur += ch;
    }
  }
  out.push(cur.trim());
  return out;
}

export async function inspectCsvFile(file: File): Promise<CsvClientPreview> {
  const baseFail = (error: string, headers: string[] = []): CsvClientPreview => ({
    valid: false,
    filename: file.name || "unknown.csv",
    fileSizeBytes: file.size,
    headers,
    rowCount: 0,
    missingValueCount: 0,
    detectedTimestampCol: null,
    detectedValueCol: null,
    previewRows: [],
    error,
  });

  if (!file.name.toLowerCase().endsWith(".csv")) {
    return baseFail("Invalid file format. Upload a .csv electricity consumption file.");
  }
  if (file.size <= 0) {
    return baseFail("Selected CSV file is empty (0 bytes).");
  }
  if (file.size > MAX_CSV_BYTES) {
    return baseFail("File size exceeds the 5 MB upload limit.");
  }

  let text: string;
  try {
    text = await file.text();
  } catch {
    return baseFail("Unable to read selected file as UTF-8 text.");
  }

  const lines = text
    .replace(/^\uFEFF/, "")
    .split(/\r?\n/)
    .filter((l) => l.trim().length > 0);
  if (lines.length < 2) {
    return baseFail("CSV must contain a header row and at least 2 data rows.");
  }

  const headers = splitCsvLine(lines[0]);
  const lowerMap = new Map<string, number>();
  headers.forEach((h, idx) => lowerMap.set(h.toLowerCase(), idx));

  const tsIdx =
    TIMESTAMP_CANDIDATES.map((c) => lowerMap.get(c)).find((v) => v !== undefined) ??
    (lowerMap.has("date") && lowerMap.has("time") ? lowerMap.get("date") : undefined);
  const detectedTsCol =
    tsIdx !== undefined
      ? lowerMap.has("date") && lowerMap.has("time") && !TIMESTAMP_CANDIDATES.some((c) => lowerMap.has(c))
        ? `${headers[lowerMap.get("date")!]} + ${headers[lowerMap.get("time")!]}`
        : headers[tsIdx]
      : null;

  const valIdx = VALUE_CANDIDATES.map((c) => lowerMap.get(c)).find((v) => v !== undefined);
  const detectedValCol = valIdx !== undefined ? headers[valIdx] : null;

  if (tsIdx === undefined) {
    return baseFail(
      "Missing timestamp column. Expected 'timestamp', 'timestamp_utc', or 'Date' + 'Time'.",
      headers
    );
  }
  if (valIdx === undefined) {
    return baseFail(
      "Missing consumption column. Expected 'kwh', 'energy_kwh', 'global_active_power', 'power_kw', 'power_w', or 'value'.",
      headers
    );
  }

  const dataLines = lines.slice(1);
  if (dataLines.length < 2) {
    return baseFail("CSV must contain at least 2 meter data rows.", headers);
  }

  let missingCount = 0;
  const previewRows: Array<Record<string, string>> = [];
  for (let i = 0; i < dataLines.length; i += 1) {
    const cells = splitCsvLine(dataLines[i]);
    const tsRaw = cells[tsIdx] ?? "";
    const valRaw = cells[valIdx] ?? "";
    const numVal = Number(valRaw);
    if (!tsRaw || !valRaw || !Number.isFinite(numVal)) {
      missingCount += 1;
    }
    if (previewRows.length < 5) {
      const obj: Record<string, string> = {};
      headers.forEach((h, hIdx) => {
        obj[h] = cells[hIdx] ?? "";
      });
      previewRows.push(obj);
    }
  }

  if (missingCount / dataLines.length > 0.5) {
    return {
      valid: false,
      filename: file.name,
      fileSizeBytes: file.size,
      headers,
      rowCount: dataLines.length,
      missingValueCount: missingCount,
      detectedTimestampCol: detectedTsCol,
      detectedValueCol: detectedValCol,
      previewRows,
      error: `Too many invalid or missing cells (${missingCount} of ${dataLines.length} rows). Check numeric values and timestamps.`,
    };
  }

  return {
    valid: true,
    filename: file.name,
    fileSizeBytes: file.size,
    headers,
    rowCount: dataLines.length,
    missingValueCount: missingCount,
    detectedTimestampCol: detectedTsCol,
    detectedValueCol: detectedValCol,
    previewRows,
    error: null,
  };
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}
