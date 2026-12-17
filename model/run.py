"""Run the complete Member 1 pipeline: python -m model.run."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import sys
import tempfile
import time
import uuid

import numpy as np
import pandas as pd

from data.get_data import acquire
from model.clean import clean, split_boundaries
from model.config import ROOT, CLEAN_COLUMNS, FORECAST_COLUMNS, write_csv, write_json
from model.evaluate import evaluate
from model.features import FEATURE_COLUMNS, build_features
from model.predict import predict_batch, walk_forward
from model.train import train_evaluation_model, refit_deployment, eligible_targets
from model.validate import validate_outputs


def quality_markdown(report, source, metadata):
    lines = ['# Data quality report', '', f"Mode: **{source['mode']}**; dataset: {source['dataset_name']}.",
             f"Source: {source['source_url']}; license: {source['license']}.",
             f"Timezone: {source['timezone']}. Units: hourly kWh and degrees Celsius.", '',
             '## Selected buildings', '', '| Building | Site | Primary usage |', '|---|---|---|']
    for row in metadata.itertuples():
        lines.append(f'| {row.building_id} | {row.site_id} | {row.primaryspaceusage} |')
    lines += ['', source['selection_rationale'], '', '## Measurements', '']
    for key, value in report.items():
        if key not in {'remaining_missing_intervals', 'outlier_thresholds'}:
            lines.append(f'- {key}: {value}')
    lines += ['', '## Processing decisions', '',
              '- Duplicate policy: keep the first input observation for each timestamp/entity.',
              '- Align buildings to the shared hourly timeline. Missing timestamps become empty rows.',
              '- Negative/nonfinite consumption is invalid and cannot become ground truth.',
              '- Closed gaps up to 3 hours use the previous observed value; longer and trailing gaps stay empty.',
              '- Imputations are unavailable to forecasts until the closing observation arrives; its value is not used.',
              '- Weather joins use site and timestamp, never a global temperature average.',
              '- Training-period 3-IQR thresholds flag readings only; peaks are retained.',
              '- Original missing/invalid readings remain empty in forecast actuals and are excluded from training/scoring.',
              '- Local standard timestamps remain naive ISO 8601. No UTC conversion or DST insertion/removal.',
              '', '## Outlier thresholds', '', '```json', json.dumps(report['outlier_thresholds'], indent=2), '```',
              '', '## Remaining missing intervals', '', '```json',
              json.dumps(report['remaining_missing_intervals'], indent=2), '```', '', '## Limitations', '',
              source.get('upstream_limitation', 'Synthetic observations are simulated, not measured campus demand.'),
              'Historical weather is lagged, not a weather forecast. Fixed New Year/Christmas flags are not a local campus holiday calendar.']
    return '\n'.join(lines) + '\n'


def run_pipeline(root=ROOT, source_mode='auto', deadline_seconds=900, days=365, max_rounds=500):
    started = time.monotonic()
    root = Path(root).resolve()
    data_dir, artifact_dir = root / 'data', root / 'model' / 'artifacts'
    data_dir.mkdir(parents=True, exist_ok=True)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    lock = artifact_dir / '.run.lock'
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise RuntimeError('A pipeline run already owns model/artifacts/.run.lock; check it before removing a stale lock') from exc
    os.close(descriptor)
    source = {'mode': 'sample', 'dataset_name': None, 'source_url': None, 'license': None,
              'training_status': 'running', 'metrics_verified': False, 'building_ids': [],
              'frequency': 'hourly', 'energy_unit': 'kWh', 'temperature_unit': 'C',
              'forecast_horizon_hours': 24, 'timezone': None, 'data_start': None, 'data_end': None,
              'forecast_origin': None, 'generated_at': datetime.now(timezone.utc).isoformat(),
              'requested_mode': source_mode, 'run_id': uuid.uuid4().hex}
    try:
        write_json(data_dir / 'source.json', source)
        if sys.version_info[:2] != (3, 11):
            raise RuntimeError('Use Python 3.11; activate model/.venv before running')
        if max_rounds < 1:
            raise ValueError('max_rounds must be positive')
        print('1/7 Acquire and validate data', flush=True)
        readings, weather, metadata, acquisition = acquire(data_dir / 'raw', source_mode, deadline_seconds, days)
        source.update(acquisition)
        source['building_ids'] = sorted(readings.building_id.unique())
        write_json(data_dir / 'source.json', source)
        limits = readings.groupby('building_id').timestamp.agg(['min', 'max'])
        bounds = split_boundaries(pd.date_range(limits['min'].max(), limits['max'].min(), freq='h'))
        print('2/7 Clean hourly data and preserve provenance', flush=True)
        frame, provenance, report = clean(readings, weather, metadata, bounds['validation_start'],
                                           source['energy_unit'], source['temperature_unit'])
        source.update(data_start=frame.timestamp.min().isoformat(), data_end=frame.timestamp.max().isoformat(),
                      forecast_origin=bounds['forecast_origin'].isoformat())
        print('3/7 Build forecast-origin-safe features', flush=True)
        codes = {building: i for i, building in enumerate(source['building_ids'])}
        features = build_features(frame, provenance, codes)
        print('4/7 Select LightGBM using validation; freeze evaluation model', flush=True)
        evaluation_model, training = train_evaluation_model(frame, provenance, features, bounds, max_rounds)
        print('5/7 Evaluate frozen model at 30 daily origins', flush=True)
        test = walk_forward(evaluation_model, frame, features, provenance, bounds['test_start'], bounds['test_end'])
        evaluation = evaluate(test)
        metrics = {'mape': evaluation['overall']['pipeline']['mape'],
                   'baseline_mape': evaluation['overall']['baseline']['mape']}
        with tempfile.TemporaryDirectory(prefix='staging-', dir=artifact_dir) as staging:
            staging = Path(staging)
            write_json(staging / 'evaluation.json', evaluation)
            write_csv(staging / 'test_predictions.csv', test)
            evaluation_model.save_model(str(staging / 'evaluation_model.txt'))
            frozen_hash = hashlib.sha256((staging / 'evaluation_model.txt').read_bytes()).hexdigest()
            print('6/7 Refit deployment model; forecast next 24 hours', flush=True)
            deployment = refit_deployment(frame, provenance, features, training)
            deployment.save_model(str(staging / 'model.txt'))
            future = pd.concat([pd.DataFrame({'timestamp': pd.date_range(bounds['future_start'], periods=24, freq='h'),
                                              'building_id': building, 'kwh': np.nan, 'temp_c': np.nan})
                                for building in source['building_ids']], ignore_index=True)
            combined = pd.concat([frame, future], ignore_index=True).sort_values(['building_id', 'timestamp']).reset_index(drop=True)
            future_provenance = future[['timestamp', 'building_id']].copy()
            future_provenance['kwh_available_at'] = pd.NaT
            future_provenance['temp_available_at'] = pd.NaT
            combined_provenance = pd.concat([provenance, future_provenance], ignore_index=True)
            future_features = build_features(combined, combined_provenance, codes)
            future_mask = combined.timestamp > bounds['forecast_origin']
            prediction = predict_batch(deployment, combined.loc[future_mask], future_features.loc[future_mask],
                                       provenance, bounds['forecast_origin'])
            forecast = pd.concat([test[FORECAST_COLUMNS], prediction[FORECAST_COLUMNS]], ignore_index=True)
            forecast = forecast.sort_values(['building_id', 'timestamp']).reset_index(drop=True)
            print('7/7 Validate and publish contracts; mark completed last', flush=True)
            validate_outputs(frame, forecast, metrics, source)
            if hashlib.sha256((staging / 'evaluation_model.txt').read_bytes()).hexdigest() != frozen_hash:
                raise RuntimeError('Evaluation model changed during deployment refit')
            training.update(python_version=platform.python_version(),
                            dependencies={name: importlib.metadata.version(name) for name in ['numpy', 'pandas', 'scipy', 'lightgbm', 'pytest']},
                            deployment_train_rows=int(eligible_targets(frame, provenance).sum()),
                            evaluation_model_sha256=frozen_hash,
                            future_fallback_predictions=int(prediction.method.ne('lightgbm').sum()),
                            total_seconds=time.monotonic() - started)
            write_json(staging / 'training_metadata.json', training)
            write_json(staging / 'features.json', {'ordered_features': FEATURE_COLUMNS, 'building_codes': codes,
                       'minimum_lag_hours': 24, 'rolling_windows_hours': [24, 72, 168],
                       'origins': '23:00 local standard time before each daily batch',
                       'holiday_policy': 'Fixed January 1 and December 25 only; not a national/campus holiday calendar.'})
            write_json(staging / 'quality.json', report)
            write_csv(staging / 'data_provenance.csv', provenance)
            write_csv(staging / 'future_predictions.csv', prediction)
            write_csv(staging / 'clean.csv', frame[CLEAN_COLUMNS])
            write_csv(staging / 'forecast.csv', forecast)
            write_json(staging / 'metrics.json', metrics)
            (staging / 'quality_report.md').write_text(quality_markdown(report, source, metadata), encoding='utf-8')
            # Validate serialized CSVs too, before any production output is replaced.
            validate_outputs(pd.read_csv(staging / 'clean.csv', parse_dates=['timestamp']),
                             pd.read_csv(staging / 'forecast.csv', parse_dates=['timestamp']), metrics, source)
            source['output_sha256'] = {name: hashlib.sha256((staging / name).read_bytes()).hexdigest()
                                        for name in ['clean.csv', 'forecast.csv', 'metrics.json']}
            for path in staging.iterdir():
                destination = data_dir if path.name in {'clean.csv', 'forecast.csv', 'metrics.json', 'quality_report.md'} else artifact_dir
                os.replace(path, destination / path.name)
        source.update(training_status='completed', metrics_verified=True,
                      generated_at=datetime.now(timezone.utc).isoformat(), total_seconds=time.monotonic() - started)
        write_json(data_dir / 'source.json', source)
        print(f"COMPLETED ({source['mode']}): MAPE {metrics['mape']:.3f}%; baseline {metrics['baseline_mape']:.3f}%; "
              f"{len(forecast)} forecast rows, 72 future rows; {source['total_seconds']:.1f}s", flush=True)
        return source
    except Exception as exc:
        source.update(training_status='failed', metrics_verified=False, error=f'{type(exc).__name__}: {exc}')
        write_json(data_dir / 'source.json', source)
        raise
    finally:
        lock.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', choices=['auto', 'real', 'synthetic'], default='auto')
    parser.add_argument('--deadline-seconds', type=float, default=900)
    parser.add_argument('--output-root', type=Path, default=ROOT, help='Separate root for an isolated run')
    parser.add_argument('--synthetic-days', type=int, default=365)
    args = parser.parse_args()
    try:
        run_pipeline(args.output_root, args.source, args.deadline_seconds, args.synthetic_days)
    except Exception as exc:
        print(f'FAILED: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
