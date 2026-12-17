import numpy as np
import pandas as pd
import pytest

from model.evaluate import evaluate, score


def test_metric_arithmetic_and_zero_policy():
    result = score(np.array([10., 20., 0.]), np.array([12., 16., 3.]))
    assert result['mape'] == pytest.approx(20)
    assert result['mae'] == pytest.approx(3)
    assert result['rmse'] == pytest.approx(np.sqrt(29 / 3))
    assert result['mape_rows'] == 2


def test_comparison_uses_identical_observed_rows():
    predictions = pd.DataFrame({'building_id': ['A'] * 5,
        'actual_kwh': [10, np.nan, 20, 0, 40], 'predicted_kwh': [12, 5, 16, 3, 50],
        'raw_prediction': [12, 5, 16, 3, np.nan], 'baseline': [11, 5, np.nan, 1, 50],
        'method': ['lightgbm'] * 4 + ['weekly'], 'baseline_imputed': [False] * 5,
        'clipped': [False] * 5})
    result = evaluate(predictions)
    assert result['overall']['pipeline']['mae'] == pytest.approx(5)
    assert result['overall']['baseline']['mae'] == pytest.approx(4)
    assert result['eligible_rows'] == 3
    assert result['mape_rows'] == 2
    assert result['excluded']['missing_actual'] == 1
    assert result['excluded']['missing_baseline'] == 1
    assert result['fallback_predictions'] == 1
    assert result['overall']['pipeline']['mape'] == pytest.approx(22.5)
    assert result['per_building']['A']['raw_lightgbm_common_rows']['rows'] == 2
    assert result['per_building']['A']['fallback_predictions'] == 1
    assert result['per_building']['A']['baseline_coverage_pct'] == 80


def test_empty_eligible_mape_is_error_not_fake_accuracy():
    with pytest.raises(ValueError, match='MAPE'):
        score(np.array([0.]), np.array([1.]))
