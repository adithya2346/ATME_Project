"""Daily batch prediction with explicit weekly/observed-hour-median fallbacks."""
import numpy as np
import pandas as pd
import lightgbm as lgb


def predict_batch(model, targets, features, provenance, origin):
    if not targets.timestamp.between(origin + pd.Timedelta(hours=1), origin + pd.Timedelta(hours=24)).all():
        raise ValueError('Targets must fall in the next 24 hours')
    if not targets.index.equals(features.index):
        raise ValueError('Feature/target rows are misaligned')
    raw = np.full(len(targets), np.nan)
    if model is not None:
        try:
            raw = np.asarray(model.predict(features), dtype=float)
        except lgb.basic.LightGBMError:
            pass
    baseline = features.lag_168.to_numpy(dtype=float)
    values = raw.copy()
    methods = np.full(len(targets), 'lightgbm', dtype=object)
    use_weekly = ~np.isfinite(values) & np.isfinite(baseline) & (baseline >= 0)
    values[use_weekly], methods[use_weekly] = baseline[use_weekly], 'weekly'
    history = provenance[(provenance.timestamp <= origin) & provenance.actual_kwh.notna()]
    history = history.assign(hour=history.timestamp.dt.hour)
    medians = history.groupby(['building_id', 'hour']).actual_kwh.median()
    for position in np.flatnonzero(~np.isfinite(values)):
        target = targets.iloc[position]
        values[position] = medians.get((target.building_id, target.timestamp.hour), np.nan)
        methods[position] = 'hour_median'
    if not np.isfinite(values).all():
        raise ValueError('No valid forecast: model, weekly lag and observed hour median unavailable')
    clipped = values < 0
    values = np.maximum(values, 0)
    result = targets[['timestamp', 'building_id']].reset_index(drop=True)
    actuals = provenance.set_index(['building_id', 'timestamp'])
    keys = pd.MultiIndex.from_frame(result[['building_id', 'timestamp']])
    result['actual_kwh'] = actuals.actual_kwh.reindex(keys).to_numpy()
    result['predicted_kwh'], result['raw_prediction'] = values, raw
    result['baseline'], result['method'] = baseline, methods
    previous = result[['building_id', 'timestamp']].copy()
    previous.timestamp -= pd.Timedelta(hours=168)
    previous_keys = pd.MultiIndex.from_frame(previous)
    result['baseline_imputed'] = actuals.imputed.reindex(previous_keys).eq(True).to_numpy()
    result['clipped'], result['forecast_origin'] = clipped, origin
    return result


def walk_forward(model, frame, features, provenance, start, end):
    batches = []
    for day in pd.date_range(start, end.normalize(), freq='D'):
        origin = day - pd.Timedelta(hours=1)
        selected = frame.timestamp.between(day, day + pd.Timedelta(hours=23))
        batches.append(predict_batch(model, frame.loc[selected], features.loc[selected], provenance, origin))
    return pd.concat(batches, ignore_index=True).sort_values(['building_id', 'timestamp']).reset_index(drop=True)
