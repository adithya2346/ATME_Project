"""Task 21 verification: derived BDG2 data attribution and CC BY-SA 4.0 share-alike notices without a code license."""

from __future__ import annotations

from pathlib import Path


def test_bdg2_attribution_and_no_code_license() -> None:
    # Must NOT add or restore a code license file
    for fname in ("LICENSE", "LICENSE.txt", "LICENSE.md", "COPYING"):
        assert not Path(fname).exists(), f"Code license file {fname} must not be added or restored."

    attr_path = Path("data/ATTRIBUTION.md")
    assert attr_path.exists(), "data/ATTRIBUTION.md must exist for derived BDG2 artifacts."
    attr = attr_path.read_text(encoding="utf-8")
    low = attr.lower()

    assert "building-data-genome-project-2" in low
    assert "10.1038/s41597-020-00712-x" in low
    assert "cc by-sa 4.0" in low or "attribution-sharealike 4.0" in low
    assert "clean.csv" in low and "forecast.csv" in low
    assert "derived" in low or "modified" in low or "modifications" in low
    assert "not a code license" in low or "does not grant or impose a code license" in low

    readme = Path("README.md").read_text(encoding="utf-8").lower()
    assert "data/attribution.md" in readme
    assert "attribution-sharealike 4.0" in readme
