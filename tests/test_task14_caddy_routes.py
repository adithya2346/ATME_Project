"""Task 14 regression test: verify Caddyfile.staging @backend matcher covers every FastAPI API route."""

from __future__ import annotations

import fnmatch
import re
from pathlib import Path

from api.main import app

REPO_ROOT = Path(__file__).resolve().parents[1]


def _extract_caddy_backend_patterns() -> list[str]:
    text = (REPO_ROOT / "Caddyfile.staging").read_text(encoding="utf-8")
    m = re.search(r"@backend\s*\{\s*path\s+([^\n}]+)", text)
    assert m is not None, "Could not find @backend path matcher in Caddyfile.staging"
    return [tok.strip() for tok in m.group(1).split() if tok.strip()]


def test_caddyfile_staging_matches_all_fastapi_routes() -> None:
    patterns = _extract_caddy_backend_patterns()
    assert "/readings*" in patterns

    api_paths = sorted(p for p in app.openapi()["paths"].keys() if p != "/")
    # Check docs/openapi/redoc paths as well
    all_routes = sorted(set(api_paths) | {"/docs", "/openapi.json", "/redoc"})

    uncovered: list[str] = []
    for route in all_routes:
        # Replace path params like {building_id} with concrete segment for glob matching
        concrete = re.sub(r"\{[^}]+\}", "sample_id", route)
        if not any(fnmatch.fnmatchcase(concrete, pat) for pat in patterns):
            uncovered.append(route)

    assert not uncovered, f"FastAPI routes missing from Caddyfile.staging @backend: {uncovered}"


def test_caddyfile_staging_sets_default_sni_for_non_sni_clients() -> None:
    text = (REPO_ROOT / "Caddyfile.staging").read_text(encoding="utf-8")
    assert "default_sni 127.0.0.1" in text, (
        "Caddyfile.staging must configure default_sni so HTTPS requests to 127.0.0.1 without SNI succeed."
    )
