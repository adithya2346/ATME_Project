"""Task 22 verification: docs archive structure, broken-link check, no self-assigned scores, and measured README metrics."""

from __future__ import annotations

import re
from pathlib import Path


def test_audit_and_task_notes_archived_without_scores() -> None:
    for root_note in ("AUDIT_REMEDIATION.md", "IMPLEMENTATION_PLAN.md", "TEST_EVIDENCE.md", "task.md"):
        assert not Path(root_note).exists(), f"{root_note} should be moved to docs/archive/"
        assert Path("docs/archive", root_note).exists(), f"docs/archive/{root_note} missing"

    for doc_note in (
        "ENERGIX_3_AUDIT.md",
        "ENERGIX_3_TASKS.md",
        "ENERGIX_4_AUDIT.md",
        "ENERGIX_4_TASKS.md",
        "LOCATION_WEATHER_TASKS.md",
        "REALTIME_AUDIT.md",
        "REALTIME_TASKS.md",
        "STAGING_TASKS.md",
    ):
        assert not Path("docs", doc_note).exists(), f"docs/{doc_note} should be moved to docs/archive/"
        assert Path("docs/archive", doc_note).exists(), f"docs/archive/{doc_note} missing"

    # Self-assigned scorecard ratings must be removed
    score_pattern = re.compile(r"(?:score[^.\n]*\b\d+(?:\.\d+)?\s*/\s*10\b|\b\d+(?:\.\d+)?\s*/\s*10\s*\(provisional)", re.IGNORECASE)
    for md in [Path("README.md"), *Path("docs/archive").glob("*.md")]:
        text = md.read_text(encoding="utf-8")
        assert not score_pattern.search(text), f"Self-assigned /10 score remains in {md}"


def test_readme_publishes_served_metrics_and_valid_links() -> None:
    readme = Path("README.md").read_text(encoding="utf-8")
    low = readme.lower()

    # Served universal pipeline + residual gate disclosure
    assert "10.572%" in readme
    assert "10.205%" in readme
    assert "3.725%" in readme
    assert "universal_xgb_residual.json" in readme
    assert "80.37%" in readme

    # Deployed NILM without retraining (Macro MAE & per-circuit recall)
    assert "nilm_cnn_lstm_multitask_v2" in readme
    assert "58.9291 w" in low or "58.929 w" in low
    assert "0.5383" in readme
    assert "0.1782" in readme
    assert "0.9638" in readme

    # Stack & storage accuracy
    assert "tanstack query" not in low
    assert "alembic" in low and "0005" in readme
    assert "energix_db_path" in low
    assert "file:///" not in low

    # Every relative link in README.md and docs/*.md must point to an existing file
    for md in [Path("README.md"), *Path("docs").glob("*.md")]:
        content = md.read_text(encoding="utf-8")
        assert "file:///" not in content.lower(), f"Machine-local file:/// link remains in {md}"
        for match in re.finditer(r"\]\(([^)#\s]+)\)", content):
            href = match.group(1)
            if href.startswith(("http://", "https://", "mailto:")):
                continue
            resolved_ok = (md.parent / href).exists() or Path(href).exists()
            assert resolved_ok, f"Broken markdown link {href} in {md}"
