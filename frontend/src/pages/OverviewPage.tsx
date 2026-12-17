import { useMemo } from "react";
import { ArrowUpRight } from "lucide-react";
import { ForecastResponse, ReadingPoint, V1Building } from "../lib/api";
import { lazy, Suspense } from "react";
import { Eyebrow, HeroFigure } from "../components/EnergixBrand";
import { ChartPoint, RechartsEnergyChart } from "../components/RechartsEnergyChart";

const LocationWeatherCard = lazy(() => import("../components/LocationWeatherCard"));

function MapeComparisonBar({ label, value, max, tone }: { label: string; value: number; max: number; tone: "model" | "baseline" }) {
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
}

export default function OverviewPage({
  selectedBuilding,
  readings,
  forecast,
  histMetrics,
  loadingForecast,
  onGenerateForecast,
  onOpenBuildings,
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

  const latestProvenance = readings.length
    ? Array.from(new Set(readings.map((r) => r.provenance_class))).join(", ").replaceAll("_", " ").toUpperCase()
    : "AWAITING DATA";

  const relativeErrorReduction = histMetrics
    ? ((histMetrics.baseline_mape - histMetrics.mape) / Math.max(histMetrics.baseline_mape, 1e-6)) * 100
    : null;

  return (
    <div className="space-y-6">
      <div className="grid gap-5 lg:grid-cols-12">
        <div className="glass-panel rounded-3xl p-6 lg:col-span-5 flex flex-col justify-between">
          <div>
            <Eyebrow>{selectedBuilding ? `${selectedBuilding.building_category} · ${selectedBuilding.timezone}` : "NO FACILITY SELECTED"}</Eyebrow>
            <HeroFigure
              value={peakFc ? `${peakFc.predicted_kwh.toFixed(1)} kWh` : readings.length ? `${readings[readings.length - 1].energy_kwh.toFixed(1)} kWh` : "No readings"}
              label={peakFc ? `Next-24h predicted peak (${peakFc.timestamp_utc.slice(11, 16)} UTC)` : "Latest observed interval consumption"}
            />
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
              className="inline-flex items-center gap-1.5 rounded-xl bg-glow px-4 py-2 text-xs font-semibold text-black hover:opacity-90 disabled:opacity-40"
            >
              {loadingForecast ? "Generating…" : "Generate 24h Forecast"} <ArrowUpRight className="size-3.5" />
            </button>
            <button
              type="button"
              onClick={onOpenBuildings}
              className="rounded-xl border border-hairline px-3.5 py-2 text-xs text-foreground hover:bg-card"
            >
              Import BDG2 / UCI History
            </button>
          </div>
        </div>

        <div className="glass-panel rounded-3xl p-6 lg:col-span-7">
          <div className="mb-3 flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-foreground">Observed History & Day-Ahead Forecast</h2>
              <p className="text-xs text-muted-foreground">Last 48 observed hourly intervals paired with causal 24h projections.</p>
            </div>
          </div>
          {chartData.length ? (
            <RechartsEnergyChart data={chartData} height={260} />
          ) : (
            <div className="flex h-[260px] items-center justify-center rounded-2xl border border-dashed border-hairline text-xs text-muted-foreground">
              Select a building with readings or import verified historical data from Buildings & Import.
            </div>
          )}
        </div>
      </div>

      {histMetrics && (
        <div className="glass-panel rounded-3xl p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-foreground">Historical Benchmark Reference (Hog Education Cohort)</h3>
              <p className="text-xs text-muted-foreground">
                Verified chronological December 2017 benchmark — represents forecasting error reduction ({relativeErrorReduction?.toFixed(2)}%), not measured electricity savings.
              </p>
            </div>
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            <MapeComparisonBar label="LightGBM Model" value={histMetrics.mape} max={histMetrics.baseline_mape} tone="model" />
            <MapeComparisonBar label="Weekly Baseline" value={histMetrics.baseline_mape} max={histMetrics.baseline_mape} tone="baseline" />
          </div>
        </div>
      )}

      <Suspense fallback={<div className="glass-panel rounded-3xl p-5 text-xs text-muted-foreground">Loading location &amp; weather module…</div>}>
        <LocationWeatherCard selectedBuildingLabel={selectedBuilding?.display_name || selectedBuilding?.building_id} />
      </Suspense>
    </div>
  );
}
