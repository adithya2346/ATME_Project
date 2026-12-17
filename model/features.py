"""Target-relative features with daily forecast-origin availability masks."""
import numpy as np
import pandas as pd

FEATURE_COLUMNS = ['building_code', 'hour', 'weekday', 'weekend', 'month', 'fixed_holiday',
                   'lag_24', 'lag_48', 'lag_168', 'mean_24', 'mean_72', 'mean_168', 'temp_lag_24']


def forecast_origins(timestamps):
    return timestamps.dt.normalize() - pd.Timedelta(hours=1)


def build_features(frame, provenance, building_codes):
    if frame.duplicated(['building_id', 'timestamp']).any():
        raise ValueError('Duplicate feature input timestamps')
    if not set(frame.building_id).issubset(building_codes):
        raise ValueError('Unknown building identity')
    joined = frame.merge(provenance[['timestamp', 'building_id', 'kwh_available_at', 'temp_available_at']],
                         on=['timestamp', 'building_id'], how='left', validate='one_to_one')
    joined.index = frame.index
    pieces = []
    for building, group in joined.groupby('building_id', sort=True):
        group = group.sort_values('timestamp')
        if not group.timestamp.diff().dropna().eq(pd.Timedelta(hours=1)).all():
            raise ValueError('Feature input must be reindexed hourly')
        times = group.timestamp
        origins = forecast_origins(times).to_numpy(dtype='datetime64[ns]')
        x = pd.DataFrame(index=group.index)
        x['building_code'] = building_codes[building]
        x['hour'], x['weekday'] = times.dt.hour, times.dt.dayofweek
        x['weekend'], x['month'] = (times.dt.dayofweek >= 5).astype(int), times.dt.month
        x['fixed_holiday'] = (((times.dt.month == 1) & (times.dt.day == 1)) |
                              ((times.dt.month == 12) & (times.dt.day == 25))).astype(int)
        def past(column, available_column, lag):
            values = group[column].shift(lag).to_numpy(dtype=float)
            available = group[available_column].shift(lag).to_numpy(dtype='datetime64[ns]')
            return np.where(available <= origins, values, np.nan)
        for lag in (24, 48, 168):
            x[f'lag_{lag}'] = past('kwh', 'kwh_available_at', lag)
        total, count = np.zeros(len(group)), np.zeros(len(group), dtype=int)
        for offset in range(168):
            values = past('kwh', 'kwh_available_at', 24 + offset)
            valid = np.isfinite(values)
            total += np.where(valid, values, 0)
            count += valid
            window = offset + 1
            if window in (24, 72, 168):
                x[f'mean_{window}'] = np.divide(total, count, out=np.full(len(group), np.nan), where=count > 0)
        x['temp_lag_24'] = past('temp_c', 'temp_available_at', 24)
        pieces.append(x[FEATURE_COLUMNS])
    return pd.concat(pieces).reindex(frame.index)
