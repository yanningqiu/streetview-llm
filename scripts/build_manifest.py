from __future__ import annotations

import csv
from pathlib import Path

from _bootstrap import bootstrap


def _category(path: Path) -> str:
    parts = path.parts
    if "scripts" in parts:
        return "script"
    if "src" in parts:
        return "source"
    if "docs" in parts:
        return "documentation"
    if "prompts" in parts:
        return "prompt"
    if path.name in {"README.md", "environment.yml", "run_all.py"}:
        return "package"
    if "detections" in parts:
        return "detection"
    if "validation" in parts:
        return "validation"
    if "spatial" in parts:
        return "spatial"
    if "figures" in parts:
        return "figure"
    if "tables" in parts:
        return "table"
    return "provided"


def _source_hint(path: Path) -> str:
    text = path.as_posix()
    if "/scripts/" in text or "/src/" in text or text.endswith("run_all.py"):
        return "reproducibility package code"
    if "/docs/" in text or text.endswith("README.md"):
        return "reproducibility package documentation"
    if text.endswith("environment.yml"):
        return "reproducibility package environment specification"
    if "/detections/full_city/" in text:
        return "full-city Gemini final detection output"
    if "/validation/human_annotation/" in text:
        return "human validation annotation export"
    if "/validation/ai_detection/" in text:
        return "final validation AI detection output"
    if "/spatial/osm_raw/" in text:
        return "study-area OSM acquisition and classification workflow"
    if "/spatial/bag/" in text:
        return "PDOK BAG verblijfsobject acquisition and 100m summary workflow"
    if "/spatial/grid_100m/" in text:
        return "canonical Amsterdam Centrum 100m grid workflow"
    if "/spatial/surface_metrics_100m/" in text:
        return "100m OSM-derived physical surface metrics"
    if "/spatial/waste_environment_" in text:
        return "100m waste-environment association workflow"
    if "/figures/" in text or "/tables/" in text:
        return "final manuscript asset workflow"
    if "/prompts/final/" in text:
        return "final prompt package"
    return "provided reproducibility file"


def main() -> int:
    paths = bootstrap()
    from streetview_waste_repro.checks import iter_packaged_files, sha256_file

    rows: list[dict[str, str | int]] = []
    for path in iter_packaged_files(paths.package_root):
        rows.append(
            {
                "path": path.relative_to(paths.package_root).as_posix(),
                "category": _category(path),
                "source_hint": _source_hint(path),
                "size_bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )

    out_path = paths.package_root / "manifest.csv"
    with out_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["path", "category", "source_hint", "size_bytes", "sha256"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
