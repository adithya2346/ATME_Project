import { memo, useEffect, useState } from "react";
import { consumption, type ConsumptionSummary, type Filters } from "../lib/consumption";
import { formatTimestampWithZone } from "../lib/format";
import { PageHeader } from "../components/ui/Primitives";

export interface ConsumptionProps {
  token: string;
  buildingId: string;
  report?: boolean;
}

const ConsumptionPage = memo(function ConsumptionPage({ token, buildingId, report = false }: ConsumptionProps) {
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [mode, setMode] = useState("live");
  const [filters, setFilters] = useState<Filters>({ mode: "live" });
  const [data, setData] = useState<ConsumptionSummary | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [downloading, setDownloading] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setData(null);
    setError("");
    if (!buildingId) return;
    setLoading(true);
    consumption
      .summary(token, buildingId, filters, controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) setData(value);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError((e as Error).message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [token, buildingId, filters]);

  const control = "min-h-[38px] rounded-xl border border-hairline bg-background px-3 py-2 text-xs text-foreground";

  return (
    <div className="space-y-5">
      {!report && (
        <PageHeader
          eyebrow="CONSUMPTION LEDGER"
          title="Consumption analysis"
          subtitle="Interval energy for the selected building. Blank dates use the latest available 30 days (UTC)."
        />
      )}

      <section className="glass-panel rounded-2xl p-5 space-y-5">
        {report ? (
          <h2 className="text-xl font-semibold">Consumption report</h2>
        ) : (
          <h2 className="text-base font-semibold">Verified Interval Readings (kWh)</h2>
        )}
        <p className="text-xs text-muted-foreground">
          Interval energy for the selected building. Blank dates use the latest available 30 days. Dates include the full UTC day. Operational records may include imported historical or test data; check provenance below.
        </p>

        {!buildingId ? (
          <p className="text-xs text-muted-foreground">Select or register a building to view its readings.</p>
        ) : (
          <>
            <form
              className="flex flex-wrap items-end gap-3 print:hidden text-xs"
              onSubmit={(e) => {
                e.preventDefault();
                if (start && end && start > end) {
                  setError("End date must be on or after start date.");
                  return;
                }
                setFilters({
                  mode,
                  start: start ? `${start}T00:00:00Z` : undefined,
                  end: end ? `${end}T23:59:59.999Z` : undefined,
                });
              }}
            >
              <label className="space-y-1">
                <span className="text-muted-foreground">Start date (UTC)</span>
                <input
                  aria-label="Start date (UTC)"
                  type="date"
                  className={`${control} block`}
                  value={start}
                  onChange={(e) => setStart(e.target.value)}
                />
              </label>
              <label className="space-y-1">
                <span className="text-muted-foreground">End date (UTC)</span>
                <input
                  aria-label="End date (UTC)"
                  type="date"
                  className={`${control} block`}
                  value={end}
                  onChange={(e) => setEnd(e.target.value)}
                />
              </label>
              <label className="space-y-1">
                <span className="text-muted-foreground">Data mode</span>
                <select
                  aria-label="Data mode"
                  className={`${control} block`}
                  value={mode}
                  onChange={(e) => setMode(e.target.value)}
                >
                  <option value="live">Operational records (including imports)</option>
                  <option value="historical">Historical partition</option>
                  <option value="replay">Simulation replay</option>
                </select>
              </label>
              <button className={control} type="submit">
                Apply filters
              </button>
            </form>

            {loading && (
              <p role="status" className="text-xs text-muted-foreground">
                Loading measured readings…
              </p>
            )}
            {error && (
              <p role="alert" className="text-xs text-destructive">
                {error}
              </p>
            )}

            {data && !loading && (
              <>
                <p className="text-xs">
                  Building: <span className="font-mono">{data.building_id}</span> · {data.mode.toUpperCase()} ·{" "}
                  {data.period.start || "No start"} to {data.period.end || "No end"}
                </p>
                <p className="text-xs text-muted-foreground">
                  Data provenance:{" "}
                  {data.provenance_classes?.length
                    ? data.provenance_classes.join(", ").replaceAll("_", " ").toUpperCase()
                    : "Not available"}
                  . Operational mode does not establish live physical meter connectivity.
                </p>

                {!data.count ? (
                  <p className="text-xs text-muted-foreground">
                    No readings in this period. Import historical readings or choose another date range.
                  </p>
                ) : (
                  <>
                    <dl className="grid gap-4 sm:grid-cols-3 text-xs">
                      <div className="rounded-xl border border-hairline bg-surface/50 p-3">
                        <dt className="text-muted-foreground">Total consumption</dt>
                        <dd className="mt-1 font-mono text-2xl font-semibold tabular-nums">
                          {data.total_kwh.toFixed(2)} kWh
                        </dd>
                      </div>
                      <div className="rounded-xl border border-hairline bg-surface/50 p-3">
                        <dt className="text-muted-foreground">Reading count</dt>
                        <dd className="mt-1 font-mono text-xl font-semibold tabular-nums">{data.count}</dd>
                      </div>
                      <div className="rounded-xl border border-hairline bg-surface/50 p-3">
                        <dt className="text-muted-foreground">Peak interval</dt>
                        <dd className="mt-1 font-mono">
                          {data.peak_interval
                            ? `${data.peak_interval.energy_kwh.toFixed(2)} kWh at ${formatTimestampWithZone(
                                data.peak_interval.timestamp_utc
                              )}`
                            : "Not available"}
                        </dd>
                      </div>
                    </dl>

                    <p className="text-xs text-muted-foreground">
                      {data.severity.level}: {data.severity.reason} Reference observations: {data.severity.reference_count}. Method:{" "}
                      {data.severity.method}. High consumption does not establish an equipment fault.
                    </p>

                    <div className="flex flex-wrap gap-3 print:hidden">
                      <button
                        type="button"
                        className={control}
                        disabled={downloading}
                        onClick={async () => {
                          setDownloading(true);
                          setError("");
                          try {
                            await consumption.download(token, buildingId, filters);
                          } catch (e) {
                            setError((e as Error).message);
                          } finally {
                            setDownloading(false);
                          }
                        }}
                      >
                        {downloading ? "Downloading…" : "Download CSV"}
                      </button>
                      {report && (
                        <button type="button" className={control} onClick={() => window.print()}>
                          Print / save as PDF
                        </button>
                      )}
                    </div>

                    {report && (
                      <p className="text-xs text-muted-foreground">
                        Print uses your browser; choose “Save as PDF” where supported. This report contains measured consumption, not forecast performance or appliance estimates.
                      </p>
                    )}

                    <div className="max-h-96 overflow-auto rounded-xl border border-hairline bg-background p-2">
                      <table className="w-full text-left text-xs">
                        <caption className="sr-only">Measured interval readings (kWh)</caption>
                        <thead>
                          <tr className="border-b border-hairline text-muted-foreground">
                            <th scope="col" className="py-1.5 pr-3">Timestamp (UTC)</th>
                            <th scope="col" className="py-1.5">Energy (kWh)</th>
                          </tr>
                        </thead>
                        <tbody>
                          {data.readings.map((row) => (
                            <tr key={row.timestamp_utc} className="border-b border-hairline/40 font-mono text-[11px]">
                              <td className="py-1 pr-3">{row.timestamp_utc}</td>
                              <td className="py-1 tabular-nums">{row.energy_kwh.toFixed(3)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </>
                )}
              </>
            )}
          </>
        )}
      </section>
    </div>
  );
});

export default ConsumptionPage;
