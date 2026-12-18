import { lazy, Suspense, useMemo } from "react";
import { ArrowUpRight } from "lucide-react";
import { ForecastResponse, ReadingPoint, V1Building } from "../lib/api";
import { computeMapeBarWidthPct, formatKwh, formatTimestampWithZone } from "../lib/format";
import { Eyebrow, StatusBadge, VerifiedTag } from "../components/EnergixBrand";
import { RechartsEnergyChart, type ChartPoint } from "../components/RechartsEnergyChart";
import { EmptyState, PageHeader } from "../components/ui/Primitives";

const LocationWeatherCard = lazy(() => import("../components/LocationWeatherCard"));

function Figure({
  label,
  missing,
  children,
}: {
  label: string;
  missing?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className="min-w-0 sm:border-l sm:border-hairline sm:pl-6 first:sm:border-l-0 first:sm:pl-0">
      <Eyebrow>{label}</Eyebrow>
      <p
        className={`mt-2 font-medium tracking-tight tabular-nums ${
          missing ? "text-lg text-muted-foreground" : "text-3xl leading-none text-foreground"
        }`}
      >
        {children}
      </p>
    </div>
  );
}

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
  forecastMsg?: string | null;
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
  forecastMsg = null,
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
      <section className="space-y-5">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <PageHeader
            eyebrow={
              selectedBuilding
                ? `${selectedBuilding.building_category} · ${selectedBuilding.timezone} · Forecast window 24h`
                : "NO FACILITY SELECTED"
            }
            title={selectedBuilding ? `${selectedBuilding.display_name} — Energy Overview` : "Facility Energy Overview"}
            subtitle="Verified interval readings separated cleanly from causal day-ahead predictions and cohort error benchmarks."
          />

          <div className="flex flex-wrap items-center gap-2.5 shrink-0">
            <StatusBadge tone={readings.length > 0 ? "glow" : "signal"} label={latestProvenance} />
            {selectedBuilding && (
              <span className="whitespace-nowrap rounded-full border border-hairline px-2.5 py-1 font-mono text-[11px] text-muted-foreground">
                Level {selectedBuilding.forecasting_level} · {selectedBuilding.history_hours}h history
              </span>
            )}
            <button
              type="button"
              onClick={onGenerateForecast}
              disabled={!selectedBuilding || loadingForecast}
              className="whitespace-nowrap shrink-0 min-h-[38px] inline-flex items-center gap-1.5 rounded-full bg-glow px-4 py-2 text-xs font-semibold text-black hover:opacity-90 disabled:opacity-40"
            >
              {loadingForecast ? "Generating…" : "Generate 24h Forecast"}{" "}
              <ArrowUpRight className="size-3.5 shrink-0" aria-hidden="true" />
            </button>
            <button
              type="button"
              onClick={onOpenBuildings}
              className="glass-pill whitespace-nowrap shrink-0 min-h-[38px] inline-flex items-center rounded-full px-4 py-2 text-xs text-foreground hover:border-glow/40"
            >
              Import BDG2 / UCI History
            </button>
          </div>
        </div>

        <div className="glass-panel rounded-3xl p-5 grid gap-5 sm:grid-cols-3 sm:gap-6">
          <Figure
            label={expected24hKwh !== null ? "Expected 24h use" : "Latest interval"}
            missing={expected24hKwh === null && latestObserved === null}
          >
            {expected24hKwh !== null
              ? formatKwh(expected24hKwh)
              : latestObserved !== null
              ? `${latestObserved.toFixed(1)} kWh`
              : "No readings"}
          </Figure>
          <Figure label="Predicted peak" missing={peakFc === null}>
            {peakFc ? `${peakFc.predicted_kwh.toFixed(1)} kWh / hour` : "Not computed"}
          </Figure>
          <Figure label="Peak time" missing={peakFc === null}>
            <span className={peakFc ? "text-base font-medium leading-snug block" : undefined}>
              {peakFc ? formatTimestampWithZone(peakFc.timestamp_utc, selectedBuilding?.timezone) : "—"}
            </span>
          </Figure>
        </div>
      </section>

      {forecastMsg && (
        <div role="alert" className="rounded-2xl border border-amber/40 bg-amber/10 px-4 py-3 text-xs text-amber">
          {forecastMsg}
        </div>
      )}

      <section aria-label="Energy use and forecast" className="glass-panel rounded-3xl p-5 sm:p-6 flex flex-col">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-medium text-foreground">Observed History &amp; Day-Ahead Forecast</h2>
            <p className="text-xs text-muted-foreground">
              Last 48 observed hourly intervals paired with causal 24h projections (kWh).
            </p>
          </div>
          {readings.length > 0 && (
            <span className="font-mono text-xs text-muted-foreground">
              Recent {readings.length}h observed total:{" "}
              <strong className="text-foreground">
                {formatKwh(readings.reduce((acc, r) => acc + r.energy_kwh, 0))}
              </strong>
            </span>
          )}
        </div>
        <div className="min-h-[345px] flex flex-col justify-center">
          {chartData.length ? (
            <RechartsEnergyChart
              data={chartData}
              height={290}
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
                  className="glass-pill min-h-[36px] rounded-full px-4 py-1.5 text-xs text-foreground hover:border-glow/40"
                >
                  Open Buildings &amp; Import
                </button>
              }
            />
          )}
        </div>
      </section>

      <section aria-label="Benchmark and Optimization Summary" className="grid gap-6 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        {histMetrics ? (
          <div className="glass-panel rounded-3xl p-5 grid gap-4 sm:grid-cols-[auto_minmax(0,1fr)] sm:items-center sm:gap-8">
            <div>
              <div className="flex items-center gap-2">
                <Eyebrow>Forecast reliability</Eyebrow>
                <VerifiedTag />
              </div>
              <p className="mt-2 text-3xl font-medium tracking-tight tabular-nums text-foreground">
                {relativeErrorReduction?.toFixed(1)}%
              </p>
              <p className="text-xs text-muted-foreground">forecasting error reduction</p>
            </div>
            <div className="min-w-0 space-y-2">
              <MapeComparisonBar label="LightGBM Model" value={histMetrics.mape} max={histMetrics.baseline_mape} tone="model" />
              <MapeComparisonBar label="Weekly Baseline" value={histMetrics.baseline_mape} max={histMetrics.baseline_mape} tone="baseline" />
              <p className="pt-1 text-xs leading-relaxed text-muted-foreground">
                Verified chronological Dec 2017 Hog BDG2 evaluation. Lower error means closer forecasts, not measured electricity savings.
              </p>
            </div>
          </div>
        ) : (
          <div className="glass-panel rounded-3xl p-5">
            <Eyebrow>Forecast reliability</Eyebrow>
            <p className="mt-2 text-sm text-muted-foreground">Historical benchmark metrics unavailable.</p>
          </div>
        )}

        <div className="glass-panel rounded-3xl p-5 flex flex-col justify-between">
          <div>
            <Eyebrow>Optimization status</Eyebrow>
            <p className="mt-2 flex items-center gap-2 text-base font-medium tracking-tight text-foreground">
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
              className="mt-3 glass-pill min-h-[36px] inline-flex w-fit items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-medium text-glow hover:border-glow/40 hover:text-foreground"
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
