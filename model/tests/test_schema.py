import json
import re

import numpy as np
import pandas as pd
import pytest

from model.run import run_pipeline
from model.validate import validate_outputs


@pytest.fixture(scope='module')
def completed(tmp_path_factory):
    root = tmp_path_factory.mktemp('pipeline')
    run_pipeline(root, source_mode='synthetic', days=90, max_rounds=30)
    return root


def test_end_to_end_exact_contract_and_future_horizon(completed):
    clean = pd.read_csv(completed / 'data/clean.csv')
    forecast = pd.read_csv(completed / 'data/forecast.csv')
    metrics = json.loads((completed / 'data/metrics.json').read_text())
    source = json.loads((completed / 'data/source.json').read_text())
    assert list(clean) == ['timestamp', 'building_id', 'kwh', 'temp_c']
    assert list(forecast) == ['timestamp', 'building_id', 'actual_kwh', 'predicted_kwh']
    assert set(metrics) == {'mape', 'baseline_mape'}
    assert len(forecast) == 3 * (720 + 24)
    assert source['mode'] == 'synthetic'
    assert source['training_status'] == 'completed' and source['metrics_verified'] is True
    assert {'timezone', 'source_url', 'license', 'forecast_origin', 'generated_at'}.issubset(source)
    assert clean.timestamp.map(lambda t: bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}', t))).all()
    future = forecast[forecast.timestamp > source['forecast_origin']]
    assert len(future) == 72 and future.actual_kwh.isna().all()
    assert future.groupby('building_id').size().eq(24).all()
    assert np.isfinite(forecast.predicted_kwh).all() and forecast.predicted_kwh.ge(0).all()
    assert not forecast.duplicated(['timestamp', 'building_id']).any()
    assert forecast.equals(forecast.sort_values(['building_id', 'timestamp']).reset_index(drop=True))
    for _, group in future.groupby('building_id'):
        assert pd.to_datetime(group.timestamp).diff().dropna().eq(pd.Timedelta(hours=1)).all()


def test_exported_actuals_and_frozen_test_predictions_survive_deployment_refit(completed):
    forecast = pd.read_csv(completed / 'data/forecast.csv')
    predictions = pd.read_csv(completed / 'model/artifacts/test_predictions.csv')
    provenance = pd.read_csv(completed / 'model/artifacts/data_provenance.csv')
    merged = predictions.merge(provenance, on=['timestamp', 'building_id'], suffixes=('_test', '_source'))
    np.testing.assert_allclose(merged.actual_kwh_test, merged.actual_kwh_source, equal_nan=True)
    assert merged.loc[merged.imputed, 'actual_kwh_test'].isna().all()
    exported = forecast.merge(predictions, on=['timestamp', 'building_id'], suffixes=('_export', '_frozen'))
    np.testing.assert_array_equal(exported.predicted_kwh_export, exported.predicted_kwh_frozen)
    import lightgbm as lgb
    for name in ['evaluation_model.txt', 'model.txt']:
        booster = lgb.Booster(model_file=str(completed / 'model/artifacts' / name))
        assert booster.num_trees() > 0


def test_validator_rejects_missing_or_extra_future_rows(completed):
    clean = pd.read_csv(completed / 'data/clean.csv', parse_dates=['timestamp'])
    forecast = pd.read_csv(completed / 'data/forecast.csv', parse_dates=['timestamp'])
    metrics = json.loads((completed / 'data/metrics.json').read_text())
    source = json.loads((completed / 'data/source.json').read_text())
    with pytest.raises(ValueError):
        validate_outputs(clean, forecast.iloc[:-1], metrics, source)
    broken = forecast.copy()
    broken.loc[len(broken) - 1, 'actual_kwh'] = 100
    with pytest.raises(ValueError):
        validate_outputs(clean, broken, metrics, source)


def test_failed_run_marks_metadata_unverified(tmp_path, monkeypatch):
    def unavailable(*args, **kwargs):
        raise ValueError('source is unavailable')
    monkeypatch.setattr('model.run.acquire', unavailable)
    with pytest.raises(ValueError, match='source is unavailable'):
        run_pipeline(tmp_path, source_mode='real')
    source = json.loads((tmp_path / 'data/source.json').read_text())
    assert source['training_status'] == 'failed'
    assert source['metrics_verified'] is False
