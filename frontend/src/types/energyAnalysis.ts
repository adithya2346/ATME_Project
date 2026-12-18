export type PipelineBuildingType = "House" | "Apartment" | "Office" | "College" | "Commercial";

export type PipelineStepStatus = "waiting" | "processing" | "completed" | "failed";

export interface EnergyUserDetailsForm {
  fullName: string;
  email: string;
  buildingType: PipelineBuildingType;
  occupants: number;
  areaSqft: number;
  location: string;
  tariffInrPerKwh: number;
  monthlyBudgetInr: number;
}

export interface CsvDataQualityReport {
  validRows: number;
  missingValues: number;
  invalidTimestamps: number;
  negativeValues: number;
  duplicateTimestamps: number;
  gapCount: number;
  samplingIntervalSeconds: number | null;
  startUtc: string | null;
  endUtc: string | null;
  parsedVia: "worker" | "main-thread";
}

export interface CsvClientPreview {
  valid: boolean;
  filename: string;
  fileSizeBytes: number;
  headers: string[];
  rowCount: number;
  missingValueCount: number;
  detectedTimestampCol: string | null;
  detectedValueCol: string | null;
  detectedValueUnit?: "kWh" | "kW" | "W" | null;
  quality?: CsvDataQualityReport;
  previewRows: Array<Record<string, string>>;
  error: string | null;
}

export interface EnergyStepState {
  status: PipelineStepStatus;
  error: string | null;
}

export interface EnergyForecastPoint {
  timestamp_utc: string;
  predicted_kwh: number;
  baseline_week_kwh: number | null;
  method: string;
}

export interface EnergyDailyForecast {
  date: string;
  predicted_kwh: number;
  estimated_bill_inr: number;
  is_recursive_projection: boolean;
}

export interface EnergyForecastResult {
  model_used: string;
  method_used?: string;
  confidence_level?: "normal" | "degraded" | "low";
  data_regime?: "normal" | "degraded" | "limited_history";
  history_hours_used: number;
  seven_day_supported: boolean;
  seven_day_note: string;
  next_24h_total_kwh: number;
  next_7d_total_kwh: number | null;
  expected_24h_bill_inr: number;
  expected_monthly_kwh: number;
  expected_monthly_bill_inr: number;
  trend: "increasing" | "decreasing" | "stable";
  trend_delta_pct: number;
  peak_period: {
    timestamp_utc: string;
    predicted_kwh: number;
  };
  hourly_forecast: EnergyForecastPoint[];
  daily_forecast: EnergyDailyForecast[];
  historical_vs_forecast: Array<{
    timestamp_utc: string;
    actual_kwh: number | null;
    predicted_kwh: number | null;
  }>;
}

export interface NilmCircuitSummary {
  appliance_type_code: string;
  display_name: string;
  appliance_id: string | null;
  user_confirmed: boolean;
  estimated_energy_kwh: number;
  share_of_aggregate: number;
  mean_power_w: number;
  peak_power_w: number;
  active_intervals: number;
  total_intervals: number;
  is_measured: boolean;
}

export interface NilmOperatingEvent {
  appliance_type_code: string;
  display_name: string;
  start_utc: string;
  end_utc: string;
  duration_intervals: number;
  peak_power_w: number;
  estimated_energy_kwh: number;
  is_measured: boolean;
}

export interface EnergyNilmResult {
  eligible: boolean;
  status_code: string;
  capability_label: string;
  is_measured: boolean;
  model_name: string;
  model_version?: string;
  points_analyzed?: number;
  data_quality_status?: string;
  supported_circuit_classes: string[];
  reasons: string[];
  applicability_limitations: string[];
  provenance_disclosure: string;
  aggregate_energy_kwh: number;
  disaggregated_energy_kwh: number;
  unallocated_residual_kwh: number;
  residual_share?: number;
  energy_conservation_verified?: boolean;
  summary_by_circuit: NilmCircuitSummary[];
  events: NilmOperatingEvent[];
  recommendations: Array<Record<string, unknown>>;
}

export interface EnergyRecommendationItem {
  title: string;
  source: string;
  priority: "High" | "Medium" | "Low";
  reason: string;
  suggested_change: string;
  recommended_schedule: string;
  estimated_monthly_saving_kwh: number;
  estimated_monthly_saving_inr: number;
  consumption_reduction_pct: number;
}

export interface EnergyHighConsumptionWarning {
  appliance_type_code: string;
  display_name: string;
  share_pct: number;
  estimated_energy_kwh: number;
  peak_power_w: number;
  severity: "High" | "Medium" | "Low";
  message: string;
}

export interface EnergyRecommendationResult {
  recommendations: EnergyRecommendationItem[];
  high_consumption_warnings: EnergyHighConsumptionWarning[];
  potential_monthly_saving_kwh: number;
  potential_monthly_saving_inr: number;
  potential_reduction_pct: number;
  budget_status: "over_budget" | "within_budget" | "no_budget_set";
  budget_variance_inr: number;
  per_occupant_daily_kwh: number;
  per_sqft_monthly_kwh: number;
  highest_consuming_segment: string;
  disclaimer: string;
}

export interface EnergySummaryResult {
  total_historical_kwh: number;
  analysis_span_days: number;
  next_24h_forecast_kwh: number;
  next_7d_forecast_kwh: number | null;
  highest_consuming_segment: string;
  estimated_monthly_bill_inr: number;
  monthly_budget_inr: number;
  budget_status: string;
  budget_variance_inr: number;
  potential_monthly_saving_kwh: number;
  potential_monthly_saving_inr: number;
  potential_reduction_pct: number;
  efficiency_insights: string[];
}

export interface EnergyAnalysisJobResponse {
  job_id?: string;
  generated_at_utc?: string;
  status: "processing" | "completed" | "failed";
  error?: string | null;
  user_details: {
    full_name: string;
    email: string;
    building_type: string;
    normalized_category: string;
    occupants: number;
    area_sqft: number;
    floor_area_m2: number;
    location: string;
    tariff_inr_per_kwh: number;
    monthly_budget_inr: number;
  };
  csv_metadata: {
    filename: string;
    file_size_bytes: number;
    sampling_interval_seconds: number;
    value_source_column: string;
    value_source_unit: string;
    raw_rows: number;
    valid_rows: number;
    missing_values_count: number;
    duplicate_timestamps_dropped: number;
    imputed_intervals: number;
    preview_rows: Array<{ timestamp_utc: string; energy_kwh: number; temperature_c: number | null }>;
  };
  steps: {
    forecasting: EnergyStepState;
    nilm: EnergyStepState;
    recommendations: EnergyStepState;
  };
  forecast_result: EnergyForecastResult | null;
  nilm_result: EnergyNilmResult | null;
  recommendation_result: EnergyRecommendationResult | null;
  summary: EnergySummaryResult | null;
}
