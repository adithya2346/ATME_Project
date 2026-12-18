import { memo, useMemo, useState } from "react";
import {
  AreaChart,
  Area,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Activity, CheckCircle2, Clock3, TriangleAlert } from "lucide-react";
import { useVirtualMeter } from "../context/VirtualMeterContext";
import { historyWindow } from "../lib/meterHistory";
import { Card } from "./EnergyKit";

const ranges = ["Live", "1h", "24h", "7d"];
const time = (value: number, range: string) =>
  new Date(value).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    ...(range === "Live" ? { second: "2-digit" } : {}),
    ...(range === "7d" ? { weekday: "short" } : {}),
  });
type Point = { time: number; watts: number; kwh: number; peak: number };

const Trend = memo(function Trend({
  points,
  range,
  limit,
}: {
  points: Point[];
  range: string;
  limit: number;
}) {
  const live = range === "Live";
  return (
    <ResponsiveContainer width="100%" height={205}>
      <AreaChart
        data={points}
        margin={{ top: 12, right: 12, bottom: 0, left: 0 }}
      >
        <defs>
          <linearGradient id="load-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#00e88f" stopOpacity=".4" />
            <stop offset="1" stopColor="#00e88f" stopOpacity="0" />
          </linearGradient>
        </defs>
        <CartesianGrid
          stroke="#234039"
          strokeDasharray="4 6"
          vertical={false}
        />
        <XAxis
          dataKey="time"
          type="number"
          domain={["dataMin", "dataMax"]}
          tickFormatter={(v) => time(v, range)}
          minTickGap={40}
          tick={{ fill: "#A5B5B0", fontSize: 11 }}
          axisLine={false}
          tickLine={false}
        />
        <YAxis
          width={48}
          tick={{ fill: "#A5B5B0", fontSize: 11 }}
          axisLine={false}
          tickLine={false}
        />
        <Tooltip
          labelFormatter={(v) => time(Number(v), range)}
          contentStyle={{
            background: "#102723",
            border: "1px solid #386057",
            borderRadius: 10,
          }}
          isAnimationActive={false}
        />
        <ReferenceLine y={limit} stroke="#ffb52e" strokeDasharray="4 4" />
        <Area
          name={live ? "Power" : "Average"}
          unit=" W"
          type="linear"
          dataKey="watts"
          stroke="#00e88f"
          strokeWidth={2.5}
          fill="url(#load-fill)"
          dot={points.length < 3}
          isAnimationActive={false}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
});

export function MeterAnalytics() {
  const {
    ticks,
    minutes,
    transmissionLogs,
    runState,
    appliances,
    totalPowerW,
    maxCapacityW,
    notifications,
    loadZone,
    activeCount,
    loadPct,
    voltage,
    current,
    frequency,
  } = useVirtualMeter();
  const [range, setRange] = useState("Live");
  const configured = appliances.some((a) => a.nominalPowerW > 0);
  const latest = ticks.at(-1);
  const points = useMemo(
    () =>
      range === "Live"
        ? ticks.map((t) => ({
            time: Date.parse(t.timestamp),
            watts: t.totalPowerW,
            kwh: t.totalPowerW / 3600000,
            peak: t.totalPowerW,
          }))
        : historyWindow(
            minutes,
            parseInt(range) * (range === "7d" ? 24 : 1),
            Date.parse(ticks.at(-1)?.timestamp ?? ""),
          ),
    [range, ticks, minutes],
  );
  const last = transmissionLogs[0];

  const peak = points.length ? Math.max(...points.map((p) => p.peak)) : null;
  const energy = points.reduce((sum, p) => sum + p.kwh, 0);
  const stopped = runState !== "running";
  return (
    <>
      <div className="instrument">
        <Card className="dial">
          <h2>Virtual load</h2>
          <div className="scale" data-warn={loadZone !== "normal"}>
            <svg viewBox="0 0 240 156" aria-hidden="true">
              <path
                d="M22 138 A100 100 0 1 1 218 138"
                pathLength="100"
                fill="none"
                stroke="#24443c"
                strokeWidth="12"
                strokeLinecap="round"
              />
              {configured && loadPct > 0 && (
                <path
                  d="M22 138 A100 100 0 1 1 218 138"
                  pathLength="100"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="12"
                  strokeLinecap="round"
                  strokeDasharray={Math.min(loadPct, 100) + " 100"}
                />
              )}
              {Array.from({ length: 41 }, (_, j) => (
                <path
                  key={j}
                  transform={"rotate(" + (-101 + j * 5.05) + " 120 118)"}
                  d={j % 5 ? "M120 31v4" : "M120 31v9"}
                  stroke="#769990"
                />
              ))}
            </svg>
            <div>
              <strong>{configured ? totalPowerW.toLocaleString() : "—"}</strong>{" "}
              W
              <small>
                {configured ? loadPct + "% of limit" : "No rated appliances"}
              </small>
            </div>
          </div>
          <p>
            {loadZone === "overload"
              ? "Overload"
              : loadZone === "high"
                ? "Near limit"
                : "Within limit"}{" "}
            · {maxCapacityW.toLocaleString()} W{" "}
            <button
              className="alert-link"
              onClick={() => notifications.setPanel("limit")}
            >
              Edit limit
            </button>
          </p>
          <div className="electrics">
            {[
              ["Voltage", voltage, "V"],
              ["Current", current, "A"],
              ["Frequency", frequency, "Hz"],
            ].map(([label, value, unit]) => (
              <div key={label}>
                {label}
                <b>
                  {latest && configured ? value : "—"} {unit}
                </b>
              </div>
            ))}
          </div>
        </Card>
        <Card className="scope">
          <header>
            <h2>
              <Activity /> Power trend
            </h2>
            <div>
              {ranges.map((r) => (
                <button
                  key={r}
                  aria-pressed={r === range}
                  onClick={() => setRange(r)}
                >
                  {r}
                </button>
              ))}
            </div>
          </header>
          <p>
            {range === "Live"
              ? "Virtual watts · latest 300 samples"
              : "Average watts · current session only"}
          </p>
          {points.length ? (
            <Trend points={points} range={range} limit={maxCapacityW} />
          ) : (
            <div className="waiting">
              <Activity />
              Waiting for simulated readings
            </div>
          )}
          <div className="electrics">
            <div>
              Window energy<b>{points.length ? energy.toFixed(5) : "—"} kWh</b>
            </div>
            <div>
              Peak<b>{peak ?? "—"} W</b>
            </div>
            <div>
              Active groups
              <b>
                {activeCount} / {appliances.length}
              </b>
            </div>
          </div>
        </Card>
      </div>
      <div className="delivery">
        <span>
          {stopped
            ? "Simulation stopped"
            : configured
              ? "Simulation running"
              : "Waiting for setup"}
        </span>
        {!stopped &&
          configured &&
          (!last ? (
            <span>
              <Clock3 /> Waiting for confirmation
            </span>
          ) : (
            <span role="status">
              {last.status === "ok" ? <CheckCircle2 /> : <TriangleAlert />}
              {last.detail} · {new Date(last.timestamp).toLocaleTimeString()}
            </span>
          ))}
      </div>
    </>
  );
}
