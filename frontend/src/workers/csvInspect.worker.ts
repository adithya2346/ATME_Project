import { analyzeCsvText } from "../lib/csvAnalyzer";

interface CsvWorkerRequest {
  text: string;
  filename: string;
  fileSizeBytes: number;
}

self.addEventListener("message", (event: MessageEvent<CsvWorkerRequest>) => {
  const { text, filename, fileSizeBytes } = event.data;
  const result = analyzeCsvText(text, filename, fileSizeBytes, "worker");
  self.postMessage(result);
});
