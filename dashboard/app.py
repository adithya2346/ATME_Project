"""ENERGIX AI — Streamlit + Plotly dashboard (Member 3).

A single-screen energy-intelligence view built on Member 2's FastAPI backend
and Member 1's verified forecasting artifacts. The dashboard is read-only: it
never trains models, never fabricates metrics or savings and clearly discloses
offline/sample data.

Run with:
    streamlit run dashboard/app.py
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import data_access as da
import realtime_views as rv

# ---------------------------------------------------------------------------
# Page configuration and styling
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="ENERGIX AI — Energy Forecasting & Optimization",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
      .block-container {padding-top: 2.2rem; padding-bottom: 1.5rem;}
      .exai-sub {color: #6b7280; font-size: 1.02rem; margin-top: -0.4rem;}
      .exai-badges {display: flex; flex-wrap: wrap; gap: 0.5rem; margin: 0.35rem 0 0.6rem 0;}
      .exai-badge {
          display: inline-flex; align-items: center; gap: 0.35rem;
          padding: 0.28rem 0.7rem; border-radius: 999px;
          font-size: 0.82rem; font-weight: 600; letter-spacing: 0.02em;
      }
      .exai-card {
          border: 1px solid #e5e7eb; border-radius: 0.6rem;
          padding: 0.9rem 1.1rem; margin-bottom: 0.7rem; background: #ffffff;
          color: #1f2937;
      }
      .exai-card h4 {margin: 0 0 0.35rem 0; color: #111827;}
      .exai-card p {color: #374151;}
      .exai-kpi {font-size: 1.9rem; font-weight: 700; color: #111827;}
      .exai-kpi-label {font-size: 0.85rem; color: #6b7280; text-transform: uppercase; letter-spacing: 0.03em;}
      .exai-foot {font-size: 0.85rem; color: #4b5563; line-height: 1.5rem;}
    </style>
    """,
    unsafe_allow_html=True,
)

# Verified disclosure text — mirrors Members 1 and 2, never invented here.
DISCLOSURE_FORECAST_WINDOW = (
    "The forecast window is **2018-01-01** (dataset forecast origin 2017-12-31 23:00:00 "
    "local standard time). It is **not** a live forecast for today."
)
DISCLOSURE_DATASET = (
    "Historical data is the **Building Data Genome Project 2 (BDG2)** dataset, "
    "Hog site, US/Central, naive local standard time. It is **not** live Indian "
    "building consumption."
)
DISCLOSURE_METRICS = (
    "The **18.63%** figure is a reduction in **forecasting error**, not an electricity or "
    "bill saving."
)
DISCLOSURE_RECOMMENDATIONS = (
    "All recommendation savings are **hypothetical estimates** over the 731-day period "
    "2016-01-01 to 2017-12-31 (tariff assumption INR 8.00/kWh). They are **not measured** "
    "savings."
)

_TONES = {
    "real": ("#065f46", "#d1fae5"),
    "offline": ("#92400e", "#fef3c7"),
    "sample": ("#6b21a8", "#f3e8ff"),
    "verified": ("#065f46", "#d1fae5"),
    "unverified": ("#991b1b", "#fee2e2"),
    "neutral": ("#1f2937", "#e5e7eb"),
    "info": ("#1e40af", "#dbeafe"),
}


def _badge(label: str, value: str, tone: str = "neutral") -> str:
    """Return a single inline HTML badge."""
    fg, bg = _TONES.get(tone, _TONES["neutral"])
    return f'<span class="exai-badge" style="color:{fg};background:{bg};">{label}: {value}</span>'


def _badges_row(badges: list[str]) -> None:
    st.markdown(f'<div class="exai-badges">{"".join(badges)}</div>', unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Cached data loaders
# ---------------------------------------------------------------------------


@st.cache_data(ttl=30, show_spinner=False)
def load_buildings() -> da.BuildingsResult:
    return da.get_buildings()


@st.cache_data(ttl=30, show_spinner=False)
def load_forecast(building_id: str) -> da.ForecastResult:
    return da.get_forecast(building_id)


@st.cache_data(ttl=30, show_spinner=False)
def load_metrics() -> da.MetricsResult:
    return da.get_metrics()


@st.cache_data(ttl=30, show_spinner=False)
def load_recommendations(building_id: str) -> da.RecommendationsResult:
    return da.get_recommendations(building_id)


# ---------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------


def render_header(buildings_result: da.BuildingsResult, metrics_result: da.MetricsResult) -> None:
    """Render the title, subtitle and authenticity badges."""
    st.markdown("## ⚡ ENERGY FORECASTING & OPTIMIZATION")
    st.markdown('<div class="exai-sub">AI-Powered Energy Intelligence</div>', unsafe_allow_html=True)

    source_tone = {
        da.DATA_SOURCE_REAL: "real",
        da.DATA_SOURCE_OFFLINE: "offline",
        da.DATA_SOURCE_UNAVAILABLE: "unverified",
    }.get(buildings_result.data_source, "unverified")

    training_status = (metrics_result.training_status or da.DATA_SOURCE_UNKNOWN).upper()
    if metrics_result.verified:
        metrics_badge = _badge("METRICS", "VERIFIED", "verified")
    elif metrics_result.mape is None:
        metrics_badge = _badge("METRICS", "UNAVAILABLE", "unverified")
    else:
        metrics_badge = _badge("METRICS", "UNVERIFIED", "unverified")

    _badges_row(
        [
            _badge("MODE", "HISTORICAL DATA", "info"),
            _badge("DATA SOURCE", da.data_source_label(buildings_result.data_source), source_tone),
            _badge("TRAINING", training_status, "info"),
            metrics_badge,
            _badge("DATASET", da.DATASET_LABEL, "neutral"),
            _badge("FORECAST DATE", da.FORECAST_DATE, "neutral"),
        ]
    )


def render_kpi_cards(summary: dict) -> None:
    """Render the next-24-hour KPI cards."""
    st.markdown("#### Next 24-Hour Forecast — 2018-01-01")
    st.caption(
        "Predicted consumption for the dataset forecast window (2017-12-31 23:00 origin). "
        "Not a live forecast for today."
    )

    total = summary.get("total_kwh")
    peak = summary.get("peak_kwh")
    peak_ts = summary.get("peak_timestamp")
    count = summary.get("count", 0)

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total predicted (24h)", f"{total:,.0f} kWh" if total is not None else "—")
    col2.metric("Peak predicted hour", f"{peak:,.0f} kWh" if peak is not None else "—")
    col3.metric(
        "Peak hour",
        peak_ts.strftime("%Y-%m-%d %H:%M") if isinstance(peak_ts, pd.Timestamp) else "—",
    )
    col4.metric("Forecast hours", f"{count}")


def render_historical_chart(df: pd.DataFrame, historical: pd.DataFrame, future: pd.DataFrame) -> None:
    """Actual vs predicted time series with the forecast window emphasised."""
    st.markdown("#### Historical Actual vs Predicted Consumption")

    if df.empty:
        st.info("No forecast data is available to display.")
        return

    fig = go.Figure()

    if not historical.empty:
        fig.add_trace(
            go.Scatter(
                x=historical["timestamp"],
                y=historical["actual_kwh"],
                name="Actual (measured)",
                mode="lines",
                line=dict(color="#1d4ed8", width=2),
                hovertemplate="%{x|%Y-%m-%d %H:%M}<br>Actual: %{y:,.1f} kWh<extra></extra>",
            )
        )

    fig.add_trace(
        go.Scatter(
            x=df["timestamp"],
            y=df["predicted_kwh"],
            name="Predicted",
            mode="lines",
            line=dict(color="#f59e0b", width=1.6, dash="dot"),
            hovertemplate="%{x|%Y-%m-%d %H:%M}<br>Predicted: %{y:,.1f} kWh<extra></extra>",
        )
    )

    if not future.empty:
        fig.add_vrect(
            x0=future["timestamp"].min(),
            x1=future["timestamp"].max(),
            fillcolor="rgba(16,185,129,0.15)",
            line_width=0,
            annotation_text="Forecast window (2018-01-01)",
            annotation_position="top left",
            annotation_font_size=12,
        )

    fig.update_layout(
        height=420,
        margin=dict(l=10, r=10, t=30, b=10),
        xaxis_title="Timestamp (local standard time)",
        yaxis_title="Energy (kWh)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        hovermode="x unified",
    )
    st.plotly_chart(fig, width="stretch")
    st.caption(
        "Historical evaluation period: December 2–31, 2017. Future actual consumption is "
        "unavailable and is not plotted."
    )


def render_forecast_chart(future: pd.DataFrame, summary: dict) -> None:
    """Hourly next-24-hour forecast bar chart with the peak hour highlighted."""
    st.markdown("#### Next 24-Hour Forecast (Hourly)")

    if future.empty:
        st.info("No future forecast records are available to display.")
        return

    peak_ts = summary.get("peak_timestamp")
    colors = [
        "#dc2626" if isinstance(peak_ts, pd.Timestamp) and ts == peak_ts else "#3b82f6"
        for ts in future["timestamp"]
    ]

    fig = go.Figure(
        go.Bar(
            x=future["timestamp"],
            y=future["predicted_kwh"],
            marker_color=colors,
            hovertemplate="%{x|%Y-%m-%d %H:%M}<br>Predicted: %{y:,.1f} kWh<extra></extra>",
        )
    )
    fig.update_layout(
        height=340,
        margin=dict(l=10, r=10, t=30, b=10),
        xaxis_title="Hour (2018-01-01, local standard time)",
        yaxis_title="Predicted energy (kWh)",
        showlegend=False,
    )
    st.plotly_chart(fig, width="stretch")
    st.caption("Red bar = predicted peak hour.")


def render_metrics_card(metrics_result: da.MetricsResult) -> None:
    """Model performance card, shown only with verified metrics."""
    st.markdown("#### Model Performance")

    if metrics_result.mape is None or metrics_result.baseline_mape is None:
        st.info(
            "Verified model metrics are unavailable. Accuracy claims are hidden until the "
            "backend confirms verification."
        )
        return

    if not metrics_result.verified:
        st.warning(
            "Metrics were returned but are **not verified**. Accuracy figures are hidden to "
            "avoid presenting unverified results."
        )
        return

    reduction = da.compute_error_reduction(metrics_result.mape, metrics_result.baseline_mape)

    col1, col2, col3 = st.columns(3)
    col1.metric("Model MAPE", f"{metrics_result.mape:.2f}%")
    col2.metric("Baseline MAPE", f"{metrics_result.baseline_mape:.2f}%")
    col3.metric(
        "Forecasting error reduction",
        f"{reduction:.2f}%" if reduction is not None else "—",
        help="Reduction in forecasting error, not electricity savings.",
    )
    st.caption(
        f"Evaluation period: {da.EVALUATION_PERIOD_LABEL}. "
        "This is a reduction in forecasting error, not a measured electricity saving."
    )


def render_recommendation_cards(rec_result: da.RecommendationsResult) -> None:
    """Render building-specific optimization recommendations."""
    st.markdown("#### Optimization Recommendations")

    if not rec_result.recommendations:
        if rec_result.error:
            st.info(
                "Recommendations are unavailable — the backend could not provide them. "
                "No recommendations are invented offline."
            )
        else:
            st.info("No optimization recommendations were returned for this building.")
        return

    st.caption(
        "Hypothetical opportunities estimated over 731 days (2016-01-01 to 2017-12-31) at an "
        f"assumed tariff of INR {da.ELECTRICITY_TARIFF_INR_PER_KWH:.2f}/kWh. Not measured savings."
    )

    for rec in rec_result.recommendations:
        with st.container(border=True):
            st.markdown(f"##### {rec['title']}")
            if rec.get("reason"):
                st.caption(rec["reason"])

            c1, c2, c3 = st.columns(3)
            c1.metric("Estimated opportunity", f"{rec['saving_kwh']:,.0f} kWh")
            c2.metric("Estimated monetary value", f"INR {rec['saving_inr']:,.0f}")
            daily = rec.get("daily_kwh")
            c3.metric("Estimated average", f"{daily:,.1f} kWh/day" if daily is not None else "—")

            st.caption(
                f"Estimation period: {da.RECOMMENDATION_PERIOD_LABEL}. "
                "Values are estimated opportunities, not measured savings."
            )


def render_footer(buildings_result: da.BuildingsResult, forecast_result: da.ForecastResult, metrics_result: da.MetricsResult) -> None:
    """Render data-authenticity disclosures and any collected warnings."""
    notes: list[str] = []
    for result in (buildings_result, forecast_result, metrics_result):
        notes.extend(getattr(result, "warnings", []) or [])

    if notes:
        with st.expander("Data notes", expanded=False):
            for note in notes:
                st.write(f"- {note}")
            if buildings_result.error:
                st.write(f"- Backend status: {buildings_result.error}")

    st.divider()
    st.markdown("##### Data authenticity & limitations")
    st.markdown(
        f"- {DISCLOSURE_DATASET}\n"
        f"- {DISCLOSURE_FORECAST_WINDOW}\n"
        f"- {DISCLOSURE_METRICS}\n"
        f"- {DISCLOSURE_RECOMMENDATIONS}\n"
        f"- Data source label for this session: "
        f"**{da.data_source_label(buildings_result.data_source)}**."
    )


# ---------------------------------------------------------------------------
# Main application
# ---------------------------------------------------------------------------


def main() -> None:
    """Assemble the dashboard across Historical, Simulation Replay, and Live modes."""
    with st.sidebar:
        st.markdown("### Operating Mode")
        mode_choice = st.radio(
            "Select mode",
            ["HISTORICAL", "SIMULATION REPLAY", "LIVE"],
            index=0,
            label_visibility="collapsed",
        )

    if mode_choice == "SIMULATION REPLAY":
        rv.render_realtime_or_replay_mode("replay")
        return
    if mode_choice == "LIVE":
        rv.render_realtime_or_replay_mode("live")
        return

    buildings_result = load_buildings()

    if not buildings_result.buildings:
        st.error(
            "No buildings are available. The backend may be offline and no local dataset was "
            "found. Start the backend with: "
            "`python -m uvicorn api.main:app --host 127.0.0.1 --port 8000`"
        )
        render_header(buildings_result, load_metrics())
        render_footer(buildings_result, da.ForecastResult(), load_metrics())
        return

    with st.sidebar:
        st.markdown("### Controls")
        building_id = st.selectbox("Select building", buildings_result.buildings, index=0)
        if st.button("Refresh data", width="stretch"):
            st.cache_data.clear()
            st.rerun()
        st.caption(f"Backend: `{da.API_BASE_URL}`")
        st.caption(f"Data source: **{da.data_source_label(buildings_result.data_source)}**")

    forecast_result = load_forecast(building_id)
    metrics_result = load_metrics()
    rec_result = load_recommendations(building_id)

    render_header(buildings_result, metrics_result)

    if (
        buildings_result.data_source == da.DATA_SOURCE_UNAVAILABLE
        or forecast_result.data_source == da.DATA_SOURCE_UNAVAILABLE
    ):
        st.error(
            "DATA UNAVAILABLE — Backend and verified local dataset artifacts are missing. "
            "Start FastAPI (`python -m uvicorn api.main:app --port 8000`) or regenerate verified outputs with `python -m model.run`."
        )
    elif buildings_result.data_source == da.DATA_SOURCE_OFFLINE or forecast_result.data_source == da.DATA_SOURCE_OFFLINE:
        st.info("Backend unavailable — showing verified local dataset artifacts in OFFLINE mode.")

    origin = da.resolve_forecast_origin()
    historical, future = da.split_forecast(forecast_result.df, origin)
    summary = da.summarize_next_24h(future)

    render_kpi_cards(summary)

    st.divider()
    render_historical_chart(forecast_result.df, historical, future)

    st.divider()
    left, right = st.columns([3, 2])
    with left:
        render_forecast_chart(future, summary)
    with right:
        render_metrics_card(metrics_result)

    st.divider()
    render_recommendation_cards(rec_result)

    render_footer(buildings_result, forecast_result, metrics_result)


if __name__ == "__main__":
    main()
