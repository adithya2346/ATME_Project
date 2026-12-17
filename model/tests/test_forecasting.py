import numpy as np
import pandas as pd
import pytest

from model.predict import predict_batch
from model.features import build_features
from model.clean import clean
from data.get_data import synthetic


def setup_batch():
    readings, weather, metadata, _ = synthetic(90)
    frame, provenance, _ = clean(readings, weather, metadata, pd.Timestamp('2025-02-01'))
    codes = {b: i for i, b in enumerate(sorted(frame.building_id.unique()))}
    features = build_features(frame, provenance, codes)
    origin = pd.Timestamp('2025-03-30T23:00:00')
    mask = frame.timestamp.between(origin + pd.Timedelta(hours=1), origin + pd.Timedelta(hours=24))
    return frame, provenance, features, origin, mask


def test_weekly_fallback_and_missing_weekly_median_fallback():
    frame, provenance, features, origin, mask = setup_batch()
    weekly = predict_batch(None, frame.loc[mask], features.loc[mask], provenance, origin)
    assert len(weekly) == 72
    assert weekly.method.eq('weekly').all()
    np.testing.assert_allclose(weekly.predicted_kwh, features.loc[mask, 'lag_168'])
    features.loc[mask, 'lag_168'] = np.nan
    median = predict_batch(None, frame.loc[mask], features.loc[mask], provenance, origin)
    assert median.method.eq('hour_median').all()
    first = median.iloc[0]
    expected = provenance[(provenance.building_id == first.building_id) &
                           (provenance.timestamp <= origin) &
                           (provenance.timestamp.dt.hour == first.timestamp.hour)].actual_kwh.median()
    assert first.predicted_kwh == expected


def test_no_history_fails_instead_of_fabricating_zero():
    frame, provenance, features, origin, mask = setup_batch()
    features.loc[mask, 'lag_168'] = np.nan
    provenance['actual_kwh'] = np.nan
    with pytest.raises(ValueError, match='No valid forecast'):
        predict_batch(None, frame.loc[mask], features.loc[mask], provenance, origin)


def test_model_nan_falls_back_and_negative_is_clipped():
    frame, provenance, features, origin, mask = setup_batch()
    class BrokenPredictions:
        def predict(self, x):
            values = np.full(len(x), 123.)
            values[0], values[1] = np.nan, -5
            return values
    result = predict_batch(BrokenPredictions(), frame.loc[mask], features.loc[mask], provenance, origin)
    assert result.method.iloc[0] == 'weekly'
    assert result.predicted_kwh.iloc[1] == 0
    assert result.clipped.iloc[1]
    assert result.predicted_kwh.iloc[2] == 123
