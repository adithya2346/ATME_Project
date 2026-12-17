"""Phase 1 data-trust tests: verify fake sample removal and server-controlled provenance."""

from __future__ import annotations

from pathlib import Path

from api import main as api_main
from universal.provenance import (
    VALID_PROVENANCE_CLASSES,
    build_provenance_record,
    resolve_server_provenance_class,
)


def test_fake_sample_fallbacks_removed_from_runtime() -> None:
    assert not hasattr(api_main, "SAMPLE_BUILDINGS")
    assert not hasattr(api_main, "SAMPLE_FORECAST_DATA")
    assert not hasattr(api_main, "ALLOW_SAMPLE_MODE")
    assert not Path("dashboard/sample_data/forecast_sample.csv").exists()


def test_server_controlled_provenance_classes() -> None:
    assert VALID_PROVENANCE_CLASSES == {
        "training_data",
        "historical_data",
        "replay_data",
        "live_data",
        "test_data",
    }
    assert resolve_server_provenance_class(mode="historical") == "historical_data"
    assert resolve_server_provenance_class(mode="replay") == "replay_data"
    assert resolve_server_provenance_class(mode="live") == "live_data"
    # Test flag/credential overrides client claims cleanly
    assert resolve_server_provenance_class(mode="live", explicit_test_flag=True) == "test_data"

    rec = build_provenance_record(
        data_source="bdg2",
        data_origin="buds-lab/bdg2",
        dataset_version="2.0",
        ingestion_method="csv_import",
        observation_timestamp="2017-12-31T23:00:00Z",
        mode="historical",
    )
    d = rec.to_dict()
    assert d["provenance_class"] == "historical_data"
    assert d["data_quality_status"] == "ok"
