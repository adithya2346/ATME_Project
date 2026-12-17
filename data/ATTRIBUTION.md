# Dataset Attribution and Share-Alike Notice

> **Important Scope Notice:** This notice governs **derived dataset artifacts only**. It is **not a code license** and does not grant or impose a code license on the source code in this repository.

## 1. Building Data Genome Project 2 (BDG2) — Derived Data Notice

Derived dataset artifacts in `data/` — including `data/clean.csv`, `data/forecast.csv`, and locally materialized multi-domain files such as `data/processed/canonical_hourly.csv.gz` — are adapted from **The Building Data Genome Project 2 (BDG2)** released under the **Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)** / upstream repository license.

- **Upstream Repository:** <https://github.com/buds-lab/building-data-genome-project-2>
- **Upstream License:** [Attribution-ShareAlike 4.0 (repository LICENSE)](https://github.com/buds-lab/building-data-genome-project-2/blob/master/LICENSE)
- **Required Citation / Attribution:**
  Miller, C., Kathirgamanathan, A., Picchetti, B., Arjunan, P., Park, J. Y., Nagy, Z., Raftery, P., Hobson, B. W., Shi, Z., & Meggers, F. (2020). *The Building Data Genome Project 2, energy meter data from the ASHRAE Great Energy Predictor III competition*. Scientific Data, 7, 368. <https://doi.org/10.1038/s41597-020-00712-x>

### Modifications Made in Derived BDG2 Files
- **Subsetting & Selection:** Filtered `electricity_cleaned.csv` and `metadata.csv` to the selected `Hog` Education trio (`Hog_education_Casandra`, `Hog_education_Donnie`, `Hog_education_Jewel`) and verified cohort subsets (`72` buildings in `canonical_hourly.csv.gz`).
- **Cleaning & Alignment:** Joined hourly meter readings with site weather (`weather.csv` `airTemperature` as `temp_c`), retained verified local standard timestamps, flagged outliers, and generated holdout forecasts (`data/forecast.csv`).

### Share-Alike Redistribution Condition
If you redistribute or build upon `data/clean.csv`, `data/forecast.csv`, `data/processed/canonical_hourly.csv.gz`, or other BDG2-derived data files from this repository, you must preserve this attribution, indicate any further modifications made, and distribute the derived data under the same **CC BY-SA 4.0** / upstream repository share-alike terms.

## 2. Other External Public Datasets (When Downloaded Locally)
- **UCI Individual Household Electric Power Consumption (ID 235):** Licensed under **CC BY 4.0** (`Hebrail, G., & Berard, A., 2006`, <https://doi.org/10.24432/C58K54>). Derived 1-minute NILM evaluation slices in `data/processed/` retain UCI attribution.
- **UCI Steel Industry Energy Consumption (ID 851):** Licensed under **CC BY 4.0** (`Sathishkumar, V. E., & Cho, Y., 2020`, <https://doi.org/10.24432/C52G8C>).
- **Open-Meteo Weather Output (Live Runtime UI):** Licensed under **CC BY 4.0** (<https://open-meteo.com/>).
