import { lazy, Suspense, useMemo } from "react";
import { ArrowUpRight } from "lucide-react";
import { ForecastResponse, ReadingPoint, V1Building } from "../lib/api";
import {
  computeMapeBarWidthPct,
  formatKwh,
  formatTimestampWithZone,
} from "../lib/format";
import { Eyebrow, StatusBadge, VerifiedTag } from "../components/EnergixBrand";
import {
  RechartsEnergyChart,
  type ChartPoint,
} from "../components/RechartsEnergyChart";
import { EmptyState } from "../components/ui/Primitives";

const LocationWeatherCard = lazy(
  () => import("../components/LocationWeatherCard"),
);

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
          missing
            ? "text-lg text-muted-foreground"
            : "text-3xl leading-none text-foreground"
        }`}
      >
        {children}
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
  const widthPct = computeMapeBarWidthPct(value, max);
  return (
    <div className="grid grid-cols-[8.5rem_minmax(0,1fr)_auto] items-center gap-3 text-sm">
      <span
        className={
          tone === "model" ? "text-foreground" : "text-muted-foreground"
        }
      >
        {label}
      </span>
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
  onNavigate?: (key: PageKey) => void;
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

import {
  Activity,
  ArrowRight,
  Plug,
  Power,
  Radio,
  ShieldCheck,
  Zap,
} from "lucide-react";
import { Card, Metric } from "../components/EnergyKit";
import { useOptionalVirtualMeter } from "../context/VirtualMeterContext";
import type { PageKey } from "../lib/navigation";

function RecentAlerts() {
  const meter = useOptionalVirtualMeter();
  return (
    <Card>
      <h2>
        <Radio /> Recent alerts
      </h2>
      <div aria-live="polite">
        {meter?.alerts.length ? (
          meter.alerts.slice(0, 3).map((a) => (
            <p key={a.id}>
              {new Date(a.timestamp).toLocaleTimeString()} · {a.message}
            </p>
          ))
        ) : (
          <p>No meter alerts this session.</p>
        )}
      </div>
    </Card>
  );
}

function MeterOverview({ go }: { go: (key: PageKey) => void }) {
  const meter = useOptionalVirtualMeter();
  if (!meter) return null;
  const {
    ticks,
    totalPowerW,
    totalEnergyKwh,
    activeCount,
    appliances,
    maxCapacityW,
    loadPct,
    runState,
  } = meter;
  const ready = ticks.length > 0;
  const configured=appliances.some(a=>a.nominalPowerW>0);
  const previous = ticks.at(-2);
  const ceiling = Math.max(1, maxCapacityW, ...ticks.map((t) => t.totalPowerW));
  const delta = previous
    ? Math.round(totalPowerW - previous.totalPowerW)
    : null;
  return (
    <div className="pulse">
      <div className="metrics">
        <Metric
          label="Current power"
          icon={<Zap />}
          value={configured ? totalPowerW.toLocaleString() : null}
          unit="W"
        />
        <Metric
          label="Session energy"
          icon={<Activity />}
          value={ready ? totalEnergyKwh.toFixed(3) : null}
          unit="kWh"
        />
        <Metric
          label="Active appliances"
          icon={<Power />}
          value={configured ? activeCount : null}
          unit={configured ? "/ " + appliances.length : "on"}
        />
        <Metric
          label="Power limit"
          icon={<ShieldCheck />}
          value={maxCapacityW.toLocaleString()}
          unit="W"
        />
      </div>
      <div className="duo">
        <Card className="feature">
          <div className="metric-label">
            <Radio /> Virtual smart meter
          </div>
          <img src={new URL("../home.svg", import.meta.url).href} alt="" />
          <h2>
            {ready ? "Virtual session " + runState : "See what draws power"}
          </h2>
          <p>
            {ready
              ? "Session energy sums power over one-second simulation steps."
              : "Try virtual appliances and track how each one changes your total load."}
          </p>
          <button
            className="action primary"
            onClick={() => go("virtual-smart-meter")}
          >
            {ready ? "Open meter" : "Connect now"}
            <ArrowRight />
          </button>
        </Card>
        <Card>
          <h2>
            <Plug /> My appliances
          </h2>
          <p>
            {configured
              ? activeCount + " of "+appliances.length+" virtual groups on"
              : "Add your appliances to estimate their energy use."}
          </p>
          <button className="action" onClick={() => go("myAppliances")}>
            Manage appliances <ArrowRight />
          </button>
        </Card>
      </div>
      <div className="duo">
        <Card>
          <h2>
            <Activity /> Live analytics
          </h2>
          <p>
            {delta === null
              ? "Waiting for two virtual readings to compare power."
              : (delta > 0 ? "+" : "") +
                delta +
                " W since the previous reading"}
          </p>
          {ticks.length > 1 && (
            <svg
              viewBox="0 0 600 70"
              className="spark"
              aria-label="Recent power in watts"
              role="img"
            >
              <polyline
                stroke="currentColor"
                strokeWidth="2"
                fill="none"
                points={ticks
                  .map((t, j) =>
                    [
                      (600 * j) / (ticks.length - 1),
                      68 - (t.totalPowerW * 66) / ceiling,
                    ].join(","),
                  )
                  .join(" ")}
              />
            </svg>
          )}
        </Card>
        <Card>
          <h2>
            <ShieldCheck /> Power limit status
          </h2>
          <p>
            {configured
              ? (loadPct > 100
                  ? "Overload"
                  : loadPct >= 80
                    ? "Near limit"
                    : "Within limit") +
                " · " +
                Math.round(loadPct) +
                "%"
              : "Waiting for meter readings"}
          </p>
          {configured && (
            <progress
              aria-label="Capacity used"
              value={Math.min(loadPct, 100)}
              max={100}
            />
          )}
        </Card>
      </div>
    </div>
  );
}

export default function OverviewPage({
  onNavigate,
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
    return forecast.points.reduce((a, b) =>
      b.predicted_kwh > a.predicted_kwh ? b : a,
    );
  }, [forecast]);

  const expected24hKwh = useMemo(() => {
    if (!forecast?.points.length) return null;
    return forecast.points.reduce((acc, p) => acc + p.predicted_kwh, 0);
  }, [forecast]);

  const latestObserved = readings.length
    ? readings[readings.length - 1].energy_kwh
    : null;

  const latestProvenance = readings.length
    ? Array.from(new Set(readings.map((r) => r.provenance_class)))
        .join(", ")
        .replaceAll("_", " ")
        .toUpperCase()
    : "AWAITING DATA";

  const relativeErrorReduction =
    histMetrics && histMetrics.baseline_mape > 0
      ? ((histMetrics.baseline_mape - histMetrics.mape) /
          Math.max(histMetrics.baseline_mape, 1e-6)) *
        100
      : null;

  return (
    <div className="overview space-y-4">
      <h1 className="sr-only">Energy dashboard</h1>
      {onNavigate && <MeterOverview go={onNavigate} />}
      <div className="duo">
        <Suspense
          fallback={
            <div className="glass-panel rounded-2xl p-5 text-xs text-muted-foreground">
              Loading location &amp; weather module…
            </div>
          }
        >
          <LocationWeatherCard
            selectedBuildingLabel={
              selectedBuilding?.display_name || selectedBuilding?.building_id
            }
          />
        </Suspense>
        {onNavigate && <RecentAlerts />}
      </div>
      <section className="facility">
        <div className="facility-head">
          <div>
            <h2>
              {selectedBuilding
                ? selectedBuilding.display_name + " · Energy Overview"
                : "Building Energy Overview"}
            </h2>
            <p>
              {selectedBuilding
                ? selectedBuilding.building_category +
                  " · " +
                  selectedBuilding.timezone
                : "Import a building’s readings to forecast tomorrow’s demand."}
            </p>
          </div>
          <div className="facility-actions">
            <StatusBadge
              tone={readings.length > 0 ? "glow" : "signal"}
              label={latestProvenance}
            />
            {selectedBuilding && (
              <span className="whitespace-nowrap rounded-full border border-hairline px-2.5 py-1 font-mono text-[11px] text-muted-foreground">
                Level {selectedBuilding.forecasting_level} ·{" "}
                {selectedBuilding.history_hours}h history
              </span>
            )}
            {selectedBuilding && (
              <button
                type="button"
                onClick={onGenerateForecast}
                disabled={!selectedBuilding || loadingForecast}
                className="whitespace-nowrap shrink-0 min-h-[38px] inline-flex items-center gap-1.5 rounded-full bg-glow px-4 py-2 text-xs font-semibold text-black hover:opacity-90 disabled:opacity-40"
              >
                {loadingForecast ? "Generating…" : "Generate 24h Forecast"}{" "}
                <ArrowUpRight
                  className="size-3.5 shrink-0"
                  aria-hidden="true"
                />
              </button>
            )}
            <button
              type="button"
              onClick={onOpenBuildings}
              className="glass-pill whitespace-nowrap shrink-0 min-h-[38px] inline-flex items-center rounded-full px-4 py-2 text-xs text-foreground hover:border-glow/40"
            >
              Import history
            </button>
          </div>
        </div>

        {selectedBuilding && (
          <div className="grid gap-5 sm:grid-cols-3 pt-5">
            <Figure
              label={
                expected24hKwh !== null ? "Expected 24h use" : "Latest interval"
              }
              missing={expected24hKwh === null && latestObserved === null}
            >
              {expected24hKwh !== null
                ? formatKwh(expected24hKwh)
                : latestObserved !== null
                  ? `${latestObserved.toFixed(1)} kWh`
                  : "No readings"}
            </Figure>
            <Figure label="Predicted peak" missing={peakFc === null}>
              {peakFc
                ? `${peakFc.predicted_kwh.toFixed(1)} kWh / hour`
                : "Not computed"}
            </Figure>
            <Figure label="Peak time" missing={peakFc === null}>
              <span
                className={
                  peakFc
                    ? "text-base font-medium leading-snug block"
                    : undefined
                }
              >
                {peakFc
                  ? formatTimestampWithZone(
                      peakFc.timestamp_utc,
                      selectedBuilding?.timezone,
                    )
                  : "—"}
              </span>
            </Figure>
          </div>
        )}
      </section>

      {forecastMsg && (
        <div
          role="alert"
          className="rounded-2xl border border-amber/40 bg-amber/10 px-4 py-3 text-xs text-amber"
        >
          {forecastMsg}
        </div>
      )}

      {(selectedBuilding || chartData.length > 0) && (
        <section
          aria-label="Energy use and forecast"
          className="glass-panel rounded-3xl p-5 sm:p-6 flex flex-col"
        >
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-medium text-foreground">
                Observed History &amp; Day-Ahead Forecast
              </h2>
              <p className="text-xs text-muted-foreground">
                Last 48 observed hourly intervals paired with causal 24h
                projections (kWh).
              </p>
            </div>
            {readings.length > 0 && (
              <span className="font-mono text-xs text-muted-foreground">
                Recent {readings.length}h observed total:{" "}
                <strong className="text-foreground">
                  {formatKwh(
                    readings.reduce((acc, r) => acc + r.energy_kwh, 0),
                  )}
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
      )}

      <section
        aria-label="Benchmark and Optimization Summary"
        className="grid gap-6 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]"
      >
        {histMetrics ? (
          <div className="glass-panel rounded-3xl p-5 grid gap-4 sm:grid-cols-[auto_minmax(0,1fr)] sm:items-center sm:gap-8">
            <div>
              <div className="flex items-center gap-2">
                <Eyebrow>Forecast reliability</Eyebrow>
                <VerifiedTag />
              </div>
              <p className="mt-2 text-3xl font-medium tracking-tight tabular-nums text-foreground">
                {relativeErrorReduction === null
                  ? "—"
                  : relativeErrorReduction.toFixed(1) + "%"}
              </p>
              <p className="text-xs text-muted-foreground">
                forecasting error reduction
              </p>
            </div>
            <div className="min-w-0 space-y-2">
              <MapeComparisonBar
                label="LightGBM Model"
                value={histMetrics.mape}
                max={histMetrics.baseline_mape}
                tone="model"
              />
              <MapeComparisonBar
                label="Weekly Baseline"
                value={histMetrics.baseline_mape}
                max={histMetrics.baseline_mape}
                tone="baseline"
              />
              <p className="pt-1 text-xs leading-relaxed text-muted-foreground">
                Verified chronological Dec 2017 Hog BDG2 evaluation. Lower error
                means closer forecasts, not measured electricity savings.
              </p>
            </div>
          </div>
        ) : (
          <div className="glass-panel rounded-3xl p-5">
            <Eyebrow>Forecast reliability</Eyebrow>
            <p className="mt-2 text-sm text-muted-foreground">
              Historical benchmark metrics unavailable.
            </p>
          </div>
        )}

        <div className="glass-panel rounded-3xl p-5 flex flex-col justify-between">
          <div>
            <Eyebrow>Optimization status</Eyebrow>
            <p className="mt-2 flex items-center gap-2 text-base font-medium tracking-tight text-foreground">
              <span
                className={`size-2 rounded-full ${forecast?.points?.length ? "bg-glow" : "bg-muted-foreground/60"}`}
                aria-hidden="true"
              />
              {forecast?.points?.length
                ? "Recommendations ready"
                : "Awaiting forecast data"}
            </p>
            <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
              Tariff-aware load shifting and anomaly diagnostics activate once
              observed history and forecasts are present.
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
    </div>
  );
}
