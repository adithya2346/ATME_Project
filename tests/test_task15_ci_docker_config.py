"""Task 15 & Amendment A regression tests: CI configuration validates Docker staging + no skipped PG tests."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_ci_workflow_enforces_no_skips_and_staging_docker_smoke() -> None:
    raw = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "\n  verify:\n" in raw or "\n  verify:\r\n" in raw
    assert "\n  staging-docker:\n" in raw or "\n  staging-docker:\r\n" in raw
    assert "skipped" in raw
    assert "-rs" in raw
    assert "docker compose -f docker-compose.staging.yml" in raw
    assert "up -d --wait" in raw
    assert "8443" in raw
    assert "/readings/latest" in raw
    assert "/api/v1/health/db" in raw
