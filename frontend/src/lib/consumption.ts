import { API_BASE_URL, ApiError } from './api';
export interface ConsumptionSummary {
  building_id: string; mode: string; period: { start: string | null; end: string | null };
  count: number; total_kwh: number; average_interval_kwh: number | null;
  provenance_classes?: string[];
  peak_interval: { timestamp_utc: string; energy_kwh: number } | null;
  readings: Array<{ timestamp_utc: string; energy_kwh: number }>;
  severity: { level: string; method: string; reason: string; reference_count: number };
}
export type Filters = { start?: string; end?: string; mode: string };
async function fetchConsumption(token: string, buildingId: string, filters: Filters, csv = false, signal?: AbortSignal) {
  const query = new URLSearchParams(Object.entries(filters).filter((entry): entry is [string, string] => Boolean(entry[1])));
  const headers: Record<string, string> = {};
  if (token && !token.startsWith('cookie:')) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  const response = await fetch(`${API_BASE_URL}/api/v1/consumption/${encodeURIComponent(buildingId)}${csv ? '/export.csv' : ''}?${query}`, { credentials: 'include', headers, signal });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(response.status, body?.detail || `Request failed (${response.status})`);
  }
  return response;
}
export const consumption = {
  summary: async (token: string, buildingId: string, filters: Filters, signal?: AbortSignal): Promise<ConsumptionSummary> => (await fetchConsumption(token, buildingId, filters, false, signal)).json(),
  download: async (token: string, buildingId: string, filters: Filters) => {
    const blob = await (await fetchConsumption(token, buildingId, filters, true)).blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url; link.download = 'energy-consumption.csv'; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
};
