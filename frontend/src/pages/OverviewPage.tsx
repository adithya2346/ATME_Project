import { lazy, Suspense, useMemo } from "react";
import { ArrowUpRight } from "lucide-react";
import { ForecastResponse, ReadingPoint, V1Building } from "../lib/api";
import { computeMapeBarWidthPct, formatKwh, formatTimestampWithZone } from "../lib/format";
import { Eyebrow, HeroFigure } from "../components/EnergixBrand";
import { RechartsEnergyChart, type ChartPoint } from "../components/RechartsEnergyChart";
import { EmptyState, PageHeader } from "../components/ui/Primitives";

const LocationWeatherCard = lazy(() => import("../components/LocationWeatherCard"));

function MapeComparisonBar({ label, value, max, tone }: { label: string; value: number; max: number; tone: "model" | "baseline" }) {
  const widthPct = computeMapeBarWidthPct(value, max);
  return (
    <div className="grid grid-cols-[8.5rem_minmax(0,1fr)_auto] items-center gap-3 text-sm">
      <span className={tone === "model" ? "text-foreground" : "text-muted-foreground"}>{label}</span>
      <span
        role="meter"
        aria-label={`${label} error`}
        aria-valuemin={0}
        aria-valuemax={Number(Math.max(max, value, 0).toFixed(3))}
        aria-valuenow={Number(Math.max(0, value).toFixed(3))}
        className="h-2 overflow-hidden rounded-full bg-foreground/10"
      >
        <span
          className={`block h-full rounded-full ${tone === "model" ? "bg-glow" : "bg-muted-foreground/60"}`}
          style={{ width: `${widthPct}%` }}
        />
      </span>
      <span className="font-mono text-xs font-medium tabular-nums text-foreground">
        {Number.isFinite(value) ? `${value.toFixed(3)}%` : "Not available"}
      </span>
    </div>
  );
}

export interface OverviewPageProps {
  selectedBuilding: V1Building | undefined;
  readings: ReadingPoint[];
  forecast: ForecastResponse | null;
  histMetrics: { mape: number; baseline_mape: number } | null;
  loadingForecast: boolean;
  onGenerateForecast: () => void;
  onOpenBuildings: () => void;
  onOpenOptimization?: () => void;
}

export default function OverviewPage({
  selectedBuilding,
  readings,
  forecast,
  histMetrics,
  loadingForecast,
  onGenerateForecast,
  onOpenBuildings,
  onOpenOptimization,
}: OverviewPageProps) {
  const chartData: ChartPoint[] = useMemo(() => {
    const histPts: ChartPoint[] = readings.slice(-48).map((r) => ({
      t: r.timestamp_utc,
      actual: Number(r.energy_kwh.toFixed(2)),
      forecast: null,
    }));
    const fcPts: ChartPoint[] = (forecast?.points ?? []).map((p) => ({
      t: p.timestamp_utc,
      actual: null,
      forecast: Number(p.predicted_kwh.toFixed(2)),
    }));
    return [...histPts, ...fcPts];
  }, [readings, forecast]);

  const peakFc = useMemo(() => {
    if (!forecast?.points.length) return null;
    return forecast.points.reduce((a, b) => (b.predicted_kwh > a.predicted_kwh ? b : a));
  }, [forecast]);

  const expected24hKwh = useMemo(() => {
    if (!forecast?.points.length) return null;
    return forecast.points.reduce((acc, p) => acc + p.predicted_kwh, 0);
  }, [forecast]);

  const latestObserved = readings.length ? readings[readings.length - 1].energy_kwh : null;

  const latestProvenance = readings.length
    ? Array.from(new Set(readings.map((r) => r.provenance_class))).join(", ").replaceAll("_", " ").toUpperCase()
    : "AWAITING DATA";

  const relativeErrorReduction = histMetrics
    ? ((histMetrics.baseline_mape - histMetrics.mape) / Math.max(histMetrics.baseline_mape, 1e-6)) * 100
    : null;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={selectedBuilding ? `${selectedBuilding.building_category} · ${selectedBuilding.timezone}` : "NO FACILITY SELECTED"}
        title={selectedBuilding ? `${selectedBuilding.display_name} — Energy Overview` : "Facility Energy Overview"}
        subtitle="Verified interval readings separated cleanly from causal day-ahead predictions and cohort error benchmarks."
      />

      <div className="grid gap-5 lg:grid-cols-12">
        <div className="glass-panel rounded-2xl p-5 lg:col-span-5 flex flex-col justify-between">
          <div>
            <Eyebrow>{selectedBuilding ? `Facility ID: ${selectedBuilding.building_id}` : "SELECT OR REGISTER A BUILDING"}</Eyebrow>
            <HeroFigure
              value={
                peakFc
                  ? `${peakFc.predicted_kwh.toFixed(1)} kWh`
                  : latestObserved !== null
                  ? `${latestObserved.toFixed(1)} kWh`
                  : "No readings"
              }
              label={
                peakFc
                  ? `Next-24h predicted peak (${formatTimestampWithZone(peakFc.timestamp_utc, selectedBuilding?.timezone)})`
                  : readings.length
                  ? `Latest observed interval (${formatTimestampWithZone(readings[readings.length - 1].timestamp_utc, selectedBuilding?.timezone)})`
                  : "No verified interval consumption yet"
              }
            />
            {expected24hKwh !== null && (
              <p className="mt-2 text-xs text-muted-foreground">
                Expected 24h forecast total:{" "}
                <span className="font-mono text-foreground">{formatKwh(expected24hKwh)}</span>
              </p>
            )}
            {readings.length > 0 && (
              <p className="mt-1 text-xs text-muted-foreground">
                Recent {readings.length}h observed total:{" "}
                <span className="font-mono text-foreground">
                  {formatKwh(readings.reduce((acc, r) => acc + r.energy_kwh, 0))}
                </span>
              </p>
            )}
            <div className="mt-4 flex flex-wrap gap-2 text-xs">
              <span className="rounded-full border border-glow/30 bg-glow/10 px-2.5 py-1 text-glow">
                Provenance: {latestProvenance}
              </span>
              {selectedBuilding && (
                <span className="rounded-full border border-hairline px-2.5 py-1 text-muted-foreground">
                  Level {selectedBuilding.forecasting_level} · {selectedBuilding.history_hours}h history
                </span>
              )}
            </div>
          </div>

          <div className="mt-6 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={onGenerateForecast}
              disabled={!selectedBuilding || loadingForecast}
              className="min-h-[38px] inline-flex items-center gap-1.5 rounded-xl bg-glow px-4 py-2 text-xs font-semibold text-black hover:opacity-90 disabled:opacity-40"
            >
              {loadingForecast ? "Generating…" : "Generate 24h Forecast"} <ArrowUpRight className="size-3.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              onClick={onOpenBuildings}
              className="min-h-[38px] rounded-xl border border-hairline px-3.5 py-2 text-xs text-foreground hover:bg-surface"
            >
              Import BDG2 / UCI History
            </button>
          </div>
        </div>

        <div className="glass-panel rounded-2xl p-5 lg:col-span-7 flex flex-col">
          <div className="mb-3">
            <h2 className="text-sm font-semibold text-foreground">Observed History &amp; Day-Ahead Forecast</h2>
            <p className="text-xs text-muted-foreground">
              Last 48 observed hourly intervals paired with causal 24h projections (kWh).
            </p>
          </div>
          <div className="min-h-[325px] flex flex-col justify-center">
            {chartData.length ? (
              <RechartsEnergyChart
                data={chartData}
                height={260}
                title="Observed History and Day-Ahead Forecast"
                downloadFilename={`${selectedBuilding?.building_id || "building"}-overview-series.csv`}
              />
            ) : (
              <EmptyState
                title="No telemetry readings for this facility"
                description="Select a building with readings or import verified historical data from Buildings & Import."
                action={
                  <button
                    type="button"
                    onClick={onOpenBuildings}
                    className="min-h-[36px] rounded-xl border border-hairline bg-surface px-3.5 py-1.5 text-xs text-foreground hover:border-glow/40"
                  >
                    Open Buildings &amp; Import
                  </button>
                }
              />
            )}
          </div>
        </div>
      </div>

      <section aria-label="Benchmark and Optimization Summary" className="grid gap-5 lg:grid-cols-12">
        {histMetrics && (
          <div className="glass-panel rounded-2xl p-5 space-y-3 lg:col-span-8">
            <div>
              <h2 className="text-sm font-semibold text-foreground">Historical Benchmark Reference (Hog Education Cohort)</h2>
              <p className="text-xs text-muted-foreground">
                Verified chronological December 2017 benchmark — represents forecasting error reduction ({relativeErrorReduction?.toFixed(2)}%), not measured electricity savings.
              </p>
            </div>
            <div className="grid gap-3 md:grid-cols-2">
              <MapeComparisonBar label="LightGBM Model" value={histMetrics.mape} max={histMetrics.baseline_mape} tone="model" />
              <MapeComparisonBar label="Weekly Baseline" value={histMetrics.baseline_mape} max={histMetrics.baseline_mape} tone="baseline" />
            </div>
          </div>
        )}

        <div className={`glass-panel rounded-2xl p-5 flex flex-col justify-between ${histMetrics ? "lg:col-span-4" : "lg:col-span-12"}`}>
          <div>
            <Eyebrow>Optimization status</Eyebrow>
            <p className="mt-2 flex items-center gap-2 text-sm font-semibold text-foreground">
              <span className={`size-2 rounded-full ${forecast?.points?.length ? "bg-glow" : "bg-muted-foreground/60"}`} aria-hidden="true" />
              {forecast?.points?.length ? "Recommendations ready" : "Awaiting forecast data"}
            </p>
            <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
              Tariff-aware load shifting and anomaly diagnostics activate once observed history and forecasts are present.
            </p>
          </div>
          {onOpenOptimization && (
            <button
              type="button"
              onClick={onOpenOptimization}
              className="mt-3 min-h-[36px] inline-flex w-fit items-center gap-1.5 rounded-xl border border-hairline bg-surface px-3 py-1.5 text-xs font-medium text-glow hover:border-glow/40"
            >
              Recommendations &amp; Savings
              <ArrowUpRight className="size-3.5" aria-hidden="true" />
            </button>
          )}
        </div>
      </section>

      <Suspense fallback={<div className="glass-panel rounded-2xl p-5 text-xs text-muted-foreground">Loading location &amp; weather module…</div>}>
        <LocationWeatherCard selectedBuildingLabel={selectedBuilding?.display_name || selectedBuilding?.building_id} />
      </Suspense>
    </div>
  );
}
