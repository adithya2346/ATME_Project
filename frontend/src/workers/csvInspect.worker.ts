import { analyzeCsvText } from "../lib/csvAnalyzer";

interface CsvWorkerRequest {
  text: string;
  filename: string;
  fileSizeBytes: number;
}

self.addEventListener("message", (event: MessageEvent<CsvWorkerRequest>) => {
  const { text, filename, fileSizeBytes } = event.data ?? {};
  try {
    const result = analyzeCsvText(String(text ?? ""), String(filename ?? "upload.csv"), Number(fileSizeBytes ?? 0), "worker");
    self.postMessage(result);
  } catch (err) {
    self.postMessage({
      valid: false,
      filename: String(filename ?? "upload.csv"),
      fileSizeBytes: Number(fileSizeBytes ?? 0),
      headers: [],
      rowCount: 0,
      missingValueCount: 0,
      detectedTimestampCol: null,
      detectedValueCol: null,
      detectedValueUnit: null,
      previewRows: [],
      error: (err as Error).message || "Unexpected CSV parser worker failure.",
    });
  }
});
