"""Explicit, unverified integration fixtures; run before the first training run only."""
import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path


def create_sample(root: Path):
    folder = root / 'data'
    folder.mkdir(parents=True, exist_ok=True)
    start = datetime(2025, 1, 1)
    ids = ['SYN_EDU_1', 'SYN_EDU_2', 'SYN_EDU_3']
    for name, header in [('clean', ['timestamp', 'building_id', 'kwh', 'temp_c']),
                         ('forecast', ['timestamp', 'building_id', 'actual_kwh', 'predicted_kwh'])]:
        with (folder / f'{name}.csv').open('w', newline='', encoding='utf-8') as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            for building in ids:
                for hour in range(48 if name == 'forecast' else 24):
                    stamp = (start + timedelta(hours=hour)).isoformat()
                    writer.writerow([stamp, building, 100 if hour < 24 else '',
                                     25 if name == 'clean' else 100])
    metadata = dict(mode='sample', dataset_name='Unverified integration fixture', source_url=None,
                    license=None, training_status='not_started', metrics_verified=False,
                    building_ids=ids, frequency='hourly', energy_unit='kWh', temperature_unit='C',
                    forecast_horizon_hours=24, timezone='naive simulated local standard time',
                    data_start=start.isoformat(), data_end=(start + timedelta(hours=23)).isoformat(),
                    forecast_origin=(start + timedelta(hours=23)).isoformat(),
                    generated_at=datetime.now(timezone.utc).isoformat())
    (folder / 'source.json').write_text(json.dumps(metadata, indent=2), encoding='utf-8')
    (folder / 'metrics.json').write_text(json.dumps({'mape': 0.0, 'baseline_mape': 0.0}), encoding='utf-8')
    for name, expected in [('clean', ['timestamp', 'building_id', 'kwh', 'temp_c']),
                           ('forecast', ['timestamp', 'building_id', 'actual_kwh', 'predicted_kwh'])]:
        with (folder / f'{name}.csv').open() as stream:
            reader = csv.DictReader(stream)
            assert reader.fieldnames == expected
            rows = list(reader)
            assert len({(r['timestamp'], r['building_id']) for r in rows}) == len(rows)
            print(f'{name}.csv: {",".join(expected)}; {len(rows)} rows; VERIFIED sample schema')
    assert set(json.loads((folder / 'metrics.json').read_text())) == {'mape', 'baseline_mape'}
    assert metadata['metrics_verified'] is False
    print('source.json: sample; metrics.json: UNVERIFIED placeholders')


if __name__ == '__main__':
    create_sample(Path(__file__).resolve().parents[1])
