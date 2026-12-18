import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi, afterEach } from 'vitest';
import ConsumptionPage from './ConsumptionPage';
import ReportsPage from './ReportsPage';
import { consumption } from '../lib/consumption';
afterEach(() => vi.restoreAllMocks());
it('shows authorized totals and reloads explicit date filters', async () => {
  const summary = vi.spyOn(consumption, 'summary').mockResolvedValue({ building_id: 'B', mode: 'historical', period: { start: '2020-01-01', end: '2020-01-02' }, count: 1, total_kwh: 12, average_interval_kwh: 12, peak_interval: { timestamp_utc: '2020-01-01', energy_kwh: 12 }, readings: [], severity: { level: 'UNCLASSIFIED', method: 'none', reason: 'Insufficient history', reference_count: 0 } });
  render(<ConsumptionPage token="secret" buildingId="B" />);
  expect(await screen.findByText('12.00 kWh')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Start date (UTC)'), { target: { value: '2020-01-01' } });
  fireEvent.click(screen.getByRole('button', { name: 'Apply filters' }));
  expect(summary).toHaveBeenLastCalledWith('secret', 'B', expect.objectContaining({ start: '2020-01-01T00:00:00Z' }), expect.any(AbortSignal));
});
it('downloads authorized CSV and prints the report without claiming server PDF generation', async () => {
  vi.spyOn(consumption, 'summary').mockResolvedValue({ building_id: 'B', mode: 'live', provenance_classes: ['historical_data'], period: { start: '2020-01-01', end: '2020-01-02' }, count: 1, total_kwh: 12, average_interval_kwh: 12, peak_interval: null, readings: [], severity: { level: 'UNCLASSIFIED', method: 'none', reason: 'Insufficient history', reference_count: 0 } });
  const download = vi.spyOn(consumption, 'download').mockResolvedValue();
  const print = vi.spyOn(window, 'print').mockImplementation(() => {});
  render(<ReportsPage token="secret" buildingId="B" />);
  fireEvent.click(await screen.findByRole('button', { name: 'Download CSV' }));
  expect(download).toHaveBeenCalledWith('secret', 'B', { mode: 'live' });
  fireEvent.click(screen.getByRole('button', { name: 'Print / save as PDF' }));
  expect(print).toHaveBeenCalledOnce();
  expect(screen.getByText(/HISTORICAL DATA/)).toBeInTheDocument();
});
it('shows API errors without invented data', async () => {
  vi.spyOn(consumption, 'summary').mockRejectedValue(new Error('Permission denied'));
  render(<ConsumptionPage token="secret" buildingId="B" />);
  expect(await screen.findByRole('alert')).toHaveTextContent('Permission denied');
  expect(screen.queryByText('Total consumption')).not.toBeInTheDocument();
});
