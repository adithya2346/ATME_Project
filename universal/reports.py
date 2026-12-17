"""Structured multi-format PostgreSQL report assembly and reconcilable exports."""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from db.models import AnomalyEvent, Building, ForecastPoint, ForecastRun, NilmInferenceRun, RecommendationStatus
from realtime.time_utils import format_utc


def assemble_building_report(
    session: Session,
    *,
    bld: Building,
    mode: str,
    report_type: str,
    consumption_summary: dict[str, Any],
    recommendations_payload: dict[str, Any],
) -> dict[str, Any]:
    """Assemble an honest, data-backed operational report for UI & CSV/HTML/print PDF export."""
    generated_at = format_utc(datetime.now(timezone.utc))

    latest_run = session.scalar(
        select(ForecastRun)
        .where(ForecastRun.building_id == bld.building_id, ForecastRun.mode == mode)
        .order_by(desc(ForecastRun.generated_at_utc))
    )
    forecast_section: dict[str, Any]
    if latest_run is not None:
        pts = session.scalars(
            select(ForecastPoint)
            .where(ForecastPoint.run_id == latest_run.run_id)
            .order_by(ForecastPoint.target_timestamp_utc.asc())
        ).all()
        pred_vals = [float(p.predicted_kwh) for p in pts]
        forecast_section = {
            "available": True,
            "run_id": latest_run.run_id,
            "model_artifact": latest_run.model_artifact,
            "forecast_origin_utc": format_utc(latest_run.forecast_origin_utc),
            "target_date_local": latest_run.target_date_local,
            "total_predicted_kwh": round(sum(pred_vals), 3),
            "peak_predicted_kwh": round(max(pred_vals), 3) if pred_vals else 0.0,
            "points": [
                {
                    "timestamp_utc": format_utc(p.target_timestamp_utc),
                    "predicted_kwh": round(float(p.predicted_kwh), 3),
                    "method": p.method,
                }
                for p in pts
            ],
        }
    else:
        forecast_section = {
            "available": False,
            "reason": f"No forecast runs generated yet in '{mode}' mode.",
            "points": [],
        }

    persisted_anomalies = session.scalars(
        select(AnomalyEvent)
        .where(AnomalyEvent.building_id == bld.building_id)
        .order_by(desc(AnomalyEvent.timestamp_utc))
        .limit(50)
    ).all()
    anomaly_section = {
        "count": len(persisted_anomalies),
        "events": [
            {
                "id": a.id,
                "timestamp_utc": format_utc(a.timestamp_utc),
                "severity": a.severity,
                "anomaly_class": a.anomaly_class,
                "observed_value": a.observed_value,
                "expected_value": a.expected_value,
                "investigation_status": a.investigation_status,
                "supporting_explanation": a.supporting_explanation,
            }
            for a in persisted_anomalies
        ],
    }

    nilm_run = session.scalar(
        select(NilmInferenceRun)
        .where(NilmInferenceRun.building_id == bld.building_id)
        .order_by(desc(NilmInferenceRun.created_at_utc))
    )
    nilm_section: dict[str, Any]
    if nilm_run is not None:
        nilm_section = {
            "available": True,
            "run_id": nilm_run.run_id,
            "model_version_id": nilm_run.model_version_id,
            "sampling_interval_seconds": nilm_run.sampling_interval_seconds,
            "aggregate_energy_kwh": round(float(nilm_run.aggregate_energy_kwh), 4),
            "disaggregated_energy_kwh": round(float(nilm_run.disaggregated_energy_kwh), 4),
            "unallocated_residual_kwh": round(float(nilm_run.unallocated_residual_kwh), 4),
            "is_measured": bool(nilm_run.is_measured),
            "provenance_disclosure": nilm_run.provenance_disclosure,
        }
    else:
        nilm_section = {
            "available": False,
            "reason": "Circuit NILM estimation requires <=60s residential high-resolution meter data.",
        }

    rec_statuses = {
        r.rule_key: r.status
        for r in session.scalars(select(RecommendationStatus).where(RecommendationStatus.building_id == bld.building_id)).all()
    }
    recs_out = []
    for rec in recommendations_payload.get("recommendations", []):
        raw_rk = str(rec.get("rule_key") or rec.get("rule_id") or rec.get("title", "rule"))
        rk = "".join(c if c.isalnum() or c in "_-" else "_" for c in raw_rk.lower()).strip("_")[:64] or "rule"
        recs_out.append({**rec, "rule_key": rk, "tracking_status": rec_statuses.get(rk, "open")})

    return {
        "report_type": report_type,
        "generated_at_utc": generated_at,
        "building": {
            "building_id": bld.building_id,
            "display_name": bld.display_name,
            "category": bld.building_category,
            "timezone": bld.timezone,
            "floor_area_m2": bld.floor_area_m2,
        },
        "mode": mode,
        "consumption": consumption_summary,
        "forecast": forecast_section,
        "anomalies": anomaly_section,
        "recommendations": {
            "tariff_assumption": recommendations_payload.get("tariff_summary") or recommendations_payload.get("tariff_assumption"),
            "disclaimer": recommendations_payload.get("disclaimer"),
            "items": recs_out,
        },
        "nilm": nilm_section,
    }


def render_report_html(report: dict[str, Any]) -> str:
    """Render clean printable HTML summary suitable for browser Print-to-PDF or archival."""
    bld = report["building"]
    cons = report["consumption"]
    stats = cons.get("summary", {})
    fc = report["forecast"]
    rec_rows = report["recommendations"]["items"]
    anom_rows = report["anomalies"]["events"]

    esc = html.escape
    rec_html = "".join(
        f"<tr><td>{esc(str(r.get('title', '')))}</td><td>{esc(str(r.get('tracking_status', 'open')))}</td>"
        f"<td>{esc(str(r.get('estimated_daily_kwh_saving', 0)))} kWh/d</td><td>{esc(str(r.get('reason', '')))}</td></tr>"
        for r in rec_rows
    ) or "<tr><td colspan='4'>No recommendations available for current window.</td></tr>"

    anom_html = "".join(
        f"<tr><td>{esc(str(a['timestamp_utc']))}</td><td>{esc(str(a['severity']))}</td>"
        f"<td>{esc(str(a['anomaly_class']))}</td><td>{esc(str(a['investigation_status']))}</td>"
        f"<td>{esc(str(a['supporting_explanation']))}</td></tr>"
        for a in anom_rows[:15]
    ) or "<tr><td colspan='5'>No persisted anomalies for this building.</td></tr>"

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>ENERGIX AI 4.0 Report — {esc(bld['display_name'])}</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; color: #111827; margin: 32px; line-height: 1.45; }}
  h1, h2 {{ margin: 0 0 8px 0; }}
  .meta {{ color: #4b5563; font-size: 13px; margin-bottom: 20px; }}
  .grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin: 16px 0 24px; }}
  .card {{ border: 1px solid #d1d5db; border-radius: 8px; padding: 12px; }}
  .label {{ font-size: 11px; text-transform: uppercase; color: #6b7280; }}
  .val {{ font-size: 20px; font-weight: 600; margin-top: 4px; }}
  table {{ width: 100%; border-collapse: collapse; margin: 12px 0 24px; font-size: 13px; }}
  th, td {{ border: 1px solid #e5e7eb; padding: 8px; text-align: left; }}
  th {{ background: #f3f4f6; }}
  .note {{ background: #f9fafb; border-left: 3px solid #10b981; padding: 10px 14px; font-size: 12px; }}
</style>
</head>
<body>
  <h1>ENERGIX AI 4.0 — Operational Energy Report</h1>
  <div class="meta">
    Building: <strong>{esc(bld['display_name'])}</strong> ({esc(bld['building_id'])}) &middot; Category: {esc(bld['category'])} &middot;
    Mode: <strong>{esc(report['mode'].upper())}</strong> &middot; Generated: {esc(report['generated_at_utc'])}
  </div>
  <div class="grid">
    <div class="card"><div class="label">Window Consumption</div><div class="val">{esc(str(stats.get('total_kwh', 0)))} kWh</div></div>
    <div class="card"><div class="label">Peak Interval</div><div class="val">{esc(str(stats.get('peak_kwh', 0)))} kWh</div></div>
    <div class="card"><div class="label">Forecast Total (24h)</div><div class="val">{esc(str(fc.get('total_predicted_kwh', 'N/A')))} kWh</div></div>
    <div class="card"><div class="label">Provenance</div><div class="val" style="font-size:14px;">{esc(', '.join(cons.get('provenance_classes', [])) or report['mode'])}</div></div>
  </div>
  <h2>Optimization Recommendations (Illustrative Estimates)</h2>
  <table><thead><tr><th>Recommendation</th><th>Status</th><th>Est. Daily Saving</th><th>Evidence</th></tr></thead><tbody>{rec_html}</tbody></table>
  <h2>Detected Anomalies</h2>
  <table><thead><tr><th>Timestamp (UTC)</th><th>Severity</th><th>Class</th><th>Status</th><th>Explanation</th></tr></thead><tbody>{anom_html}</tbody></table>
  <div class="note">
    Savings figures are hypothetical estimates derived under configured tariff assumptions ({esc(json.dumps(report['recommendations'].get('tariff_assumption') or {}))}). Forecasting accuracy gains do not represent measured energy savings.
  </div>
</body>
</html>"""
