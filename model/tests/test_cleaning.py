import numpy as np
import pandas as pd
import pytest

from model.clean import clean, fill_short_gaps, split_boundaries


def fixture():
    times = pd.date_range('2025-01-01', periods=12, freq='h')
    readings = pd.DataFrame({'timestamp': times, 'building_id': 'A',
                             'kwh': [10, np.nan, np.nan, 20, np.nan, np.nan, np.nan, np.nan, 30, 500, -1, 40]})
    metadata = pd.DataFrame({'building_id': ['A', 'B'], 'site_id': ['X', 'Y']})
    weather = pd.concat([pd.DataFrame({'timestamp': times, 'site_id': site, 'temp_c': temp})
                         for site, temp in [('X', 12), ('Y', 32)]], ignore_index=True)
    return readings, weather, metadata


def test_short_gaps_use_only_past_values_and_wait_until_closed():
    index = pd.date_range('2025-01-01', periods=8, freq='h')
    values = pd.Series([2, np.nan, np.nan, 99, np.nan, np.nan, np.nan, np.nan], index=index)
    filled, available = fill_short_gaps(values)
    assert filled.iloc[1:3].tolist() == [2, 2]
    assert (available.iloc[1:3] == index[3]).all()
    assert filled.iloc[4:].isna().all()


def test_cleaning_duplicates_reindex_sites_provenance_and_peaks():
    readings, weather, metadata = fixture()
    extra = readings.iloc[[0]].assign(kwh=999)
    readings = pd.concat([readings.drop(index=6), extra], ignore_index=True)
    output, provenance, report = clean(readings, weather, metadata.iloc[:1], pd.Timestamp('2025-01-01T09:00:00'))
    assert len(output) == 12
    assert output.kwh.iloc[0] == 10
    assert output.kwh.iloc[1:3].tolist() == [10, 10]
    assert output.kwh.iloc[4:8].isna().all()
    assert output.kwh.iloc[9] == 500
    assert output.temp_c.eq(12).all()
    assert provenance.actual_kwh.iloc[1:3].isna().all()
    assert provenance.state.iloc[10] == 'invalid'
    assert report['duplicates'] == 1
    assert provenance.outlier.iloc[9]


def test_thresholds_ignore_future_values():
    readings, weather, metadata = fixture()
    _, _, before = clean(readings, weather, metadata.iloc[:1], pd.Timestamp('2025-01-01T09:00:00'))
    readings.loc[readings.timestamp >= '2025-01-01T09:00:00', 'kwh'] = 1e9
    _, _, after = clean(readings, weather, metadata.iloc[:1], pd.Timestamp('2025-01-01T09:00:00'))
    assert before['outlier_thresholds'] == after['outlier_thresholds']


def test_split_is_shared_chronological_and_rejects_short_history():
    times = pd.date_range('2025-01-01', periods=180 * 24, freq='h')
    bounds = split_boundaries(times)
    assert bounds['test_start'] == pd.Timestamp('2025-05-31')
    assert bounds['validation_start'] == pd.Timestamp('2025-05-01')
    assert bounds['future_start'] == pd.Timestamp('2025-06-30')
    with pytest.raises(ValueError, match='90'):
        split_boundaries(times[:96])
