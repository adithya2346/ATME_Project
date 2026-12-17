import { useEffect, useState } from 'react';
import { consumption, type ConsumptionSummary, type Filters } from '../lib/consumption';

export interface ConsumptionProps { token: string; buildingId: string; report?: boolean }
export default function ConsumptionPage({ token, buildingId, report = false }: ConsumptionProps) {
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [mode, setMode] = useState('live');
  const [filters, setFilters] = useState<Filters>({ mode: 'live' });
  const [data, setData] = useState<ConsumptionSummary | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [downloading, setDownloading] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    setData(null); setError('');
    if (!buildingId) return;
    setLoading(true);
    consumption.summary(token, buildingId, filters, controller.signal)
      .then(value => { if (!controller.signal.aborted) setData(value); })
      .catch(e => { if (!controller.signal.aborted) setError((e as Error).message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [token, buildingId, filters]);
  const control = 'rounded-lg border border-hairline bg-background p-2 text-sm';
  return <section className="glass-panel rounded-3xl p-5 space-y-5">
    <h2 className="text-xl font-semibold">{report ? 'Consumption report' : 'Consumption analysis'}</h2>
    <p className="text-sm text-muted-foreground">Interval energy for the selected building. Blank dates use the latest available 30 days. Dates include the full UTC day. Operational records may include imported historical or test data; check provenance below.</p>
    {!buildingId ? <p>Select or register a building to view its readings.</p> : <>
      <form className="flex flex-wrap gap-3 print:hidden" onSubmit={e => {
        e.preventDefault();
        if (start && end && start > end) { setError('End date must be on or after start date.'); return; }
        setFilters({ mode, start: start ? `${start}T00:00:00Z` : undefined, end: end ? `${end}T23:59:59.999Z` : undefined });
      }}>
        <label>Start date (UTC)<input aria-label="Start date (UTC)" type="date" className={`${control} block`} value={start} onChange={e => setStart(e.target.value)} /></label>
        <label>End date (UTC)<input aria-label="End date (UTC)" type="date" className={`${control} block`} value={end} onChange={e => setEnd(e.target.value)} /></label>
        <label>Data mode<select aria-label="Data mode" className={`${control} block`} value={mode} onChange={e => setMode(e.target.value)}><option value="live">Operational records (including imports)</option><option value="historical">Historical partition</option><option value="replay">Simulation replay</option></select></label>
        <button className={control} type="submit">Apply filters</button>
      </form>
      {loading && <p role="status">Loading measured readings…</p>}
      {error && <p role="alert" className="text-destructive">{error}</p>}
      {data && !loading && <>
        <p>Building: {data.building_id} · {data.mode.toUpperCase()} · {data.period.start || 'No start'} to {data.period.end || 'No end'}</p>
        <p>Data provenance: {data.provenance_classes?.length ? data.provenance_classes.join(', ').replaceAll('_', ' ').toUpperCase() : 'Not available'}. Operational mode does not establish live physical meter connectivity.</p>
        {!data.count ? <p>No readings in this period. Import historical readings or choose another date range.</p> : <>
          <dl className="grid gap-4 sm:grid-cols-3"><div><dt>Total consumption</dt><dd className="text-2xl">{data.total_kwh.toFixed(2)} kWh</dd></div><div><dt>Reading count</dt><dd>{data.count}</dd></div><div><dt>Peak interval</dt><dd>{data.peak_interval ? `${data.peak_interval.energy_kwh.toFixed(2)} kWh at ${data.peak_interval.timestamp_utc}` : 'Not available'}</dd></div></dl>
          <p>{data.severity.level}: {data.severity.reason} Reference observations: {data.severity.reference_count}. Method: {data.severity.method}. High consumption does not establish an equipment fault.</p>
          <div className="flex gap-3 print:hidden"><button className={control} disabled={downloading} onClick={async () => { setDownloading(true); setError(''); try { await consumption.download(token, buildingId, filters); } catch (e) { setError((e as Error).message); } finally { setDownloading(false); } }}>{downloading ? 'Downloading…' : 'Download CSV'}</button>{report && <button className={control} onClick={() => window.print()}>Print / save as PDF</button>}</div>
          {report && <p className="text-sm">Print uses your browser; choose “Save as PDF” where supported. This report contains measured consumption, not forecast performance or appliance estimates.</p>}
          <div className="max-h-96 overflow-auto"><table className="w-full text-left text-sm"><caption>Measured interval readings (kWh)</caption><thead><tr><th>Timestamp (UTC)</th><th>Energy (kWh)</th></tr></thead><tbody>{data.readings.map(row => <tr key={row.timestamp_utc}><td>{row.timestamp_utc}</td><td>{row.energy_kwh.toFixed(3)}</td></tr>)}</tbody></table></div>
        </>}
      </>}
    </>}
  </section>;
}
