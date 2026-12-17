"""Real-Time (Live) and Simulation Replay dashboard panels for ENERGIX AI."""

from __future__ import annotations

import os
import time
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import data_access as da

_HEALTH_TONES = {
    "READY": ("#065f46", "#d1fae5"),
    "AWAITING_DATA": ("#1e40af", "#dbeafe"),
    "INSUFFICIENT_HISTORY": ("#92400e", "#fef3c7"),
    "STALE": ("#92400e", "#fef3c7"),
    "DEGRADED": ("#92400e", "#fef3c7"),
    "MODEL_UNAVAILABLE": ("#991b1b", "#fee2e2"),
    "DATABASE_UNAVAILABLE": ("#991b1b", "#fee2e2"),
    "ERROR": ("#991b1b", "#fee2e2"),
}


def _health_badge(label: str, value: str) -> str:
    fg, bg = _HEALTH_TONES.get(value, ("#1f2937", "#e5e7eb"))
    return f'<span class="exai-badge" style="color:{fg};background:{bg};">{label}: {value}</span>'


def _render_kpi_row(forecast_payload: dict | None, building_status: dict | None) -> None:
    c1, c2, c3, c4 = st.columns(4)
    if forecast_payload and forecast_payload.get("points"):
        pts = forecast_payload["points"]
        run = forecast_payload["run"]
        total_kwh = sum(float(p["predicted_kwh"]) for p in pts)
        peak_pt = max(pts, key=lambda p: float(p["predicted_kwh"]))
        c1.metric("Next Target Date", str(run["target_date_local"]))
        c2.metric("Predicted Day Total", f"{total_kwh:,.1f} kWh")
        c3.metric("Predicted Peak Hour", f"{float(peak_pt['predicted_kwh']):,.1f} kWh", help=str(peak_pt["timestamp_local"]))
        c4.metric("Forecast Origin", str(run["forecast_origin_local"])[:16])
    else:
        c1.metric("Next Target Date", "Awaiting forecast")
        c2.metric("Predicted Day Total", "—")
        c3.metric("Predicted Peak Hour", "—")
        c4.metric(
            "Ingested History",
            f"{building_status['history_hours']} h" if building_status else "0 h",
        )


def _render_readings_chart(readings_payload: dict | None, building_id: str, mode: str) -> None:
    st.subheader("Recent Ingested Consumption")
    if not readings_payload or not readings_payload.get("readings"):
        st.info(f"No readings ingested yet for `{building_id}` in `{mode}` mode.")
        return
    rows = readings_payload["readings"]
    df = pd.DataFrame(rows)
    df["ts"] = pd.to_datetime(df["timestamp_local"].str.slice(0, 19))
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=df["ts"],
            y=df["kwh"],
            mode="lines",
            name="Observed kWh",
            line={"color": "#1e40af", "width": 2},
        )
    )
    fig.update_layout(
        height=310,
        margin={"l": 20, "r": 20, "t": 25, "b": 20},
        xaxis_title="Building Local Time",
        yaxis_title="kWh",
        hovermode="x unified",
    )
    st.plotly_chart(fig, width="stretch")


def _render_dynamic_forecast_chart(forecast_payload: dict | None) -> None:
    st.subheader("Day-Ahead Forecast & Actuals")
    if not forecast_payload or not forecast_payload.get("points"):
        st.info("No day-ahead forecast generated yet for this building.")
        return
    pts = forecast_payload["points"]
    run = forecast_payload["run"]
    df = pd.DataFrame(pts)
    df["ts"] = pd.to_datetime(df["timestamp_local"].str.slice(0, 19))
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=df["ts"],
            y=df["predicted_kwh"],
            mode="lines+markers",
            name="Predicted kWh",
            line={"color": "#1e40af", "width": 2},
        )
    )
    has_actuals = df["actual_kwh"].notna().any()
    if has_actuals:
        fig.add_trace(
            go.Scatter(
                x=df["ts"],
                y=df["actual_kwh"],
                mode="lines+markers",
                name="Actual kWh",
                line={"color": "#065f46", "width": 2, "dash": "dot"},
            )
        )
    fig.update_layout(
        height=310,
        margin={"l": 20, "r": 20, "t": 25, "b": 20},
        xaxis_title=f"Target Date {run['target_date_local']} (v{run['version']}, {run['trigger']})",
        yaxis_title="kWh",
        hovermode="x unified",
    )
    st.plotly_chart(fig, width="stretch")


def _render_rolling_metrics_card(metrics_payload: dict | None) -> None:
    st.subheader("Rolling Out-of-Sample Accuracy")
    if not metrics_payload or metrics_payload.get("evaluated_points", 0) == 0:
        note = metrics_payload.get("note") if metrics_payload else "Rolling metrics unavailable."
        st.info(note)
        return
    c1, c2, c3 = st.columns(3)
    mape = metrics_payload.get("mape")
    b_mape = metrics_payload.get("baseline_mape")
    red = metrics_payload.get("relative_mape_reduction_pct")
    c1.metric("LightGBM MAPE", f"{mape:.2f}%" if mape is not None else "N/A")
    c2.metric("Baseline MAPE", f"{b_mape:.2f}%" if b_mape is not None else "N/A")
    c3.metric("Error Reduction", f"{red:.1f}%" if red is not None else "N/A")
    st.caption(
        f"Evaluated hours: {metrics_payload['evaluated_points']} | "
        f"MAE: {metrics_payload.get('mae')} kWh | RMSE: {metrics_payload.get('rmse')} kWh | "
        f"Model: `{metrics_payload.get('model_artifact')}`"
    )
    st.caption(str(metrics_payload.get("note", "")))


def _render_dynamic_recommendations(rec_payload: dict | None) -> None:
    st.subheader("Dynamic Optimization Recommendations")
    if not rec_payload:
        st.info("Recommendations unavailable.")
        return
    st.caption(str(rec_payload.get("assumptions_note", "")))
    recs = rec_payload.get("recommendations", [])
    if not recs:
        st.info("No threshold excesses detected in the current observed window.")
        return
    cols = st.columns(min(2, len(recs)))
    for idx, rec in enumerate(recs):
        with cols[idx % len(cols)]:
            saving_line = (
                f"Estimated savings: <strong>{rec['saving_kwh']:.1f} kWh</strong> "
                f"(₹{rec['saving_inr']:,.1f} illustrative)"
                if rec["saving_kwh"] > 0
                else "Load shifting (₹0.00 under flat tariff)"
            )
            st.markdown(
                f"""
                <div class="exai-card">
                  <h4>{rec['title']}</h4>
                  <p style="margin-bottom:0.4rem;">{rec['reason']}</p>
                  <p style="margin:0;font-weight:600;color:#1e40af;">{saving_line}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )


def render_realtime_or_replay_mode(mode: str) -> None:
    """Render Simulation Replay (`mode='replay'`) or Live (`mode='live'`) dashboard view."""
    assert mode in {"replay", "live"}

    status_payload, status_err = da.get_system_status(mode=mode)
    if status_err or status_payload is None:
        st.error(
            f"Cannot load `{mode.upper()}` status from FastAPI backend ({status_err}). "
            "Dynamic and replay modes require a running backend and never fabricate sample data."
        )
        return

    replay_status: dict[str, Any] | None = None
    if mode == "replay":
        replay_status, _ = da.get_replay_status_api()

    buildings_info = status_payload.get("buildings", [])
    building_ids = [b["building_id"] for b in buildings_info]

    with st.sidebar:
        st.markdown("### Controls")
        selected_bid = (
            st.selectbox("Select building", building_ids, index=0) if building_ids else None
        )
        api_key = st.text_input(
            "API Key (`X-API-Key`)",
            value=os.getenv("ENERGIX_API_KEY", ""),
            type="password",
            help="Required for replay controls and manual forecast triggers unless local dev override is enabled.",
        )

        if mode == "replay":
            st.markdown("#### Simulation Replay Controls")
            cur_speed = float(replay_status["speed"]) if replay_status else 24.0
            speed = st.slider("Replay speed (hr/sec)", min_value=1.0, max_value=120.0, value=min(120.0, max(1.0, cur_speed)), step=1.0)
            c_a, c_b = st.columns(2)
            if c_a.button("Start / Resume", width="stretch"):
                _, err = da.post_replay_action("start", {"speed": speed}, api_key=api_key)
                if err:
                    st.error(err)
                else:
                    st.rerun()
            if c_b.button("Pause", width="stretch"):
                _, err = da.post_replay_action("pause", {}, api_key=api_key)
                if err:
                    st.error(err)
                else:
                    st.rerun()
            c_c, c_d = st.columns(2)
            if c_c.button("Step +24h", width="stretch"):
                _, err = da.post_replay_action("step", {"steps": 24, "speed": speed}, api_key=api_key)
                if err:
                    st.error(err)
                else:
                    st.rerun()
            if c_d.button("Reset", width="stretch"):
                _, err = da.post_replay_action("reset", {}, api_key=api_key)
                if err:
                    st.error(err)
                else:
                    st.rerun()
        else:
            st.markdown("#### Live Operations")
            if st.button("Generate Forecast Now", width="stretch") and selected_bid:
                _, err = da.post_forecast_run_api(selected_bid, "live", api_key=api_key)
                if err:
                    st.error(err)
                else:
                    st.rerun()

        auto_refresh = st.checkbox(
            "Auto-refresh (2s)",
            value=(mode == "replay" and replay_status is not None and replay_status.get("playback_state") == "running"),
        )
        if st.button("Refresh Now", width="stretch"):
            st.rerun()

    # Header & authentic mode badges
    st.title("ENERGIX AI — Energy Forecasting & Optimization")
    overall = str(status_payload.get("overall_health", "ERROR"))
    selected_status = next((b for b in buildings_info if b["building_id"] == selected_bid), None)

    if mode == "replay":
        sim_time = replay_status["simulated_time"] if replay_status else "2017-11-30T23:00:00Z"
        pb_state = replay_status["playback_state"] if replay_status else "idle"
        badges = [
            '<span class="exai-badge" style="color:#1e40af;background:#dbeafe;">SIMULATION REPLAY</span>',
            _health_badge("Simulated UTC", str(sim_time)),
            _health_badge("Playback", str(pb_state).upper()),
            _health_badge("Health", overall),
        ]
        st.markdown(f'<div class="exai-badges">{"".join(badges)}</div>', unsafe_allow_html=True)
        st.info(
            "SIMULATION REPLAY — Streaming historical 2017 BDG2 data with 21-day warm-up "
            "using `evaluation_model.txt` (cutoff 2017-12-01). Simulated timestamps are historical, not today's consumption."
        )
        if replay_status:
            st.progress(min(1.0, float(replay_status.get("progress_pct", 0.0)) / 100.0), text=f"Replayed {replay_status['hours_replayed']}/{replay_status['total_hours']} hours ({replay_status['progress_pct']}%) | Forecast runs: {replay_status['forecast_runs_generated']}")
    else:
        live_badge_label = (
            "LIVE MODE — AWAITING METER DATA"
            if overall == "AWAITING_DATA"
            else "LIVE"
        )
        badges = [
            f'<span class="exai-badge" style="color:#065f46;background:#d1fae5;">{live_badge_label}</span>'
            if overall != "AWAITING_DATA"
            else f'<span class="exai-badge" style="color:#1e40af;background:#dbeafe;">{live_badge_label}</span>',
            _health_badge("Health", overall),
        ]
        if selected_status:
            badges.append(_health_badge("Building", str(selected_status["health_state"])))
            if selected_status.get("data_source"):
                badges.append(_health_badge("Source", str(selected_status["data_source"])))
        st.markdown(f'<div class="exai-badges">{"".join(badges)}</div>', unsafe_allow_html=True)
        if overall == "AWAITING_DATA":
            st.info(
                "LIVE MODE — AWAITING METER DATA. Ingest hourly readings via `POST /readings` or "
                "`scripts/ingest_readings.py`. No physical meter hardware feed is assumed."
            )
        elif selected_status and selected_status.get("degraded_reason"):
            st.warning(f"Status detail for `{selected_bid}`: {selected_status['degraded_reason']}")

    if not selected_bid:
        st.warning("No enabled buildings registered.")
        return

    readings_payload, _ = da.get_latest_readings_api(selected_bid, mode=mode, limit=168)
    forecast_payload, _ = da.get_latest_forecast_api(selected_bid, mode=mode)
    history_payload, _ = da.get_forecast_history_api(selected_bid, mode=mode, limit=10)
    metrics_payload, _ = da.get_rolling_metrics_api(mode=mode, building_id=selected_bid)
    rec_payload, _ = da.get_dynamic_recommendations_api(selected_bid, mode=mode)

    _render_kpi_row(forecast_payload, selected_status)
    st.divider()
    _render_readings_chart(readings_payload, selected_bid, mode)

    st.divider()
    left, right = st.columns([3, 2])
    with left:
        _render_dynamic_forecast_chart(forecast_payload)
    with right:
        _render_rolling_metrics_card(metrics_payload)

    st.divider()
    _render_dynamic_recommendations(rec_payload)

    if history_payload and history_payload.get("runs"):
        with st.expander("Forecast Version Audit History"):
            hist_df = pd.DataFrame(history_payload["runs"])[
                ["version", "forecast_origin_local", "target_date_local", "status", "trigger", "history_hours", "model_artifact", "generated_at_utc"]
            ]
            st.dataframe(hist_df, width="stretch", hide_index=True)

    if auto_refresh:
        time.sleep(2.0)
        st.rerun()
