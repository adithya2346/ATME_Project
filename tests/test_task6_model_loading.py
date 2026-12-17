"""Task 6 regression tests: restrict personalized artifact paths to PERSONALIZED_DIR and verify stored SHA-256."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from fastapi import HTTPException

from api import v1_routes


def test_rejects_artifact_path_outside_personalized_dir(tmp_path: Path) -> None:
    outside_file = tmp_path / "outside.joblib"
    outside_file.write_bytes(b"not-a-safe-pickle")
    sha = hashlib.sha256(outside_file.read_bytes()).hexdigest()

    pers_dir = tmp_path / "personalized"
    pers_dir.mkdir()

    with pytest.raises(HTTPException) as exc_info:
        v1_routes._resolve_verified_personalized_artifact(
            {"active_model_path": str(outside_file), "artifact_sha256": sha},
            personalized_dir=pers_dir,
        )
    assert exc_info.value.status_code == 400


def test_rejects_missing_or_mismatched_artifact_sha256(tmp_path: Path) -> None:
    pers_dir = tmp_path / "personalized"
    pers_dir.mkdir()
    model_file = pers_dir / "bld_ridge.joblib"
    model_file.write_bytes(b"original-content")

    # Missing hash
    with pytest.raises(HTTPException) as missing_exc:
        v1_routes._resolve_verified_personalized_artifact(
            {"active_model_path": str(model_file)},
            personalized_dir=pers_dir,
        )
    assert missing_exc.value.status_code in (400, 500)

    # Mismatched hash (tampered artifact)
    with pytest.raises(HTTPException) as bad_exc:
        v1_routes._resolve_verified_personalized_artifact(
            {"active_model_path": str(model_file), "artifact_sha256": "0" * 64},
            personalized_dir=pers_dir,
        )
    assert bad_exc.value.status_code == 500


def test_accepts_artifact_inside_personalized_dir_with_matching_sha256(tmp_path: Path) -> None:
    pers_dir = tmp_path / "personalized"
    pers_dir.mkdir()
    model_file = pers_dir / "bld_ridge.joblib"
    payload = b"valid-artifact-bytes"
    model_file.write_bytes(payload)
    sha = hashlib.sha256(payload).hexdigest()

    resolved = v1_routes._resolve_verified_personalized_artifact(
        {"active_model_path": str(model_file), "artifact_sha256": sha},
        personalized_dir=pers_dir,
    )
    assert resolved == model_file.resolve()
