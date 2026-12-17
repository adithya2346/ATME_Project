"""Strict teammate-facing contracts, shared by the runner and tests."""
import numpy as np
import pandas as pd

from model.config import CLEAN_COLUMNS, FORECAST_COLUMNS


def validate_outputs(clean, forecast, metrics, source):
    if list(clean) != CLEAN_COLUMNS or list(forecast) != FORECAST_COLUMNS:
        raise ValueError('CSV column names/order violate the integration contract')
    if set(metrics) != {'mape', 'baseline_mape'} or not all(np.isfinite(v) and v >= 0 for v in metrics.values()):
        raise ValueError('Metrics must contain exactly two finite nonnegative percentages')
    required = {'mode', 'dataset_name', 'source_url', 'license', 'training_status', 'metrics_verified',
                'building_ids', 'frequency', 'energy_unit', 'temperature_unit', 'forecast_horizon_hours',
                'timezone', 'data_start', 'data_end', 'forecast_origin', 'generated_at'}
    if not required.issubset(source) or source['mode'] not in {'real', 'synthetic', 'sample'}:
        raise ValueError('Source metadata is incomplete or invalid')
    ids = sorted(source['building_ids'])
    if len(ids) != 3 or len(set(ids)) != 3:
        raise ValueError('Exactly three distinct building identifiers required')
    for frame in (clean, forecast):
        if sorted(frame.building_id.unique()) != ids or frame.timestamp.isna().any():
            raise ValueError('Invalid building set or timestamps')
        if frame.duplicated(['building_id', 'timestamp']).any():
            raise ValueError('Duplicate output rows')
        if not frame.reset_index(drop=True).equals(frame.sort_values(['building_id', 'timestamp']).reset_index(drop=True)):
            raise ValueError('Output must be sorted by building then timestamp')
        for _, group in frame.groupby('building_id'):
            if not group.timestamp.diff().dropna().eq(pd.Timedelta(hours=1)).all():
                raise ValueError('Output timestamps must be consecutive hours')
    if not np.isfinite(forecast.predicted_kwh).all() or not forecast.predicted_kwh.ge(0).all():
        raise ValueError('Predictions must be finite and nonnegative')
    if not (clean.kwh.dropna().ge(0).all() and np.isfinite(clean.kwh.dropna()).all()
            and np.isfinite(clean.temp_c.dropna()).all()):
        raise ValueError('Invalid cleaned measurements')
    origin = pd.Timestamp(source['forecast_origin'])
    if clean.timestamp.max() != origin:
        raise ValueError('Forecast origin differs from latest history')
    for _, group in forecast.groupby('building_id'):
        future = group[group.timestamp > origin]
        historical = group[group.timestamp <= origin]
        if len(future) != 24 or not future.actual_kwh.isna().all():
            raise ValueError('Exactly 24 future rows with empty actuals required per building')
        if len(historical) != 720 or historical.timestamp.min() != origin - pd.Timedelta(hours=719):
            raise ValueError('Historical forecast must contain the complete final 30 days')
        if future.timestamp.min() != origin + pd.Timedelta(hours=1) or future.timestamp.max() != origin + pd.Timedelta(hours=24):
            raise ValueError('Incorrect future forecast timestamps')
