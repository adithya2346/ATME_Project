import type { MyApplianceInventoryItem } from "../features/myAppliances/types";
import type {
  EnergyForecastResult,
  NilmCircuitSummary,
  EnergyRecommendationResult,
  EnergySummaryResult,
} from "./energyAnalysis";
export type ApplianceStatus = "ON" | "OFF";
export type SimulationRunState = "running" | "paused" | "stopped";
export type LoadZone = "normal" | "high" | "overload";
export type ScenarioKey = "normal" | "high" | "overload" | "unusual_spike";

export interface ApplianceConfig {
  appliance_id: string;
  name: string;
  iconKey: string;
  circuit: "kitchen" | "laundry" | "hvac" | "electronics";
  minPowerW: number;
  maxPowerW: number;
  nominalPowerW: number;
}

export interface ApplianceState extends ApplianceConfig {
  inventory: MyApplianceInventoryItem;
  status: ApplianceStatus;
  currentPowerW: number;
  energyKwh: number;
  history: Array<{ t: string; w: number }>;
}

export interface MeterTickPoint {
  timestamp: string;
  label: string;
  totalPowerW: number;
  energyKwhCumulative: number;
  voltage: number;
  current: number;
  frequency: number;
  loadPct: number;
  activeAppliances: number;
  overload: boolean;
  topAppliances: Record<string, number>;
}

export interface TransmissionLogEntry {
  id: string;
  timestamp: string;
  transport: "ws" | "rest";
  status: "ok" | "error";
  totalPowerW: number;
  overload: boolean;
  detail: string;
}

export interface VirtualMeterReadingPayload {
  action?: "reading";
  timestamp: string;
  meter_id: string;
  source: "virtual_smart_meter";
  voltage: number;
  current: number;
  frequency: number;
  total_power_w: number;
  energy_kwh: number;
  maximum_capacity_w: number;
  overload: boolean;
  appliances: Array<{
    appliance_id: string;
    name: string;
    status: ApplianceStatus;
    power_w: number;
  }>;
}

export interface VirtualMeterAiAnalysis {
  analyzed_at_utc: string;
  source: string;
  readings_count: number;
  forecasting: {
    model_name: string;
    model_used?: string;
    method_used?: string;
    confidence_level?: "normal" | "degraded" | "low";
    history_hours_observed: number;
    history_hours_used?: number;
    seven_day_supported?: boolean;
    seven_day_note?: string;
    current_power_kw: number;
    predicted_next_hour_kwh: number;
    predicted_24h_total_kwh: number;
    next_24h_total_kwh?: number;
    next_7d_total_kwh?: number | null;
    expected_24h_bill_inr?: number;
    expected_monthly_kwh?: number;
    expected_monthly_bill_inr?: number;
    trend: "rising" | "falling" | "steady";
    trend_delta_pct?: number;
    peak_period?: EnergyForecastResult["peak_period"];
    points: Array<{ timestamp_utc: string; predicted_kwh: number; method: string }>;
    hourly_forecast?: EnergyForecastResult["hourly_forecast"];
    daily_forecast?: EnergyForecastResult["daily_forecast"];
    historical_vs_forecast?: EnergyForecastResult["historical_vs_forecast"];
  };
  nilm: {
    eligible?: boolean;
    status_code?: string;
    capability_label?: string;
    provenance_disclosure?: string;
    model_name: string;
    model_version: string;
    points_analyzed: number;
    aggregate_energy_kwh: number;
    disaggregated_energy_kwh: number;
    unallocated_residual_kwh: number;
    summary_by_circuit?: NilmCircuitSummary[];
    comparison: Array<{
      circuit_code: string;
      display_name: string;
      ai_predicted_power_w: number;
      ai_predicted_state: string;
      simulator_actual_power_w: number;
      simulator_actual_state: string;
      active_simulator_appliances: string[];
      is_measured: boolean;
    }>;
  };
  anomaly_detection: {
    status: "normal" | "anomaly_detected";
    anomaly_detected: boolean;
    anomaly_score: number;
    timestamp: string;
    possible_cause: string;
    alerts_count: number;
    recent_alerts: Array<Record<string, unknown>>;
    recommendation_result?: EnergyRecommendationResult;
    summary?: EnergySummaryResult;
  };
  recommendation_result?: EnergyRecommendationResult;
  summary?: EnergySummaryResult;
}

export type LiveStepKey = "forecasting" | "nilm" | "anomaly";

export type SequentialStepStatus = "waiting" | "running" | "completed" | "failed";

export interface LiveStepState {
  status: SequentialStepStatus;
  lastUpdatedUtc: string | null;
  readingsCount: number | null;
  windowStartUtc: string | null;
  windowEndUtc: string | null;
  error: string | null;
}

export type LiveSequentialSteps = Record<LiveStepKey, LiveStepState>;

export interface LiveStepApiResponse<K extends LiveStepKey = LiveStepKey> {
  step: K;
  source: string;
  readings_count: number;
  window_start_utc: string;
  window_end_utc: string;
  completed_at_utc: string;
  result: K extends "forecasting"
    ? VirtualMeterAiAnalysis["forecasting"]
    : K extends "nilm"
      ? VirtualMeterAiAnalysis["nilm"]
      : VirtualMeterAiAnalysis["anomaly_detection"];
}

export interface LiveHealthResponse {
  status: string;
  source: string;
  stored_readings: number;
  min_window_readings?: number;
  latest_timestamp: string | null;
  websocket_supported: boolean;
}
