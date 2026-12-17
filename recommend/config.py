"""Configuration constants and documented assumptions for ENERGIX AI recommendations."""

from pathlib import Path

# Default data input paths (owned by Member 1; read-only for Member 2)
CLEAN_CSV_PATH: Path = Path("data/clean.csv")
FORECAST_CSV_PATH: Path = Path("data/forecast.csv")

# Illustrative electricity tariff assumption (INR per kWh) for an Indian campus scenario.
# NOTE: No site-specific tariff exists in BDG2 (US/Central site Hog); this constant is a
# configurable illustrative scenario rather than a measured site rate.
ELECTRICITY_TARIFF_INR_PER_KWH: float = 8.0

# Illustrative grid CO2 emission factor assumption (kg CO2 per kWh).
# Based on India Central Electricity Authority (CEA) CO2 Baseline Database weighted-average
# grid emission factor (~0.71 kg CO2/kWh) as a configurable illustrative assumption;
# not a measured US/Central site emission factor.
CO2_EMISSION_FACTOR_KG_PER_KWH: float = 0.71

# Numeric validation and rounding limits for savings calculations
MIN_NON_NEGATIVE_VALUE: float = 0.0
MAX_CAPTURE_FACTOR: float = 1.0
SAVINGS_DECIMAL_PLACES: int = 2

# Rule 1: Night-time energy waste (22:00 through 05:59)
NIGHT_HOURS_START: int = 22
NIGHT_HOURS_END: int = 5
# Trigger if night-time average kWh exceeds 65% of the daytime median baseline
NIGHT_BASELINE_RATIO_THRESHOLD: float = 0.65
# Target night-time base load ratio relative to daytime median baseline
NIGHT_TARGET_RATIO: float = 0.45
# Conservative capture factor for excess night-time load reduction
NIGHT_SAVING_CAPTURE_FACTOR: float = 0.50

# Rule 2: Predicted peak demand
# Trigger if predicted_kwh exceeds 1.25x the historical median kWh
PEAK_DEMAND_RATIO_THRESHOLD: float = 1.25
# Fallback threshold (kWh) when historical data is unavailable
DEFAULT_PEAK_KWH_THRESHOLD: float = 50.0
# Peak-load shifting moves demand in time rather than reducing kWh; 0.0 unless
# genuine energy reduction is established.
PEAK_LOAD_SHIFT_SAVING_FACTOR: float = 0.0

# Rule 3: Weekend energy waste
# Trigger if weekend average kWh exceeds 85% of weekday average kWh
WEEKEND_TO_WEEKDAY_RATIO_THRESHOLD: float = 0.85
# Expected weekend base load ratio relative to weekday average (lower occupancy)
WEEKEND_TARGET_RATIO: float = 0.50
# Conservative capture factor for excess weekend consumption
WEEKEND_SAVING_CAPTURE_FACTOR: float = 0.40

# Rule 4: Unusual consumption spikes (statistical anomaly detection)
ANOMALY_MIN_HISTORY_POINTS: int = 6
ANOMALY_ROLLING_WINDOW: int = 5
# Modified Z-score threshold using Median Absolute Deviation (MAD)
ANOMALY_MAD_ZSCORE_THRESHOLD: float = 3.5
# Additional ratio guard over rolling median to avoid flagging normal operating peaks
ANOMALY_ROLLING_RATIO_THRESHOLD: float = 1.75
# Conservative fraction of anomalous excess assumed avoidable
ANOMALY_SAVING_CAPTURE_FACTOR: float = 0.50
