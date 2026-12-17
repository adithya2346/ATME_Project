import { lazy, Suspense, useMemo } from "react";
import { ArrowUpRight } from "lucide-react";
import { ForecastResponse, ReadingPoint, V1Building } from "../lib/api";
import { AnimatedNumber } from "../components/AnimatedNumber";
import { Eyebrow, StatusBadge, VerifiedTag } from "../components/EnergixBrand";
import { ChartPoint, RechartsEnergyChart } from "../components/RechartsEnergyChart";

const LocationWeatherCard = lazy(() => import("../components/LocationWeatherCard"));

function Figure({
  label,
  unit,
  missing,
  children,
}: {
  label: string;
  unit?: string;
  missing?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className="min-w-0 sm:border-l sm:border-hairline sm:pl-6">
      <Eyebrow>{label}</Eyebrow>
      <p
        className={`mt-2 flex items-baseline gap-2 font-medium tracking-tight tabular-nums ${
          missing ? "text-xl text-muted-foreground" : "text-[2.25rem] leading-none text-foreground"
        }`}
      >
        {children}
        {unit && !missing && (
          <span className="text-sm font-normal tracking-normal text-muted-foreground">{unit}</span>
        )}
      </p>
    </div>
  );
}

function MapeComparisonBar({
  label,
  value,
  max,
  tone,
}: {
  label: string;
  value: number;
  max: number;
  tone: "model" | "baseline";
}) {
  return (
    <div className="grid grid-cols-[8rem_minmax(0,1fr)_auto] items-center gap-3 text-sm">
      <span className={tone === "model" ? "text-foreground" : "text-muted-foreground"}>{label}</span>
      <span className="h-1.5 overflow-hidden rounded-full bg-foreground/10">
        <span
          className={`block h-full rounded-full ${tone === "model" ? "bg-glow" : "bg-muted-foreground/60"}`}
          style={{ width: `${Math.min(100, (value / Math.max(max, 1)) * 100)}%` }}
        />
      </span>
      <span className="font-mono text-xs font-medium tabular-nums text-foreground">{value.toFixed(3)}%</span>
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
    <div className="page-enter space-y-6">
      {/* Hero header: building identity + three key figures */}
      <section className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-end">
        <div className="min-w-0">
          <Eyebrow>
            {selectedBuilding
              ? `${selectedBuilding.building_category} · ${selectedBuilding.timezone} · Forecast window 24h`
              : "NO FACILITY SELECTED"}
          </Eyebrow>
          <div className="mt-2 flex flex-wrap items-center gap-3">
            <h1 className="min-w-0 text-3xl font-medium tracking-tight text-foreground sm:text-[2.125rem]">
              {selectedBuilding?.display_name ?? selectedBuilding?.building_id ?? "Select a Facility"}
            </h1>
            <StatusBadge
              tone={readings.length > 0 ? "glow" : "muted"}
              label={latestProvenance}
            />
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={onGenerateForecast}
              disabled={!selectedBuilding || loadingForecast}
              className="inline-flex h-9 items-center gap-1.5 rounded-full bg-glow px-4 text-xs font-semibold text-black transition-transform duration-200 hover:-translate-y-0.5 hover:opacity-95 disabled:opacity-40"
            >
              {loadingForecast ? "Generating…" : "Generate 24h Forecast"}
              <ArrowUpRight className="size-3.5" />
            </button>
            <button
              type="button"
              onClick={onOpenBuildings}
              className="glass-pill inline-flex h-9 items-center rounded-full px-4 text-xs text-foreground transition-colors hover:border-glow/40"
            >
              Import BDG2 / UCI History
            </button>
            {selectedBuilding && (
              <span className="font-mono text-[11px] text-muted-foreground">
                Level {selectedBuilding.forecasting_level} · {selectedBuilding.history_hours}h history
              </span>
            )}
          </div>
        </div>

        <div className="grid gap-5 sm:grid-cols-3 sm:gap-6 lg:gap-8">
          <Figure
            label={expected24hKwh != null ? "Expected 24h use" : "Latest interval"}
            unit="kWh"
            missing={expected24hKwh == null && latestObserved == null}
          >
            <AnimatedNumber value={expected24hKwh ?? latestObserved} />
          </Figure>
          <Figure
            label="Predicted peak"
            unit="kWh / hour"
            missing={peakFc == null}
          >
            <AnimatedNumber value={peakFc?.predicted_kwh ?? null} />
          </Figure>
          <Figure label="Peak time" missing={peakFc == null}>
            {peakFc ? `${peakFc.timestamp_utc.slice(11, 16)} UTC` : "—"}
          </Figure>
        </div>
      </section>

      {/* Dominant visual: recorded energy flowing into forecast */}
      <section className="relative min-h-0" aria-label="Energy use and forecast">
        <div
          aria-hidden="true"
          className="animate-breathe pointer-events-none absolute inset-x-[8%] -top-8 h-36 rounded-[50%] bg-[radial-gradient(closest-side,color-mix(in_oklab,var(--glow)_42%,transparent),color-mix(in_oklab,var(--brand)_22%,transparent)_55%,transparent)] blur-2xl"
        />
        <div className="glass-panel relative rounded-3xl px-5 pb-4 pt-5 sm:px-6">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
            <div className="flex items-center gap-2.5">
              <h2 className="text-base font-medium text-foreground">Energy use</h2>
              <span className="text-sm text-muted-foreground">kWh per hour</span>
            </div>
            <ul className="flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-muted-foreground">
              <li className="flex items-center gap-2">
                <span className="h-0.5 w-5 rounded bg-glow" />
                Recorded · 48h
              </li>
              <li className="flex items-center gap-2">
                <span className="w-5 border-t-2 border-dashed border-foreground" />
                Forecast · 24h
              </li>
              <li className="flex items-center gap-2">
                <span className="size-2 rounded-full bg-signal" />
                Predicted peak
              </li>
            </ul>
          </div>
          {chartData.length ? (
            <RechartsEnergyChart data={chartData} height={290} />
          ) : (
            <div className="flex h-[290px] items-center justify-center rounded-2xl border border-dashed border-hairline text-xs text-muted-foreground">
              Select a building with readings or import verified historical data from Buildings &amp; Import.
            </div>
          )}
        </div>
      </section>

      {/* Supporting insights: verified benchmark & optimization status */}
      <section className="grid gap-6 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)] lg:gap-10">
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
              <p className="text-sm text-muted-foreground">forecasting error reduction</p>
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
            <p className="mt-2 flex items-center gap-2.5 text-xl font-medium tracking-tight text-foreground">
              <span className={`size-2 rounded-full ${forecast?.points?.length ? "bg-glow" : "bg-muted-foreground/60"}`} />
              {forecast?.points?.length ? "Recommendations ready" : "Awaiting forecast data"}
            </p>
            <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
              Tariff-aware load shifting and anomaly diagnostics activate once observed history and forecasts are present.
            </p>
          </div>
          {onOpenOptimization && (
            <button
              type="button"
              onClick={onOpenOptimization}
              className="mt-3 inline-flex w-fit items-center gap-1 rounded text-sm text-glow transition-colors hover:text-foreground"
            >
              Recommendations &amp; Savings
              <ArrowUpRight className="size-4" />
            </button>
          )}
        </div>
      </section>

      <Suspense fallback={<div className="glass-panel rounded-3xl p-5 text-xs text-muted-foreground">Loading location &amp; weather module…</div>}>
        <LocationWeatherCard selectedBuildingLabel={selectedBuilding?.display_name || selectedBuilding?.building_id} />
      </Suspense>
    </div>
  );
}
