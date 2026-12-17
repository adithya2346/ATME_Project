"""Hourly alignment, causal gap filling and separate ground-truth provenance."""
import numpy as np
import pandas as pd

from model.config import CLEAN_COLUMNS


def split_boundaries(timestamps):
    timestamps = pd.DatetimeIndex(timestamps)
    start, end = timestamps.min(), timestamps.max()
    if start != start.normalize() or end.hour != 23 or end.minute or end.second:
        raise ValueError('Historical range must consist of complete local-standard-time days')
    if end - start + pd.Timedelta(hours=1) < pd.Timedelta(days=90):
        raise ValueError('At least 90 complete days required for train/validation/test')
    future = end + pd.Timedelta(hours=1)
    return {'train_start': start, 'validation_start': future - pd.Timedelta(days=60),
            'test_start': future - pd.Timedelta(days=30), 'test_end': end,
            'forecast_origin': end, 'future_start': future}


def fill_short_gaps(values):
    """Forward-fill only closed runs <=3; record when the run length became known."""
    filled = values.astype(float).copy()
    available = pd.Series(values.index, index=values.index).where(values.notna())
    missing = values.isna().to_numpy()
    position = 0
    while position < len(values):
        if not missing[position]:
            position += 1
            continue
        start = position
        while position < len(values) and missing[position]:
            position += 1
        if 0 < start and position < len(values) and position - start <= 3:
            filled.iloc[start:position] = values.iloc[start - 1]
            available.iloc[start:position] = values.index[position]
    return filled, available


def clean(readings, weather, metadata, train_end, energy_unit='kWh', temperature_unit='C'):
    if energy_unit != 'kWh' or temperature_unit != 'C':
        raise ValueError('Only documented hourly kWh and Celsius inputs are accepted')
    for frame, required in [(readings, {'timestamp', 'building_id', 'kwh'}),
                             (weather, {'timestamp', 'site_id', 'temp_c'}),
                             (metadata, {'building_id', 'site_id'})]:
        if not required.issubset(frame.columns) or frame.empty:
            raise ValueError(f'Missing required input columns: {required}')
    readings, weather = readings.copy(), weather.copy()
    for frame in (readings, weather):
        frame.timestamp = pd.to_datetime(frame.timestamp, errors='raise')
        if frame.timestamp.isna().any() or frame.timestamp.dt.tz is not None:
            raise ValueError('Expected non-null naive local-standard timestamps')
        if not frame.timestamp.eq(frame.timestamp.dt.floor('h')).all():
            raise ValueError('Timestamps must lie on hourly boundaries')
    if metadata.building_id.duplicated().any() or metadata.site_id.isna().any():
        raise ValueError('Metadata must map each building to exactly one site')
    if set(readings.building_id) != set(metadata.building_id):
        raise ValueError('Readings and metadata building IDs differ')
    raw_count = len(readings)
    duplicates = int(readings.duplicated(['building_id', 'timestamp']).sum())
    readings = readings.drop_duplicates(['building_id', 'timestamp'], keep='first')
    weather_duplicates = int(weather.duplicated(['site_id', 'timestamp']).sum())
    weather = weather.drop_duplicates(['site_id', 'timestamp'], keep='first')
    limits = readings.groupby('building_id').timestamp.agg(['min', 'max'])
    start, end = limits['min'].max(), limits['max'].min()
    if start > end:
        raise ValueError('Buildings have no common time range')
    timeline = pd.date_range(start, end, freq='h', name='timestamp')
    outputs, provenances, thresholds = [], [], {}
    weather_observed = 0
    for row in metadata.sort_values('building_id').itertuples():
        group = readings[readings.building_id == row.building_id].set_index('timestamp').reindex(timeline)
        original = pd.to_numeric(group.kwh, errors='raise')
        invalid = original.notna() & (~np.isfinite(original) | (original < 0))
        actual = original.mask(invalid)
        observed_temp = weather[weather.site_id == row.site_id].set_index('timestamp').temp_c.reindex(timeline)
        observed_temp = pd.to_numeric(observed_temp, errors='raise').replace([np.inf, -np.inf], np.nan)
        weather_observed += int(observed_temp.notna().sum())
        kwh, kwh_available = fill_short_gaps(actual)
        temp, temp_available = fill_short_gaps(observed_temp)
        training = actual[actual.index < train_end].dropna()
        if training.empty:
            raise ValueError(f'No observed training consumption for {row.building_id}')
        q1, q3 = training.quantile([.25, .75])
        low, high = float(q1 - 3 * (q3 - q1)), float(q3 + 3 * (q3 - q1))
        thresholds[row.building_id] = {'lower': low, 'upper': high}
        state = np.where(invalid, 'invalid', np.where(actual.notna(), 'observed', 'missing'))
        provenance = pd.DataFrame({'timestamp': timeline, 'building_id': row.building_id,
                                  'actual_kwh': actual.to_numpy(), 'state': state,
                                  'imputed': (actual.isna() & kwh.notna()).to_numpy(),
                                  'outlier': ((actual < low) | (actual > high)).to_numpy(),
                                  'kwh_available_at': kwh_available.to_numpy(),
                                  'temp_available_at': temp_available.to_numpy()})
        outputs.append(pd.DataFrame({'timestamp': timeline, 'building_id': row.building_id,
                                     'kwh': kwh.to_numpy(), 'temp_c': temp.to_numpy()}))
        provenances.append(provenance)
    output = pd.concat(outputs, ignore_index=True)[CLEAN_COLUMNS]
    provenance = pd.concat(provenances, ignore_index=True)
    intervals = []
    for building, group in output.groupby('building_id'):
        missing = group.kwh.isna()
        for _, run in group[missing].groupby((~missing).cumsum()[missing]):
            intervals.append({'building_id': building, 'start': run.timestamp.min().isoformat(),
                              'end': run.timestamp.max().isoformat(), 'hours': len(run)})
    report = {'raw_rows': raw_count, 'clean_rows': len(output), 'duplicates': duplicates,
              'weather_duplicates': weather_duplicates,
              'invalid_readings': int((provenance.state == 'invalid').sum()),
              'missing_before': int(provenance.actual_kwh.isna().sum()),
              'missing_after': int(output.kwh.isna().sum()), 'imputed': int(provenance.imputed.sum()),
              'outliers_flagged': int(provenance.outlier.sum()), 'outlier_thresholds': thresholds,
              'threshold_fit_before': str(train_end), 'remaining_missing_intervals': intervals,
              'weather_join_coverage': weather_observed / len(output),
              'temperature_missing_after': int(output.temp_c.isna().sum()),
              'data_start': start.isoformat(), 'data_end': end.isoformat(),
              'alignment_rows_removed': len(readings) - int(readings.timestamp.between(start, end).sum())}
    return output, provenance, report
