"""Official BDG2 acquisition or explicitly identified synthetic data."""
import argparse
import hashlib
from http.client import HTTPException
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from model.config import ROOT, SEED, write_csv, write_json

REPOSITORY = 'https://github.com/buds-lab/building-data-genome-project-2'
MEDIA = 'https://media.githubusercontent.com/media/buds-lab/building-data-genome-project-2/master/'
FILES = {
    'metadata.csv': ('data/metadata/metadata.csv', ['building_id', 'site_id', 'primaryspaceusage', 'timezone']),
    'weather.csv': ('data/weather/weather.csv', ['timestamp', 'site_id', 'airTemperature']),
    'electricity_cleaned.csv': ('data/meters/cleaned/electricity_cleaned.csv', ['timestamp']),
}


def validate_csv(path, columns):
    path = Path(path)
    with path.open('rb') as stream:
        prefix = stream.read(256)
    if prefix.startswith(b'version https://git-lfs.github.com/spec/'):
        raise ValueError(f'Git LFS pointer is not a dataset: {path.name}')
    if path.stat().st_size < 20 or path.stat().st_size > 500_000_000:
        raise ValueError(f'Unexpected file size: {path.name}')
    header = pd.read_csv(path, nrows=5)
    if not set(columns).issubset(header.columns) or header.empty:
        raise ValueError(f'Invalid CSV schema/content: {path.name}')
    return header


def download(url, destination, deadline):
    """Bound the entire operation, including each read, with a monotonic deadline."""
    temporary = destination.with_suffix('.download')
    last_error = None
    for attempt in range(2):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('Real-data acquisition deadline exceeded')
        try:
            request = urllib.request.Request(url, headers={'User-Agent': 'ATME-energy-forecast/1.0'})
            with urllib.request.urlopen(request, timeout=min(30, remaining)) as response:
                if not response.url.startswith('https://'):
                    raise ValueError('Download redirected away from HTTPS')
                with temporary.open('wb') as stream:
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise TimeoutError('Real-data acquisition deadline exceeded')
                        if response.fp is None:
                            break
                        # urllib exposes no public read-timeout setter. This is the
                        # CPython 3.11 HTTPResponse socket; refresh before every read.
                        response.fp.raw._sock.settimeout(min(30, remaining))
                        # read1 does not wait for an entire large buffer on slow connections.
                        block = response.read1(256 * 1024)
                        if not block:
                            break
                        stream.write(block)
                        if stream.tell() > 500_000_000:
                            raise ValueError('Dataset exceeds 500 MB safety limit')
            temporary.replace(destination)
            return
        except (OSError, urllib.error.URLError, HTTPException, ValueError) as exc:
            last_error = exc
            temporary.unlink(missing_ok=True)
    raise RuntimeError(f'Could not download {destination.name}: {last_error}')


def synthetic(days=365):
    if days < 90:
        raise ValueError('At least 90 days are required')
    rng = np.random.default_rng(SEED)
    timestamps = pd.date_range('2025-01-01', periods=days * 24, freq='h')
    hour = timestamps.hour.to_numpy()
    day = timestamps.dayofyear.to_numpy()
    temp = 23 + 8 * np.sin(2 * np.pi * (day - 80) / 365) + 4 * np.sin(2 * np.pi * (hour - 9) / 24)
    temp += rng.normal(0, 1.3, len(timestamps))
    weather = pd.DataFrame({'timestamp': timestamps, 'site_id': 'SIM', 'temp_c': temp})
    frames, records = [], []
    for i in range(3):
        building = f'SYN_EDU_{i + 1}'
        occupied = ((hour >= 8) & (hour <= 18)) * np.where(timestamps.dayofweek < 5, 1.0, .25)
        kwh = (65 + i * 40) + occupied * (90 + i * 25)
        kwh += np.maximum(temp - 22, 0) * (4 + i) + rng.normal(0, 8 + i * 3, len(timestamps))
        peaks = rng.choice(len(timestamps), max(5, days // 10), replace=False)
        kwh[peaks] += rng.uniform(80, 180, len(peaks))
        kwh = np.maximum(kwh, 1)
        for offset in (400, 1200, len(timestamps) - 250):
            kwh[offset + i * 5:offset + i * 5 + 2] = np.nan
        kwh[1800 + i * 10:1812 + i * 10] = np.nan
        frames.append(pd.DataFrame({'timestamp': timestamps, 'building_id': building, 'kwh': kwh}))
        records.append({'building_id': building, 'site_id': 'SIM', 'primaryspaceusage': 'Education',
                        'timezone': 'simulated local standard time'})
    source = {'mode': 'synthetic', 'dataset_name': 'Seed-42 simulated education buildings',
              'source_url': None, 'license': 'Project-generated synthetic data', 'seed': SEED,
              'selection_rationale': 'Three simulated buildings; no accuracy-based selection.',
              'timezone': 'naive simulated local standard time; no DST',
              'energy_unit': 'kWh', 'temperature_unit': 'C'}
    return pd.concat(frames, ignore_index=True), weather, pd.DataFrame(records), source


def real_data(raw_dir, deadline_seconds=900):
    deadline = time.monotonic() + deadline_seconds
    raw_dir = Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    checksums = {}
    for name, (remote, required) in FILES.items():
        path = raw_dir / name
        if path.exists():
            try:
                validate_csv(path, required)
            except (ValueError, pd.errors.ParserError):
                path.unlink()
        if not path.exists():
            print(f'Downloading official BDG2 {name} ...', flush=True)
            download(MEDIA + remote, path, deadline)
        validate_csv(path, required)
        with path.open('rb') as stream:
            checksums[name] = hashlib.file_digest(stream, 'sha256').hexdigest()
        if time.monotonic() > deadline:
            raise TimeoutError('Real-data acquisition deadline exceeded')
    metadata = pd.read_csv(raw_dir / 'metadata.csv')
    weather = pd.read_csv(raw_dir / 'weather.csv', usecols=['timestamp', 'site_id', 'airTemperature'])
    weather = weather.rename(columns={'airTemperature': 'temp_c'})
    weather.timestamp = pd.to_datetime(weather.timestamp, errors='raise')
    eligible = metadata[metadata.primaryspaceusage.str.contains('Education', case=False, na=False)].copy()
    header = pd.read_csv(raw_dir / 'electricity_cleaned.csv', nrows=0).columns
    eligible = eligible[eligible.building_id.isin(header) & eligible.site_id.isin(weather.site_id.unique())
                        & eligible.timezone.notna()]
    if len(eligible) < 3:
        raise ValueError('Fewer than three eligible education buildings')
    meters = pd.read_csv(raw_dir / 'electricity_cleaned.csv', usecols=['timestamp', *eligible.building_id])
    meters.timestamp = pd.to_datetime(meters.timestamp, errors='raise')
    if meters.timestamp.duplicated().any() or not meters.timestamp.is_monotonic_increasing:
        raise ValueError('Official meter timeline must be unique and increasing')
    coverage = meters.drop(columns='timestamp').apply(lambda column: (column.notna() & (column >= 0)).mean())
    eligible['coverage'] = eligible.building_id.map(coverage)
    eligible = eligible[eligible.coverage >= .90]
    candidates = []
    for site, group in eligible.groupby('site_id', sort=True):
        site_weather = weather[weather.site_id == site].drop_duplicates('timestamp').set_index('timestamp')
        weather_coverage = site_weather.temp_c.reindex(meters.timestamp).notna().mean()
        if len(group) >= 3 and weather_coverage >= .90:
            top = group.sort_values(['coverage', 'building_id'], ascending=[False, True]).head(3)
            candidates.append((float(top.coverage.mean()), str(site), top, float(weather_coverage)))
    if not candidates:
        raise ValueError('No same-site trio with >=90% electricity and weather coverage')
    _, site, chosen, weather_coverage = sorted(candidates, key=lambda item: (-item[0], item[1]))[0]
    chosen = chosen.sort_values('building_id')
    readings = meters[['timestamp', *chosen.building_id]].melt('timestamp', var_name='building_id', value_name='kwh')
    source = {'mode': 'real', 'dataset_name': 'Building Data Genome Project 2 — cleaned electricity',
              'source_url': REPOSITORY, 'license': 'Attribution-ShareAlike 4.0 (repository LICENSE)',
              'license_url': REPOSITORY + '/blob/master/LICENSE', 'sha256': checksums,
              'selection_rationale': 'Same-site education trio ranked by observed nonnegative coverage; lexical ties; no model accuracy used.',
              'selected_buildings': chosen[['building_id', 'site_id', 'primaryspaceusage', 'timezone', 'coverage']].to_dict('records'),
              'weather_join_coverage': weather_coverage,
              'timezone': f'naive local standard time ({chosen.timezone.iloc[0]}); DST ignored per BDG2',
              'energy_unit': 'kWh', 'temperature_unit': 'C',
              'upstream_limitation': 'Cleaned BDG2 removes outliers/zeros retrospectively; benchmark is conditional on this released dataset, not raw online meter processing.'}
    if time.monotonic() > deadline:
        raise TimeoutError('Real-data acquisition deadline exceeded during validation')
    return readings, weather[weather.site_id == site].copy(), chosen, source


def acquire(raw_dir, mode='auto', deadline_seconds=900, days=365):
    if mode not in {'auto', 'real', 'synthetic'} or deadline_seconds <= 0:
        raise ValueError('Invalid acquisition mode or deadline')
    if mode == 'synthetic':
        result = synthetic(days)
    else:
        try:
            result = real_data(raw_dir, deadline_seconds)
        except (OSError, ValueError, RuntimeError, urllib.error.URLError, HTTPException) as exc:
            if mode == 'real':
                raise
            print(f'REAL ACQUISITION FAILED: {exc}\nUsing explicitly labelled SYNTHETIC data.', flush=True)
            result = synthetic(days)
            result[3]['fallback_reason'] = str(exc)
    readings, weather, metadata, source = result
    folder = Path(raw_dir)
    folder.mkdir(parents=True, exist_ok=True)
    write_csv(folder / 'selected_readings.csv', readings)
    write_csv(folder / 'selected_weather.csv', weather)
    write_csv(folder / 'selected_metadata.csv', metadata)
    write_json(folder / 'acquisition.json', source)
    print(f"Source: {source['mode']}; buildings: {sorted(readings.building_id.unique())}; "
          f"rows: {len(readings)}; {readings.timestamp.min()} to {readings.timestamp.max()}", flush=True)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', choices=['auto', 'real', 'synthetic'], default='auto')
    parser.add_argument('--deadline-seconds', type=float, default=900)
    args = parser.parse_args()
    acquire(ROOT / 'data' / 'raw', args.source, args.deadline_seconds)
