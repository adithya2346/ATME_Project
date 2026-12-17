# Data quality report

Mode: **real**; dataset: Building Data Genome Project 2 — cleaned electricity.
Source: https://github.com/buds-lab/building-data-genome-project-2; license: Attribution-ShareAlike 4.0 (repository LICENSE).
Timezone: naive local standard time (US/Central); DST ignored per BDG2. Units: hourly kWh and degrees Celsius.

## Selected buildings

| Building | Site | Primary usage |
|---|---|---|
| Hog_education_Casandra | Hog | Education |
| Hog_education_Donnie | Hog | Education |
| Hog_education_Jewel | Hog | Education |

Same-site education trio ranked by observed nonnegative coverage; lexical ties; no model accuracy used.

## Measurements

- raw_rows: 52632
- clean_rows: 52632
- duplicates: 0
- weather_duplicates: 0
- invalid_readings: 0
- missing_before: 0
- missing_after: 0
- imputed: 0
- outliers_flagged: 0
- threshold_fit_before: 2017-11-02 00:00:00
- weather_join_coverage: 0.9997720018239854
- temperature_missing_after: 0
- data_start: 2016-01-01T00:00:00
- data_end: 2017-12-31T23:00:00
- alignment_rows_removed: 0

## Processing decisions

- Duplicate policy: keep the first input observation for each timestamp/entity.
- Align buildings to the shared hourly timeline. Missing timestamps become empty rows.
- Negative/nonfinite consumption is invalid and cannot become ground truth.
- Closed gaps up to 3 hours use the previous observed value; longer and trailing gaps stay empty.
- Imputations are unavailable to forecasts until the closing observation arrives; its value is not used.
- Weather joins use site and timestamp, never a global temperature average.
- Training-period 3-IQR thresholds flag readings only; peaks are retained.
- Original missing/invalid readings remain empty in forecast actuals and are excluded from training/scoring.
- Local standard timestamps remain naive ISO 8601. No UTC conversion or DST insertion/removal.

## Outlier thresholds

```json
{
  "Hog_education_Casandra": {
    "lower": -1031.3102500000002,
    "upper": 3213.9185
  },
  "Hog_education_Donnie": {
    "lower": -330.93775,
    "upper": 501.10675000000003
  },
  "Hog_education_Jewel": {
    "lower": -32.040249999999986,
    "upper": 162.20274999999998
  }
}
```

## Remaining missing intervals

```json
[]
```

## Limitations

Cleaned BDG2 removes outliers/zeros retrospectively; benchmark is conditional on this released dataset, not raw online meter processing.
Historical weather is lagged, not a weather forecast. Fixed New Year/Christmas flags are not a local campus holiday calendar.
