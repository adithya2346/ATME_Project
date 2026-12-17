"""Task 12 regression test: NILM loader, manifest, estimation, and evaluation agree on deployed weights."""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pandas as pd

from nilm.estimation import run_nilm_disaggregation
from nilm.models import CNN_WEIGHTS_PATH, EVAL_REPORT_PATH, MANIFEST_PATH, load_deployed_cnn


def test_nilm_loader_manifest_estimation_and_evaluation_agree() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    eval_rep = json.loads(EVAL_REPORT_PATH.read_text(encoding="utf-8"))
    model, ckpt = load_deployed_cnn()

    expected_sha = hashlib.sha256(CNN_WEIGHTS_PATH.read_bytes()).hexdigest()
    assert manifest["artifact_sha256"] == expected_sha
    assert eval_rep.get("artifact_sha256") == expected_sha

    assert ckpt.get("model_name") == manifest["active_model"]
    assert eval_rep.get("selected_model_name") == manifest["active_model"]
    assert eval_rep.get("architecture") == ckpt.get("architecture")
    assert eval_rep.get("model_version") == ckpt.get("version")

    ts = pd.date_range("2026-06-01T00:00:00Z", periods=90, freq="1min")
    df = pd.DataFrame({"timestamp_utc": ts, "value": [1200.0 + 400.0 * np.sin(i / 5.0) for i in range(90)]})
    out = run_nilm_disaggregation(df, building_domain="residential", sampling_interval_seconds=60)
    assert out["model_name"] == manifest["active_model"]
    assert out["model_version"] == str(ckpt.get("version"))
    assert out["predictions"][0]["estimation_method"] == manifest["active_model"]
