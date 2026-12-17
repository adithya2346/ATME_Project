import numpy as np
import pandas as pd

from model.features import FEATURE_COLUMNS, build_features


def history():
    times = pd.date_range('2025-01-01', periods=240, freq='h')
    frame = pd.concat([pd.DataFrame({'timestamp': times, 'building_id': b,
                        'kwh': np.arange(240.) + offset, 'temp_c': np.arange(240.) / 10})
                        for b, offset in [('A', 0), ('B', 1000)]], ignore_index=True)
    provenance = frame[['timestamp', 'building_id']].copy()
    provenance['kwh_available_at'] = provenance.timestamp
    provenance['temp_available_at'] = provenance.timestamp
    return frame, provenance


def test_lags_rolling_and_building_isolation():
    frame, provenance = history()
    features = build_features(frame, provenance, {'A': 0, 'B': 1})
    row = features.iloc[200]
    assert row.lag_24 == 176
    assert row.lag_48 == 152
    assert row.lag_168 == 32
    assert row.mean_24 == 164.5
    assert row.mean_72 == 140.5
    assert row.mean_168 == 92.5
    assert features.iloc[440].lag_24 == 1176
    assert list(features.columns) == FEATURE_COLUMNS


def test_unavailable_imputation_is_excluded_from_lag_and_rolling():
    frame, provenance = history()
    provenance.loc[176, 'kwh_available_at'] = pd.Timestamp('2025-01-10')
    features = build_features(frame, provenance, {'A': 0, 'B': 1})
    assert np.isnan(features.iloc[200].lag_24)
    assert features.iloc[200].mean_24 == 164


def test_future_consumption_and_weather_do_not_change_batch_features():
    frame, provenance = history()
    original = build_features(frame, provenance, {'A': 0, 'B': 1})
    origin = pd.Timestamp('2025-01-08T23:00:00')
    frame.loc[frame.timestamp > origin, ['kwh', 'temp_c']] = 999999
    altered = build_features(frame, provenance, {'A': 0, 'B': 1})
    targets = (frame.timestamp > origin) & (frame.timestamp <= origin + pd.Timedelta(hours=24))
    pd.testing.assert_frame_equal(original.loc[targets], altered.loc[targets])
