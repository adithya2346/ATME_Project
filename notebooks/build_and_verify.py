"""Build and deterministically execute authentic EDA & evaluation Jupyter notebooks."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
NOTEBOOKS_DIR = REPO_ROOT / "notebooks"


def _md(source: str) -> dict[str, Any]:
    lines = [line + "\n" for line in source.strip().splitlines()]
    if lines:
        lines[-1] = lines[-1].rstrip("\n")
    return {"cell_type": "markdown", "metadata": {}, "source": lines}


def _code(source: str, exec_count: int, ns: dict[str, Any]) -> dict[str, Any]:
    clean = source.strip()
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(clean, "<notebook-cell>", "exec"), ns)
    out_text = buf.getvalue()
    outputs: list[dict[str, Any]] = []
    if out_text:
        outputs.append(
            {
                "name": "stdout",
                "output_type": "stream",
                "text": [line + "\n" for line in out_text.rstrip("\n").splitlines()],
            }
        )
    src_lines = [line + "\n" for line in clean.splitlines()]
    if src_lines:
        src_lines[-1] = src_lines[-1].rstrip("\n")
    return {
        "cell_type": "code",
        "execution_count": exec_count,
        "metadata": {},
        "outputs": outputs,
        "source": src_lines,
    }


def _make_nb(cells: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {"display_name": "Python 3.11 (ENERGIX)", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.11"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


NOTEBOOK_SPECS: list[tuple[str, str, list[tuple[str, str]]]] = [
    (
        "01_dataset_overview.ipynb",
        "01 — Dataset Overview & Provenance Registry",
        [
            (
                "md",
                """
# ENERGIX AI 4.0 — Notebook 01: Authentic Dataset & Facility Registry
Inspects `data/registry/dataset_registry.json`, `data/registry/facility_registry.json`, and `data/registry/quality_report.json` across the 72 verified physical facilities (1,271,429 canonical hourly observations) with full licensing and external archive limitation transparency.
                """,
            ),
            (
                "code",
                """
import json
from pathlib import Path
import pandas as pd

root = Path.cwd()
if not (root / "data" / "registry").exists():
    root = root.parent

ds_reg = json.loads((root / "data/registry/dataset_registry.json").read_text(encoding="utf-8"))
fac_reg = json.loads((root / "data/registry/facility_registry.json").read_text(encoding="utf-8"))
qual = json.loads((root / "data/registry/quality_report.json").read_text(encoding="utf-8"))

print(f"Total canonical hourly rows: {qual['total_rows']:,}")
print(f"Total verified physical facilities: {fac_reg['total_facilities']} (unique identities: {fac_reg['unique_physical_identities']})")
print("Domain facility counts:", qual["buildings_by_domain"])
                """,
            ),
            (
                "code",
                """
ds_df = pd.DataFrame([
    {
        "dataset_id": d["dataset_id"],
        "license": d["license"],
        "sampling": d["sampling_frequency"],
        "buildings": d["number_of_buildings"],
        "raw_observations": d["number_of_observations"],
        "date_range": d["date_range"],
    }
    for d in ds_reg["datasets"]
])
print(ds_df.to_string(index=False))

fac_df = pd.DataFrame(fac_reg["facilities"])
print("\\nCanonical category distribution across verified facilities:")
print(fac_df.groupby(["dataset_source", "normalized_category"])["number_of_observations"].agg(["count", "sum"]).to_string())
                """,
            ),
        ],
    ),
    (
        "02_load_profiles_and_anomalies.ipynb",
        "02 — Domain Load Profiles & Quality Checks",
        [
            (
                "md",
                """
# ENERGIX AI 4.0 — Notebook 02: Domain Load Profiles & Hourly Quality Signals
Computes authentic hourly summary profiles per domain from `data/processed/canonical_hourly.csv.gz` using streaming chunk aggregation (no synthetic series).
                """,
            ),
            (
                "code",
                """
from pathlib import Path
import pandas as pd

root = Path.cwd()
if not (root / "data" / "processed").exists():
    root = root.parent

canon_path = root / "data/processed/canonical_hourly.csv.gz"
totals = {}
counts = {}
peaks = {}
imputed = {}
for chunk in pd.read_csv(
    canon_path,
    usecols=["building_category", "energy_kwh", "observed_or_imputed"],
    chunksize=150_000,
):
    for cat, grp in chunk.groupby("building_category"):
        vals = pd.to_numeric(grp["energy_kwh"], errors="coerce").dropna()
        totals[cat] = totals.get(cat, 0.0) + float(vals.sum())
        counts[cat] = counts.get(cat, 0) + int(len(vals))
        peaks[cat] = max(peaks.get(cat, 0.0), float(vals.max()) if len(vals) else 0.0)
        imputed[cat] = imputed.get(cat, 0) + int((grp["observed_or_imputed"] != "observed").sum())

summary = pd.DataFrame([
    {
        "domain": cat,
        "valid_hours": counts[cat],
        "mean_kwh": round(totals[cat] / max(counts[cat], 1), 3),
        "max_hourly_kwh": round(peaks[cat], 3),
        "non_observed_rows": imputed[cat],
    }
    for cat in sorted(counts)
])
print(summary.to_string(index=False))
                """,
            ),
        ],
    ),
    (
        "03_forecasting_models_comparison.ipynb",
        "03 — Forecasting Benchmark & Chronological Evaluation",
        [
            (
                "md",
                """
# ENERGIX AI 4.0 — Notebook 03: Universal, Industrial & Legacy Benchmark Comparison
Inspects the verified chronological evaluation outputs (`data/metrics.json`, `universal/artifacts/universal_evaluation.json`, `universal/artifacts/industrial_evaluation.json`) and validates seen vs unseen error metrics.
                """,
            ),
            (
                "code",
                """
import json
from pathlib import Path
import pandas as pd

root = Path.cwd()
if not (root / "universal" / "artifacts").exists():
    root = root.parent

leg = json.loads((root / "data/metrics.json").read_text(encoding="utf-8"))
univ = json.loads((root / "universal/artifacts/universal_evaluation.json").read_text(encoding="utf-8"))
ind = json.loads((root / "universal/artifacts/industrial_evaluation.json").read_text(encoding="utf-8"))

print(f"Member 1 BDG2 Hog Benchmark -> LightGBM MAPE: {leg['mape']:.3f}% vs Weekly Baseline MAPE: {leg['baseline_mape']:.3f}%")

rows = []
for split_key, split_label in [("seen_buildings_holdout", "Seen (56 buildings)"), ("unseen_buildings_holdout", "Unseen (16 buildings)")]:
    for m_name, vals in univ[split_key]["overall"].items():
        rows.append({"split": split_label, "model": m_name, "mae": vals["mae"], "rmse": vals["rmse"], "wape": vals["wape"], "mase": vals["mase"]})
for m_name in ("industrial_specific_model", "universal_global_model", "baseline_prev_week"):
    vals = ind[m_name]
    rows.append({"split": "Industrial (16 buildings)", "model": m_name, "mae": vals["mae"], "rmse": vals["rmse"], "wape": vals["wape"], "mase": vals["mase"]})

print("\\n" + pd.DataFrame(rows).to_string(index=False))
                """,
            ),
        ],
    ),
    (
        "04_building_classification_and_personalization.ipynb",
        "04 — Building Classification Audit & Personalization Protocol",
        [
            (
                "md",
                """
# ENERGIX AI 4.0 — Notebook 04: Site-Disjoint Building Classification & Abstention
Inspects `universal/artifacts/classification_report.json`, confusion matrices, and confidence-threshold behavior (`< 0.55 -> UNKNOWN`).
                """,
            ),
            (
                "code",
                """
import json
from pathlib import Path
import pandas as pd

root = Path.cwd()
if not (root / "universal" / "artifacts").exists():
    root = root.parent

rep = json.loads((root / "universal/artifacts/classification_report.json").read_text(encoding="utf-8"))
print(f"Protocol: {rep['evaluation_protocol']}")
print(f"Buildings evaluated: {rep['total_buildings_evaluated']} across {rep['unique_sites_grouped']} physical sites")
print(f"Domain counts: {rep['domain_counts']}")

cmp_rows = []
for name, info in rep["models"].items():
    cmp_rows.append({"classifier": name, "macro_f1": info["macro_f1"], "weighted_f1": info["weighted_f1"], "accuracy": info["accuracy"]})
print("\\n" + pd.DataFrame(cmp_rows).to_string(index=False))
print(f"\\nNote: Small industrial support ({rep['domain_counts'].get('Industrial', 0)} buildings) limits unassisted industrial precision; metadata + human confirmation remains primary.")
                """,
            ),
        ],
    ),
    (
        "05_nilm_evaluation.ipynb",
        "05 — Residential Circuit-Level NILM Evaluation",
        [
            (
                "md",
                """
# ENERGIX AI 4.0 — Notebook 05: UCI Household Seq2Point CNN Evaluation
Inspects `nilm/artifacts/nilm_evaluation.json` and `data/registry/nilm_dataset_registry.json`, highlighting circuit-level vs unallocated residual boundaries and blocked external plug-level archives.
                """,
            ),
            (
                "code",
                """
import json
from pathlib import Path
import pandas as pd

root = Path.cwd()
if not (root / "nilm" / "artifacts").exists():
    root = root.parent

neval = json.loads((root / "nilm/artifacts/nilm_evaluation.json").read_text(encoding="utf-8"))
nreg = json.loads((root / "data/registry/nilm_dataset_registry.json").read_text(encoding="utf-8"))

test_sec = neval.get("test_metrics") or neval.get("validation_metrics")
cnn = test_sec["seq2point_cnn"]
print(f"Evaluated test minutes: {cnn['evaluated_points']:,} | Macro MAE: {cnn['macro_mae_w']:.2f} W | Macro F1: {cnn['macro_f1']:.3f}")
print(f"Unallocated residual share: {cnn['unallocated_residual_share']*100:.2f}% | Energy conservation violations: {cnn['conservation_violations']}")

rows = [{"circuit": k, **v} for k, v in cnn["per_circuit"].items()]
print("\\n" + pd.DataFrame(rows)[["circuit", "mae_w", "rmse_w", "sae", "precision", "recall", "f1"]].to_string(index=False))
print("\\nExternal NILM status:", {d["dataset_id"]: d["status"] for d in nreg.get("blocked_external_sources", [])})
                """,
            ),
        ],
    ),
]


def build_and_execute_all(output_dir: Path = NOTEBOOKS_DIR) -> list[dict[str, Any]]:
    """Generate, execute, verify outputs, and save all 5 notebooks."""
    output_dir.mkdir(parents=True, exist_ok=True)
    summary: list[dict[str, Any]] = []
    for filename, title, specs in NOTEBOOK_SPECS:
        ns: dict[str, Any] = {}
        cells: list[dict[str, Any]] = []
        exec_idx = 1
        code_cells = 0
        for kind, src in specs:
            if kind == "md":
                cells.append(_md(src))
            else:
                cells.append(_code(src, exec_idx, ns))
                exec_idx += 1
                code_cells += 1
        nb = _make_nb(cells)
        target = output_dir / filename
        target.write_text(json.dumps(nb, indent=2) + "\n", encoding="utf-8")
        summary.append(
            {
                "file": str(target.relative_to(REPO_ROOT)),
                "title": title,
                "code_cells_executed": code_cells,
                "outputs_captured": sum(1 for c in cells if c.get("outputs")),
            }
        )
    return summary


if __name__ == "__main__":
    results = build_and_execute_all()
    print(json.dumps(results, indent=2))
