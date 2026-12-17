"""Real PostgreSQL regression tests; every fixture transaction is rolled back."""
import asyncio
from datetime import datetime, timezone
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session
from starlette.requests import Request

from api.v1_routes import AuthContext, V1ForecastRequest, v1_generate_forecast, v1_ingest_csv
from db.models import Building, EnergyReading, Organization
from db.session import build_engine, get_database_url


@pytest.fixture
def context():
    engine = build_engine(get_database_url())
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection)
        suffix = uuid.uuid4().hex
        org = Organization(id=suffix, name="Isolated integrity test", slug=suffix)
        session.add(org)
        session.flush()
        building = Building(building_id=suffix, organization_id=suffix, display_name="Test fixture", timezone="UTC", building_category="Residential")
        session.add(building)
        session.flush()
        ctx = AuthContext(actor_id="test", org_id=suffix, role="owner", credential_type="jwt")
        try:
            yield session, building, ctx
        finally:
            session.close()
            transaction.rollback()
    engine.dispose()


def add_reading(session, building, hour, value, mode="historical"):
    timestamp = datetime(2025, 1, 1, hour, tzinfo=timezone.utc)
    session.add(EnergyReading(building_id=building.building_id, mode=mode, timestamp_utc=timestamp,
        energy_kwh=value, average_power_kw=value, interval_duration_seconds=3600,
        received_at_utc=timestamp, available_at_utc=timestamp, source="isolated_test",
        provenance_class="test_data", quality_flag="test_data", revision=1, is_latest=True))
    session.flush()


def test_forecast_excludes_future_observations_and_other_modes(context):
    session, building, ctx = context
    add_reading(session, building, 0, 2)
    add_reading(session, building, 1, 1000)
    add_reading(session, building, 0, 9000, mode="live")
    result = v1_generate_forecast(
        V1ForecastRequest(building_id=building.building_id, mode="historical", origin_utc="2025-01-01T00:00:00Z"),
        Request({"type": "http", "method": "POST", "headers": []}),
        ctx,
        session,
    )
    assert len(result["points"]) == 24
    assert all(point["predicted_kwh"] == 2 for point in result["points"])


def csv_request(text):
    async def receive():
        return {"type": "http.request", "body": text.encode(), "more_body": False}
    return Request({"type": "http", "method": "POST", "headers": []}, receive)


@pytest.mark.parametrize("value", ["nan", "inf", "-inf"])
def test_csv_rejects_nonfinite_values(context, value):
    session, building, ctx = context
    with pytest.raises(HTTPException) as error:
        asyncio.run(v1_ingest_csv(csv_request(f"timestamp,kwh\n2025-01-01T00:00:00Z,{value}\n"),
            building.building_id, False, ctx, session))
    assert error.value.status_code == 400


def test_csv_has_historical_provenance(context):
    session, building, ctx = context
    result = asyncio.run(v1_ingest_csv(csv_request("timestamp,kwh\n2025-01-01T00:00:00Z,2\n"),
        building.building_id, False, ctx, session))
    assert result["provenance_class"] == "historical_data"


def test_consumption_and_export_reconcile_and_enforce_tenant(context):
    from fastapi.testclient import TestClient
    from api.main import app
    from api.v1_routes import get_pg_session, require_auth
    session, building, ctx = context
    add_reading(session, building, 0, 2, mode="live")
    add_reading(session, building, 1, 3, mode="live")
    add_reading(session, building, 0, 999, mode="historical")
    app.dependency_overrides[get_pg_session] = lambda: session
    app.dependency_overrides[require_auth] = lambda: ctx
    try:
        client = TestClient(app)
        url = f"/api/v1/consumption/{building.building_id}"
        response = client.get(url)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["count"] == 2
        assert result["total_kwh"] == 5
        assert result["severity"]["level"] == "UNCLASSIFIED"
        export = client.get(url + "/export.csv")
        assert export.status_code == 200
        assert "999" not in export.text
        assert len(export.text.strip().splitlines()) == 3
        assert client.get(url, params={"start": "2025-01-02T00:00:00Z", "end": "2025-01-01T00:00:00Z"}).status_code == 400
        other_ctx = ctx.model_copy(update={"org_id": "other-org"})
        app.dependency_overrides[require_auth] = lambda: other_ctx
        assert client.get(url).status_code == 403
        assert client.get(url + "/export.csv").status_code == 403
    finally:
        app.dependency_overrides.clear()
