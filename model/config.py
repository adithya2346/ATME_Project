"""Shared settings and safe, individually atomic output writes."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLEAN_COLUMNS = ['timestamp', 'building_id', 'kwh', 'temp_c']
FORECAST_COLUMNS = ['timestamp', 'building_id', 'actual_kwh', 'predicted_kwh']
SEED = 42


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False, default=str), encoding='utf-8')
    os.replace(temporary, path)


def write_csv(path, frame):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    frame.to_csv(temporary, index=False, date_format='%Y-%m-%dT%H:%M:%S', na_rep='')
    os.replace(temporary, path)
