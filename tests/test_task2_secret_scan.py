"""Task 2 regression tests: secret scanning coverage in tree and CI."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_secret_scanner_detects_Synthetic_google_key_redacted(tmp_path: Path) -> None:
    leaked = tmp_path / "sample.env"
    fake_key = "AIza" + "SyTestSecretPatternValue1234567890"
    leaked.write_text(f"GOOGLE_GEOCODING_API_KEY={fake_key}\n", encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "secret_scan.py"), "--paths", str(leaked)],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert proc.returncode == 1
    assert fake_key not in proc.stdout
    assert fake_key not in proc.stderr
    assert "REDACTED" in proc.stdout or "AIzaSy..." in proc.stdout


def test_tracked_tree_has_zero_secrets_and_ci_runs_secret_scan() -> None:
    ci_yml = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "scripts/secret_scan.py" in ci_yml

    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "secret_scan.py")],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
