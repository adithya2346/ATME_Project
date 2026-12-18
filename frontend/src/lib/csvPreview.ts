import type { CsvClientPreview } from "../types/energyAnalysis";
import { MAX_CSV_BYTES, MAX_CSV_ROWS } from "./csvLimits";

export { MAX_CSV_BYTES, MAX_CSV_ROWS };

export const WORKER_THRESHOLD_BYTES = 256 * 1024; // 256 KB

async function runMainThreadAnalyze(
  text: string,
  filename: string,
  fileSizeBytes: number,
): Promise<CsvClientPreview> {
  const { analyzeCsvText } = await import("./csvAnalyzer");
  return analyzeCsvText(text, filename, fileSizeBytes, "main-thread");
}

function runWorkerInspect(
  text: string,
  filename: string,
  fileSizeBytes: number,
  signal?: AbortSignal,
): Promise<CsvClientPreview> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException("Aborted CSV inspection", "AbortError"));
      return;
    }

    let worker: Worker;
    try {
      worker = new Worker(new URL("../workers/csvInspect.worker.ts", import.meta.url), { type: "module" });
    } catch {
      void runMainThreadAnalyze(text, filename, fileSizeBytes).then(resolve, reject);
      return;
    }

    let settled = false;
    const cleanup = () => {
      worker.onmessage = null;
      worker.onerror = null;
      worker.onmessageerror = null;
      worker.terminate();
      signal?.removeEventListener("abort", onAbort);
    };

    const onAbort = () => {
      if (settled) return;
      settled = true;
      cleanup();
      reject(new DOMException("Aborted CSV inspection", "AbortError"));
    };

    signal?.addEventListener("abort", onAbort, { once: true });

    worker.onmessage = (event: MessageEvent<CsvClientPreview>) => {
      if (settled) return;
      settled = true;
      cleanup();
      resolve(event.data);
    };

    const fallbackToMain = () => {
      if (settled) return;
      settled = true;
      cleanup();
      if (signal?.aborted) {
        reject(new DOMException("Aborted CSV inspection", "AbortError"));
        return;
      }
      void runMainThreadAnalyze(text, filename, fileSizeBytes).then(resolve, reject);
    };

    worker.onerror = (ev) => {
      ev.preventDefault?.();
      fallbackToMain();
    };
    worker.onmessageerror = fallbackToMain;

    worker.postMessage({ text, filename, fileSizeBytes });
  });
}

export async function inspectCsvFile(
  file: File,
  options?: { signal?: AbortSignal; forceWorker?: boolean },
): Promise<CsvClientPreview> {
  const filename = file.name || "unknown.csv";
  const makeEarlyFail = (error: string): CsvClientPreview => ({
    valid: false,
    filename,
    fileSizeBytes: file.size,
    headers: [],
    rowCount: 0,
    missingValueCount: 0,
    detectedTimestampCol: null,
    detectedValueCol: null,
    detectedValueUnit: null,
    previewRows: [],
    error,
  });

  if (!filename.toLowerCase().endsWith(".csv")) {
    return makeEarlyFail("Invalid file format. Upload a .csv electricity consumption file.");
  }
  if (file.size <= 0) {
    return makeEarlyFail("Selected CSV file is empty (0 bytes).");
  }
  if (file.size > MAX_CSV_BYTES) {
    return makeEarlyFail("File size exceeds the 5 MB upload limit.");
  }

  let text: string;
  try {
    text = await file.text();
  } catch {
    return makeEarlyFail("Unable to read selected file as UTF-8 text.");
  }

  if (options?.signal?.aborted) {
    throw new DOMException("Aborted CSV inspection", "AbortError");
  }

  const shouldUseWorker =
    typeof Worker !== "undefined" && (Boolean(options?.forceWorker) || file.size >= WORKER_THRESHOLD_BYTES);

  if (shouldUseWorker) {
    return runWorkerInspect(text, filename, file.size, options?.signal);
  }

  return runMainThreadAnalyze(text, filename, file.size);
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}
