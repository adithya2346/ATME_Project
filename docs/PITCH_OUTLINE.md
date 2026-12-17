# ENERGIX AI — Hackathon Pitch Outline (5 slides)

**Project:** AI-Based Energy Consumption Forecasting and Optimization
**Presenters:** Member 1 (data + model), Member 2 (API + recommendations), Member 3 (dashboard + pitch)

> All numbers in this deck are the verified outputs of the project's own pipeline.
> Nothing here is estimated by hand or invented for the pitch.

---

## Slide 1 — The Problem

**Headline:** Buildings waste energy we cannot see coming.

**Bullet points**
- Commercial and campus buildings draw significant energy outside occupied hours — overnight base load, weekends and holidays.
- Energy managers usually see a bill **after** the fact, not a forecast **before** it.
- Without an hourly forecast, it is impossible to plan load shifting, HVAC setbacks or maintenance windows.

**Visual suggestion**
- A single line chart of one building's hourly consumption with the night-time block shaded and a callout: "load continues after occupants leave".

**Speaker notes**
- Open with the fact that forecasting alone does not save energy — it creates the visibility that makes savings decisions possible.
- Emphasise the problem is *visibility and timing*, not just total consumption.

---

## Slide 2 — Our Solution

**Headline:** Forecast the building, then recommend the action.

**Bullet points**
- **Historical data:** hourly electricity for three education buildings from the BDG2 dataset.
- **Machine-learning forecasting:** a global LightGBM model producing hourly kWh forecasts per building.
- **Building-level energy intelligence:** a FastAPI backend that serves forecasts, metrics and recommendations.
- **Optimization recommendations:** explainable, rule-based actions with estimated energy and monetary opportunities.

**Visual suggestion**
- The architecture diagram (see `ARCHITECTURE.md`): dataset → model → API → dashboard.

**Speaker notes**
- Stress the clean three-part split: Member 1 owns data and model, Member 2 owns the API and recommendation engine, Member 3 owns the dashboard.
- Say clearly: this is a **decision-support** system, not an automated control system.

---

## Slide 3 — Model Performance

**Headline:** A forecast that beats the seasonal baseline.

**Verified figures**
- Model MAPE: **9.673%**
- Baseline MAPE (weekly seasonal naive): **11.887%**
- **Forecasting error reduction: 18.63%**
- Evaluation period: **December 2–31, 2017** (720 hourly test points per building)

**Visual suggestion**
- The dashboard's "Historical Actual vs Predicted" chart, plus three large KPI numbers.

**Speaker notes**
- The baseline is "same hour last week" — a strong, honest comparison.
- **Critical disclosure:** 18.63% is a reduction in **forecasting error**. It is **not** an electricity saving and **not** a bill reduction.
- The model was evaluated on an untouched test month and never tuned against it.

---

## Slide 4 — Optimization Opportunities

**Headline:** Where the energy is going, and what to do about it.

**Recommendation types (from the backend engine)**
- Reduce Night-Time Base Load — overnight consumption above a fraction of the daytime median.
- Curb Elevated Weekend Energy Consumption — weekend load close to weekday load.
- Shift Non-Essential Loads During Predicted Peak Demand — moves load in time (no assumed kWh reduction).
- Investigate Unusual Consumption Spikes — isolated statistical outliers.

**Building-specific estimates (example: Hog_education_Casandra)**
- Night-Time Base Load: **1,773,633 kWh** / **INR 14,189,068** over the estimate period (~2,426 kWh/day).
- Weekend Waste: **646,960 kWh** / **INR 5,175,683** (~885 kWh/day).

**Visual suggestion**
- The dashboard's recommendation cards side by side with the next-24-hour forecast chart.

**Speaker notes**
- **Mandatory disclosure:** every saving figure is a **hypothetical estimate** across **731 days (2016-01-01 to 2017-12-31)**, using an assumed tariff of **INR 8.00/kWh** and conservative capture assumptions (night 50%, weekend 40%).
- These are **not measured savings**. No savings were measured; the recommendations describe where energy *could* be reduced if the actions were implemented and verified.

---

## Slide 5 — Dashboard, Architecture and Future Scope

**Headline:** One screen from data to decision.

**Bullet points**
- **Dashboard demo:** 3-mode switcher (**HISTORICAL DATA**, **SIMULATION REPLAY**, **LIVE**), building selector, next-24-hour KPIs, historical/live consumption charts, rolling out-of-sample accuracy, recommendation cards.
- **Architecture:** BDG2 / Live `POST /readings` → SQLite WAL persistence → LightGBM → FastAPI + scheduler → Streamlit + Plotly, with local offline fallback in Historical mode.
- **Potential operations use:** HVAC scheduling, load shifting, maintenance triage, sustainability reporting.
- **Limitations:** BDG2 external-site training, no physical campus sub-meter feed connected yet, no live weather forecast feed, illustrative savings rather than measured savings, no uncertainty intervals.
- **Future scope:** connect physical campus meters via `POST /readings`, retrain & validate on campus meter + local weather history, add probabilistic (interval) forecasts, and measure post-deployment savings independently.

**Visual suggestion**
- Screenshot of the running dashboard with the authenticity badges visible.

**Speaker notes**
- Close on honesty: the system is accurate *as a forecaster* and useful *as a decision aid*, and the roadmap is to prove savings with measurement rather than claiming them.

---

## Mandatory disclosures (include on every relevant slide)

1. **Dataset:** historical **BDG2** data, `site_id = Hog`, timezone **US/Central**, naive local standard time. It is **not** live Indian building consumption.
2. **Forecast window:** the next-24-hour forecast is for **2018-01-01**, with origin **2017-12-31 23:00:00**. It is **not** today's live forecast.
3. **Model performance:** Model MAPE **9.673%**, Baseline MAPE **11.887%**, forecasting error reduction **18.63%**, evaluation period **December 2–31, 2017**. The 18.63% is **forecasting error reduction**, not electricity savings.
4. **Recommendations:** all savings are **hypothetical estimates** over **731 days (2016-01-01 to 2017-12-31)** and are **not measured or guaranteed**.
