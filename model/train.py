"""Validation-only configuration selection and independent evaluation/deployment models."""
import lightgbm as lgb
import numpy as np
import pandas as pd

from model.config import SEED

BASE_PARAMS = {'objective': 'regression', 'metric': 'l1', 'learning_rate': .05,
               'seed': SEED, 'verbosity': -1, 'num_threads': 2,
               'deterministic': True, 'force_col_wise': True, 'min_data_in_leaf': 30}


def eligible_targets(frame, provenance):
    if not frame[['timestamp', 'building_id']].equals(provenance[['timestamp', 'building_id']]):
        raise ValueError('Training provenance is misaligned')
    warm = frame.timestamp >= frame.timestamp.min() + pd.Timedelta(hours=192)
    return warm & provenance.state.eq('observed') & ~provenance.imputed & np.isfinite(provenance.actual_kwh)


def dataset(features, provenance, mask, reference=None):
    return lgb.Dataset(features.loc[mask], label=provenance.loc[mask, 'actual_kwh'],
                       categorical_feature=['building_code'], reference=reference, free_raw_data=False)


def train_evaluation_model(frame, provenance, features, bounds, max_rounds=500):
    eligible = eligible_targets(frame, provenance)
    training = eligible & (frame.timestamp < bounds['validation_start'])
    validation = eligible & frame.timestamp.between(bounds['validation_start'], bounds['test_start'], inclusive='left')
    if training.sum() < 100 or validation.sum() < 24:
        raise ValueError('Insufficient observed train/validation targets')
    candidates = []
    for leaves in (15, 31):
        params = {**BASE_PARAMS, 'num_leaves': leaves}
        train_set = dataset(features, provenance, training)
        valid_set = dataset(features, provenance, validation, train_set)
        model = lgb.train(params, train_set, num_boost_round=max_rounds,
                          valid_sets=[valid_set], callbacks=[lgb.early_stopping(30, verbose=False)])
        prediction = np.maximum(model.predict(features.loc[validation], num_threads=2), 0)
        mae = float(np.mean(np.abs(prediction - provenance.loc[validation, 'actual_kwh'].to_numpy())))
        candidates.append({'params': params, 'rounds': model.best_iteration or max_rounds, 'validation_mae': mae})
    chosen = min(candidates, key=lambda item: item['validation_mae'])
    before_test = eligible & (frame.timestamp < bounds['test_start'])
    evaluation_model = lgb.train(chosen['params'], dataset(features, provenance, before_test),
                                 num_boost_round=chosen['rounds'])
    information = {'selected_params': chosen['params'], 'selected_rounds': chosen['rounds'],
                   'selection_metric': 'validation MAE', 'candidates': candidates,
                   'selection_train_rows': int(training.sum()), 'selection_validation_rows': int(validation.sum()),
                   'selection_train_last': frame.loc[training, 'timestamp'].max().isoformat(),
                   'selection_validation_first': frame.loc[validation, 'timestamp'].min().isoformat(),
                   'selection_validation_last': frame.loc[validation, 'timestamp'].max().isoformat(),
                   'evaluation_train_rows': int(before_test.sum()),
                   'evaluation_train_last': frame.loc[before_test, 'timestamp'].max().isoformat(),
                   'warmup_hours': 192, 'split_boundaries': {k: v.isoformat() for k, v in bounds.items()},
                   'test_used_for_selection': False,
                   'refit_policy': 'Select on validation; refit train+validation before frozen test; refit all history only after evaluation.'}
    return evaluation_model, information


def refit_deployment(frame, provenance, features, information):
    eligible = eligible_targets(frame, provenance)
    return lgb.train(information['selected_params'], dataset(features, provenance, eligible),
                     num_boost_round=information['selected_rounds'])
