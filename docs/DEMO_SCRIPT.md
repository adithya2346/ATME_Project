# ENERGIX AI — 2-Minute Demo Script

**Presenter:** Member 3
**Setup before the demo**
1. Start the backend in a separate terminal:

   ```bash
   python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
   ```

2. Start the dashboard:

   ```bash
   streamlit run dashboard/app.py
   ```

3. Confirm the header badges read **DATA SOURCE: REAL** and **METRICS: VERIFIED** before you begin.
   If the backend is down, the badges read **OFFLINE** and the script's offline note applies.

---

## Script (approx. 2 minutes)

### 0:00–0:15 — Introduction

> "Hi, we're Team ENERGIX AI. We forecast hourly building energy consumption and turn that
> forecast into concrete optimization recommendations. I'll show you the dashboard, which is
> the decision layer of our system."

### 0:15–0:30 — Problem

> "Buildings keep drawing energy long after people leave — overnight base load and weekend
> consumption. The problem isn't only the bill; it's that nobody sees the waste until after
> the month is over. We make it visible *before* it happens."

### 0:30–0:45 — Building selection

> "Everything is driven by the live backend. I select a building here—"
> *(open the sidebar, pick a building)*
> "—and the forecast, the metrics and the recommendations all refresh for that building.
> The badges at the top tell you exactly what you're looking at: the data source, the training
> status, and whether the accuracy figures are verified."

### 0:45–1:10 — Historical chart

> "This is the historical view. The solid blue line is measured consumption; the dotted orange
> line is what our model predicted. The shaded green band is the forecast window.
> The model is tracking the real load closely."
>
> **Disclosure:** "Important — this is the **BDG2** historical dataset, US/Central time, not live
> Indian consumption, and the evaluation month is **December 2017**."

### 1:10–1:30 — Next 24-hour forecast

> "Here is the next 24 hours, hour by hour. The red bar is the predicted peak hour.
> Our KPIs summarise it: **total predicted consumption**, **peak consumption**, and **peak hour**."
>
> **Disclosure:** "This window is **January 1st, 2018** — it's the dataset's forecast origin,
> not a forecast for today."

### 1:30–1:45 — Model performance

> "On accuracy: model MAPE is **9.67%** against a seasonal baseline of **11.89%** — an
> **18.63% reduction in forecasting error**."
>
> **Disclosure:** "That's a reduction in *forecasting error*, not an electricity saving.
> And these numbers only appear because the backend marks them as verified."

### 1:45–2:05 — Recommendations

> "Finally, the recommendations, served per building by our API. For example, night-time base
> load: roughly **1.77 million kWh** or **INR 1.4 crore** across our estimate period, with an
> average of about **2,426 kWh per day**."
>
> **Disclosure:** "I want to be explicit — these are **hypothetical opportunities over 731 days,
> from 2016 to 2017**, at an assumed tariff of INR 8 per kWh. They are **not measured savings**."

### 2:05–2:15 — Closing

> "So: we forecast hourly consumption with measurable accuracy, we identify the peak and the
> wasted load, and we hand the operator concrete, explainable actions — with every assumption
> disclosed. Thank you."

---

## Likely judge questions and short answers

**Is the data real?**
> It's real measured data, but from the public **BDG2** dataset (Hog site, US/Central), not our
> own campus and not live. We label it clearly as historical external-site data.

**Is this real-time forecasting?**
> No. The model forecasts the next 24 hours from a fixed historical origin — **2018-01-01**.
> It demonstrates the method; deploying it live would require connecting a live meter feed and
> origin-available weather.

**How accurate is the model?**
> Model MAPE is **9.673%** versus a weekly seasonal baseline of **11.887%**, evaluated on an
> untouched test month — **December 2–31, 2017**. Accuracy varies by building; percentage error
> is sensitive to buildings with small loads.

**What does 18.63% mean?**
> It is the **reduction in forecasting error** relative to the baseline:
> `(11.887 − 9.673) / 11.887 ≈ 18.63%`. It is **not** an electricity or bill saving.

**Are the estimated savings measured?**
> No. They are **hypothetical estimates** over **731 days (2016-01-01 to 2017-12-31)** using an
> assumed tariff of INR 8.00/kWh and conservative capture assumptions. Nothing was measured on site.

**How can this be deployed in an actual building?**
> Point the data layer at the building's meter and weather feeds, retrain on that building's
> history, keep the same API and dashboard, and — critically — **measure** post-implementation
> consumption to verify any savings before making claims.

---

## Offline contingency

If the backend is unavailable during the demo:
- The header badges switch to **DATA SOURCE: OFFLINE** and a banner explains that verified local
  dataset artifacts are being shown.
- The forecast, historical chart and KPIs still work from local data.
- If metrics can't be verified, the accuracy card is **hidden** and a status message is shown.
- If no data is available at all, the dashboard shows a labelled **SAMPLE** warning and never
  presents sample values as real results.
