"""Trusted server-side data provenance metadata and classification helpers."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Literal

ProvenanceClass = Literal[
    "training_data",
    "historical_data",
    "replay_data",
    "live_data",
    "test_data",
]

VALID_PROVENANCE_CLASSES: frozenset[str] = frozenset(
    {
        "training_data",
        "historical_data",
        "replay_data",
        "live_data",
        "test_data",
    }
)


@dataclass(frozen=True)
class ProvenanceMetadata:
    """Authoritative server-controlled provenance metadata attached to datasets, readings, and forecasts."""

    data_source: str
    data_origin: str
    dataset_version: str
    ingestion_method: str
    observation_timestamp: str
    received_at: str
    availability_timestamp: str
    data_quality_status: str
    provenance_class: ProvenanceClass

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def resolve_server_provenance_class(
    *,
    mode: str,
    credential_type: str = "api_key",
    explicit_test_flag: bool = False,
) -> ProvenanceClass:
    """Determine authoritative provenance class from server mode & auth context, never client labels."""
    if explicit_test_flag or credential_type == "test_fixture":
        return "test_data"
    mapping: dict[str, ProvenanceClass] = {
        "historical": "historical_data",
        "replay": "replay_data",
        "training": "training_data",
        "live": "live_data",
    }
    if mode not in mapping:
        raise ValueError(f"Unsupported provenance mode '{mode}'.")
    return mapping[mode]


def build_provenance_record(
    *,
    data_source: str,
    data_origin: str,
    dataset_version: str,
    ingestion_method: str,
    observation_timestamp: str,
    availability_timestamp: str | None = None,
    data_quality_status: str = "ok",
    mode: str = "live",
    credential_type: str = "api_key",
    explicit_test_flag: bool = False,
    received_at: str | None = None,
) -> ProvenanceMetadata:
    """Construct immutable provenance record assigning server receipt & availability timestamps."""
    now_iso = received_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    avail_iso = availability_timestamp or now_iso
    p_class = resolve_server_provenance_class(
        mode=mode,
        credential_type=credential_type,
        explicit_test_flag=explicit_test_flag,
    )
    return ProvenanceMetadata(
        data_source=data_source.strip(),
        data_origin=data_origin.strip(),
        dataset_version=dataset_version.strip(),
        ingestion_method=ingestion_method.strip(),
        observation_timestamp=observation_timestamp.strip(),
        received_at=now_iso,
        availability_timestamp=avail_iso,
        data_quality_status=data_quality_status.strip(),
        provenance_class=p_class,
    )
