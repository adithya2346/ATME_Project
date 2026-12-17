"""CLI helper to drive and inspect ENERGIX AI Simulation Replay via FastAPI."""

from __future__ import annotations

import argparse
import os
import sys

import requests


def main() -> int:
    parser = argparse.ArgumentParser(description="Drive BDG2 Simulation Replay through ENERGIX AI backend.")
    parser.add_argument("--api-url", default=os.getenv("ENERGIX_API_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--api-key", default=os.getenv("ENERGIX_API_KEY", ""))
    parser.add_argument("--steps", type=int, default=48, help="Hourly simulation steps to advance (default: 48).")
    parser.add_argument("--start-date", default="2017-12-01")
    parser.add_argument("--end-date", default="2017-12-31")
    parser.add_argument("--speed", type=float, default=24.0)
    parser.add_argument("--reset", action="store_true", help="Reset prior replay state before stepping.")
    args = parser.parse_args()

    base = args.api_url.rstrip("/")
    headers = {"Content-Type": "application/json"}
    if args.api_key:
        headers["X-API-Key"] = args.api_key

    if args.reset:
        resp = requests.post(f"{base}/replay/reset", json={}, headers=headers, timeout=30)
        resp.raise_for_status()
        print("Reset:", resp.json())

    resp = requests.post(
        f"{base}/replay/step",
        json={
            "steps": args.steps,
            "start_date": args.start_date,
            "end_date": args.end_date,
            "speed": args.speed,
        },
        headers=headers,
        timeout=60,
    )
    resp.raise_for_status()
    state = resp.json()
    print(
        f"Replay time={state['simulated_time']} hours={state['hours_replayed']}/{state['total_hours']} "
        f"runs={state['forecast_runs_generated']} state={state['playback_state']}"
    )

    metrics = requests.get(f"{base}/metrics/rolling", params={"mode": "replay"}, timeout=15)
    metrics.raise_for_status()
    m = metrics.json()
    print(
        f"Rolling OOS metrics: evaluated_points={m['evaluated_points']} "
        f"MAE={m['mae']} RMSE={m['rmse']} MAPE={m['mape']}% BaselineMAPE={m['baseline_mape']}%"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
