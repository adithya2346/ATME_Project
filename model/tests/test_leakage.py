import numpy as np
import pandas as pd

from data.get_data import synthetic
from model.clean import clean, split_boundaries
from model.features import build_features
from model.train import train_evaluation_model, refit_deployment
from model.predict import predict_batch


def prepared():
    readings, weather, metadata, _ = synthetic(90)
    bounds = split_boundaries(readings.timestamp)
    frame, provenance, _ = clean(readings, weather, metadata, bounds['validation_start'])
    codes = {b: i for i, b in enumerate(sorted(frame.building_id.unique()))}
    return frame, provenance, build_features(frame, provenance, codes), bounds


def test_test_targets_cannot_affect_selection_or_evaluation_model():
    frame, provenance, features, bounds = prepared()
    model1, metadata1 = train_evaluation_model(frame, provenance, features, bounds, max_rounds=25)
    changed = provenance.copy()
    changed.loc[changed.timestamp >= bounds['test_start'], 'actual_kwh'] = 1e9
    model2, metadata2 = train_evaluation_model(frame, changed, features, bounds, max_rounds=25)
    assert metadata1 == metadata2
    assert model1.model_to_string() == model2.model_to_string()
    assert pd.Timestamp(metadata1['evaluation_train_last']) < bounds['test_start']


def test_imputed_targets_excluded_and_deployment_does_not_mutate_frozen_model():
    frame, provenance, features, bounds = prepared()
    fitted, information = train_evaluation_model(frame, provenance, features, bounds, max_rounds=25)
    frozen = fitted.model_to_string()
    final = refit_deployment(frame, provenance, features, information)
    assert fitted.model_to_string() == frozen
    assert final is not fitted
    warm = frame.timestamp >= bounds['train_start'] + pd.Timedelta(hours=192)
    eligible = warm & (frame.timestamp < bounds['validation_start']) & provenance.actual_kwh.notna()
    assert information['selection_train_rows'] == int(eligible.sum())
    assert not provenance.loc[eligible, 'imputed'].any()


def test_future_observed_weather_and_demand_cannot_change_forecasts():
    frame, provenance, features, bounds = prepared()
    fitted, _ = train_evaluation_model(frame, provenance, features, bounds, max_rounds=25)
    origin = bounds['test_start'] - pd.Timedelta(hours=1)
    selected = frame.timestamp.between(origin + pd.Timedelta(hours=1), origin + pd.Timedelta(hours=24))
    before = predict_batch(fitted, frame.loc[selected], features.loc[selected], provenance, origin)
    changed = frame.copy()
    changed.loc[changed.timestamp > origin, ['kwh', 'temp_c']] = 1e8
    codes = {b: i for i, b in enumerate(sorted(frame.building_id.unique()))}
    altered_features = build_features(changed, provenance, codes)
    after = predict_batch(fitted, changed.loc[selected], altered_features.loc[selected], provenance, origin)
    np.testing.assert_array_equal(before.predicted_kwh, after.predicted_kwh)


def test_gap_closure_after_origin_cannot_change_batch_features():
    readings, weather, metadata, _ = synthetic(90)
    origin = pd.Timestamp('2025-03-01T23:00:00')
    gap = readings.timestamp.between(origin - pd.Timedelta(hours=2), origin)
    readings.loc[gap, 'kwh'] = np.nan
    first, provenance1, _ = clean(readings, weather, metadata, pd.Timestamp('2025-02-01'))
    readings.loc[readings.timestamp.between(origin + pd.Timedelta(hours=1), origin + pd.Timedelta(hours=6)), 'kwh'] = np.nan
    second, provenance2, _ = clean(readings, weather, metadata, pd.Timestamp('2025-02-01'))
    codes = {b: i for i, b in enumerate(sorted(first.building_id.unique()))}
    selected = first.timestamp.between(origin + pd.Timedelta(hours=1), origin + pd.Timedelta(hours=24))
    before = build_features(first, provenance1, codes)
    after = build_features(second, provenance2, codes)
    pd.testing.assert_frame_equal(before.loc[selected], after.loc[selected])
