"""Fair observed-ground-truth metrics; MAPE percentages exclude zero targets."""
import numpy as np


def score(actual, prediction):
    actual, prediction = np.asarray(actual, dtype=float), np.asarray(prediction, dtype=float)
    if not len(actual) or not (np.isfinite(actual).all() and np.isfinite(prediction).all()):
        raise ValueError('Metrics require nonempty finite aligned observations')
    nonzero = actual != 0
    if not nonzero.any():
        raise ValueError('MAPE cannot be calculated without nonzero observed actuals')
    error = prediction - actual
    return {'mape': float(np.mean(np.abs(error[nonzero] / actual[nonzero])) * 100),
            'mae': float(np.mean(np.abs(error))), 'rmse': float(np.sqrt(np.mean(error ** 2))),
            'rows': len(actual), 'mape_rows': int(nonzero.sum())}


def evaluate(predictions):
    actual = np.isfinite(predictions.actual_kwh)
    primary = np.isfinite(predictions.predicted_kwh)
    baseline = np.isfinite(predictions.baseline)
    eligible = actual & primary & baseline
    common = predictions.loc[eligible]
    def compare(group):
        return {'pipeline': score(group.actual_kwh, group.predicted_kwh),
                'baseline': score(group.actual_kwh, group.baseline)}
    overall = compare(common)
    raw_mask = eligible & np.isfinite(predictions.raw_prediction)
    raw = predictions.loc[raw_mask]
    operational = predictions.loc[actual & primary]
    per_building = {}
    for building, group in predictions.groupby('building_id'):
        pair = common[common.building_id == building]
        raw_group = raw[raw.building_id == building]
        operational_group = operational[operational.building_id == building]
        details = compare(pair)
        details.update(
            raw_lightgbm_common_rows=score(raw_group.actual_kwh, raw_group.raw_prediction)
            if raw_group.actual_kwh.ne(0).any() else None,
            operational_all_observed_rows=score(operational_group.actual_kwh, operational_group.predicted_kwh),
            prediction_coverage_pct=float(np.isfinite(group.predicted_kwh).mean() * 100),
            baseline_coverage_pct=float(np.isfinite(group.baseline).mean() * 100),
            fallback_predictions=int(group.method.ne('lightgbm').sum()))
        per_building[str(building)] = details
    result = {
        'total_test_rows': len(predictions), 'eligible_rows': int(eligible.sum()),
        'mape_rows': int((eligible & predictions.actual_kwh.ne(0)).sum()),
        'excluded_rows': int((~eligible).sum()),
        'excluded': {'missing_actual': int((~actual).sum()),
                     'missing_pipeline': int((actual & ~primary).sum()),
                     'missing_baseline': int((actual & primary & ~baseline).sum()),
                     'zero_actual_mape_only': int((eligible & predictions.actual_kwh.eq(0)).sum())},
        'prediction_coverage_pct': float(primary.mean() * 100),
        'baseline_coverage_pct': float(baseline.mean() * 100),
        'fallback_predictions': int(predictions.method.ne('lightgbm').sum()),
        'fallback_by_method': {str(k): int(v) for k, v in predictions.method.value_counts().items()},
        'nonnegative_clips': int(predictions.clipped.sum()),
        'baseline_imputed_history_rows': int(predictions.baseline_imputed.sum()),
        'overall': overall,
        'per_building': per_building,
        'raw_lightgbm_common_rows': score(raw.actual_kwh, raw.raw_prediction) if raw.actual_kwh.ne(0).any() else None,
        'operational_all_observed_rows': score(operational.actual_kwh, operational.predicted_kwh),
        'pipeline_outperformed_baseline_mape': overall['pipeline']['mape'] < overall['baseline']['mape'],
        'methodology': 'Frozen weights; 30 daily origins, next 24 hours each; pairwise common finite observed actuals; zero actuals excluded only from MAPE.',
    }
    return result
