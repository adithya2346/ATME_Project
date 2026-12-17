"""Task 15 regression tests: CI configuration enforces no skipped PG tests and Render deployment config."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_ci_workflow_enforces_no_skips_and_render_config() -> None:
    raw = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "\n  verify:\n" in raw or "\n  verify:\r\n" in raw
    assert "skipped" in raw
    assert "-rs" in raw

    render_cfg = (REPO_ROOT / "render.yaml").read_text(encoding="utf-8")
    assert "pip install -r requirements.txt" in render_cfg
    assert "uvicorn api.main:app --host 0.0.0.0 --port $PORT" in render_cfg
