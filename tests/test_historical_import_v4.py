"""Tests for guided real-data historical dataset catalog & PostgreSQL importer."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from api.main import app
from api.v1_routes import get_pg_session
from db.models import Building, EnergyReading

client = TestClient(app)


def _register_and_auth(suffix: str) -> dict[str, str]:
    email = f"importer-{suffix}@energix.test"
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "TestPassword!123",
            "full_name": "Importer Tester",
            "organization_name": f"Import Org {suffix}",
        },
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_historical_catalog_lists_real_and_blocked_sources() -> None:
    headers = _register_and_auth(uuid.uuid4().hex[:8])
    resp = client.get("/api/v1/datasets/historical-catalog", headers=headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    ds_ids = {d["dataset_id"] for d in data["datasets"]}
    assert ds_ids == {"bdg2_multisite", "uci_household_power", "uci_steel_industry"}
    blocked = {b["dataset_id"]: b["status"] for b in data["external_blocked"]}
    assert blocked["uk_dale"] == "BLOCKED"
    assert blocked["redd"] == "BLOCKED"
    assert blocked["refit"] == "BLOCKED"
    assert blocked["low_carbon_london"] == "BLOCKED"
    assert blocked["iawe"] == "BLOCKED"


def test_historical_import_dry_run_execute_idempotent_and_isolated() -> None:
    tag = uuid.uuid4().hex[:8]
    h_org1 = _register_and_auth(f"o1-{tag}")
    h_org2 = _register_and_auth(f"o2-{tag}")
    target_id = f"Imp_Cas_{tag}"

    # 1. Dry-run preview must not create the building or any readings
    dry = client.post(
        "/api/v1/datasets/historical-import",
        headers=h_org1,
        json={
            "dataset_id": "bdg2_multisite",
            "source_building_id": "Hog_education_Casandra",
            "target_building_id": target_id,
            "limit_hours": 240,
            "dry_run": True,
        },
    )
    assert dry.status_code == 200, dry.text
    d_json = dry.json()
    assert d_json["dry_run"] is True
    assert d_json["provenance_class"] == "historical_data"
    assert d_json["mode"] == "historical"
    assert d_json["total_candidate_rows"] == 240
    assert d_json["new_rows"] == 240
    assert d_json["date_range"]["end_utc"].startswith("2018-01-01") or d_json["date_range"]["end_utc"].startswith("2017-")

    gen = get_pg_session()
    session = next(gen)
    try:
        assert session.get(Building, target_id) is None
    finally:
        gen.close()

    # 2. Execute import into PostgreSQL with authentic historical timestamps and provenance
    imp = client.post(
        "/api/v1/datasets/historical-import",
        headers=h_org1,
        json={
            "dataset_id": "bdg2_multisite",
            "source_building_id": "Hog_education_Casandra",
            "target_building_id": target_id,
            "limit_hours": 240,
            "dry_run": False,
        },
    )
    assert imp.status_code == 200, imp.text
    i_json = imp.json()
    assert i_json["dry_run"] is False
    assert i_json["new_rows"] == 240
    assert i_json["duplicate_rows"] == 0

    # 3. Verify database rows are strictly historical_data & mode='historical'
    gen = get_pg_session()
    session = next(gen)
    try:
        rows = session.scalars(select(EnergyReading).where(EnergyReading.building_id == target_id)).all()
        assert len(rows) == 240
        assert all(r.mode == "historical" for r in rows)
        assert all(r.provenance_class == "historical_data" for r in rows)
        assert max(r.timestamp_utc for r in rows).year <= 2018
    finally:
        gen.close()

    # 4. Re-running same import is idempotent (all duplicates, 0 inserts)
    imp_dup = client.post(
        "/api/v1/datasets/historical-import",
        headers=h_org1,
        json={
            "dataset_id": "bdg2_multisite",
            "source_building_id": "Hog_education_Casandra",
            "target_building_id": target_id,
            "limit_hours": 240,
            "dry_run": False,
        },
    )
    assert imp_dup.status_code == 200, imp_dup.text
    assert imp_dup.json()["new_rows"] == 0
    assert imp_dup.json()["duplicate_rows"] == 240

    # 5. Forecast & consumption endpoints work cleanly on mode='historical'
    fc = client.post(
        "/api/v1/forecast/generate",
        headers=h_org1,
        json={"building_id": target_id, "mode": "historical"},
    )
    assert fc.status_code == 200, fc.text
    assert len(fc.json()["points"]) == 24

    cons = client.get(f"/api/v1/consumption/{target_id}?mode=historical", headers=h_org1)
    assert cons.status_code == 200, cons.text
    assert cons.json()["mode"] == "historical"
    assert cons.json()["provenance_classes"] == ["historical_data"]

    # 6. Other organization cannot import into first org's building
    cross = client.post(
        "/api/v1/datasets/historical-import",
        headers=h_org2,
        json={
            "dataset_id": "uci_steel_industry",
            "source_building_id": "UCI_Industrial_SteelPlant",
            "target_building_id": target_id,
            "limit_hours": 48,
            "dry_run": False,
        },
    )
    assert cross.status_code == 403


def test_reproducible_notebooks_executed_and_valid() -> None:
    import json
    from pathlib import Path

    expected = [
        "01_dataset_overview.ipynb",
        "02_load_profiles_and_anomalies.ipynb",
        "03_forecasting_models_comparison.ipynb",
        "04_building_classification_and_personalization.ipynb",
        "05_nilm_evaluation.ipynb",
    ]
    for name in expected:
        p = Path("notebooks") / name
        assert p.exists(), f"Missing notebook {p}"
        nb = json.loads(p.read_text(encoding="utf-8"))
        assert nb["nbformat"] == 4
        code_cells = [c for c in nb["cells"] if c["cell_type"] == "code"]
        assert code_cells and all(c["execution_count"] is not None and len(c["outputs"]) > 0 for c in code_cells)

