"""Redacted repository secret scanner for CI and local pre-commit checks."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Google API key", re.compile(r"AIza[0-9A-Za-z\-_]{20,}")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub Token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("Private Key Header", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("Stripe/OpenAI Token", re.compile(r"\b(sk-proj-[A-Za-z0-9\-_]{20,}|rk_live_[A-Za-z0-9]+|pk_live_[A-Za-z0-9]+)\b")),
)


def scan_file(path: Path) -> list[str]:
    if not path.is_file():
        return []
    raw = path.read_bytes()
    if b"\x00" in raw[:4096]:
        return []
    text = raw.decode("utf-8", errors="ignore")
    findings: list[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for label, rx in PATTERNS:
            m = rx.search(line)
            if m:
                val = m.group(0)
                redacted = f"{val[:6]}...[REDACTED:{len(val)}]"
                findings.append(f"{path}:{lineno}: {label} ({redacted})")
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan repository files for hardcoded secrets (redacted output).")
    parser.add_argument("--paths", nargs="*", help="Explicit file paths to scan; defaults to git tracked files.")
    args = parser.parse_args(argv)

    if args.paths:
        targets = [Path(p) for p in args.paths]
    else:
        out = subprocess.check_output(["git", "ls-files"], text=True)
        targets = [Path(line.strip()) for line in out.splitlines() if line.strip()]

    all_findings: list[str] = []
    for path in targets:
        if path.as_posix().endswith("scripts/secret_scan.py"):
            continue
        all_findings.extend(scan_file(path))

    if all_findings:
        for item in all_findings:
            print(f"SECRET DETECTED: {item}")
        return 1
    print(f"Secret scan clean across {len(targets)} file(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
