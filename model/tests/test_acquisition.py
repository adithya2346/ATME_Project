import numpy as np
import pandas as pd
import pytest
from http.client import IncompleteRead

from data.get_data import acquire, synthetic, validate_csv, download


def test_synthetic_is_reproducible_and_contains_realistic_missing_intervals():
    readings, weather, metadata, source = synthetic(days=180)
    again = synthetic(days=180)[0]
    pd.testing.assert_frame_equal(readings, again)
    assert len(readings) == 180 * 24 * 3
    assert readings.building_id.nunique() == 3
    assert readings.kwh.isna().sum() > 0
    assert (readings.kwh.dropna() >= 0).all()
    assert source['mode'] == 'synthetic'
    assert set(metadata.primaryspaceusage) == {'Education'}
    assert np.isfinite(weather.temp_c).all()


def test_reject_lfs_and_bad_csv(tmp_path):
    path = tmp_path / 'bad.csv'
    path.write_text('version https://git-lfs.github.com/spec/v1\noid sha256:abc\n')
    with pytest.raises(ValueError, match='LFS'):
        validate_csv(path, ['timestamp'])
    path.write_text('<html>login page</html>')
    with pytest.raises(ValueError):
        validate_csv(path, ['timestamp'])


def test_real_failure_never_silently_becomes_synthetic(tmp_path, monkeypatch):
    def unavailable(*args, **kwargs):
        raise TimeoutError('download deadline')
    monkeypatch.setattr('data.get_data.real_data', unavailable)
    with pytest.raises(TimeoutError):
        acquire(tmp_path, mode='real')
    result = acquire(tmp_path, mode='auto', days=180)
    assert result[3]['mode'] == 'synthetic'
    assert 'deadline' in result[3]['fallback_reason']


def test_interrupted_http_response_uses_labelled_auto_fallback(tmp_path, monkeypatch):
    def interrupted(*args, **kwargs):
        raise IncompleteRead(b'partial')
    monkeypatch.setattr('data.get_data.real_data', interrupted)
    result = acquire(tmp_path, mode='auto', days=180)
    assert result[3]['mode'] == 'synthetic'
    assert 'IncompleteRead' in result[3]['fallback_reason']
    with pytest.raises(IncompleteRead):
        acquire(tmp_path, mode='real')


def test_download_cleans_partial_file_on_interrupted_transport(tmp_path, monkeypatch):
    import time
    from types import SimpleNamespace
    class Response:
        url = 'https://example.org/data.csv'
        fp = SimpleNamespace(raw=SimpleNamespace(_sock=SimpleNamespace(settimeout=lambda timeout: None)))
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read1(self, size):
            raise IncompleteRead(b'partial')
    monkeypatch.setattr('urllib.request.urlopen', lambda *args, **kwargs: Response())
    destination = tmp_path / 'data.csv'
    with pytest.raises(RuntimeError, match='IncompleteRead'):
        download(Response.url, destination, time.monotonic() + 30)
    assert not destination.exists()
    assert not destination.with_suffix('.download').exists()
    with pytest.raises(TimeoutError, match='deadline'):
        download(Response.url, destination, time.monotonic() - 1)


def test_download_accepts_response_that_closes_after_last_chunk(tmp_path, monkeypatch):
    import time
    from types import SimpleNamespace
    class Response:
        url = 'https://example.org/data.csv'
        def __init__(self):
            self.fp = SimpleNamespace(raw=SimpleNamespace(_sock=SimpleNamespace(settimeout=lambda timeout: None)))
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read1(self, size):
            self.fp = None
            return b'timestamp,kwh\n2025-01-01T00:00:00,10\n'
    monkeypatch.setattr('urllib.request.urlopen', lambda *args, **kwargs: Response())
    destination = tmp_path / 'data.csv'
    download(Response.url, destination, time.monotonic() + 30)
    assert destination.read_text() == 'timestamp,kwh\n2025-01-01T00:00:00,10\n'
