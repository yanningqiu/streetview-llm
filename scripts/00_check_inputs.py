from __future__ import annotations

import argparse
import sys
from pathlib import Path

from _bootstrap import bootstrap


def _build_checks(paths):
    from streetview_waste_repro.checks import FileCheck
    from streetview_waste_repro.detections import iter_final_detection_files

    checks = [
        FileCheck(paths.prompt_dir / "system_prompt.txt", "final system prompt"),
        FileCheck(paths.prompt_dir / "user_prompt.txt", "final user prompt"),
        FileCheck(paths.prompt_dir / "schema.json", "final response schema"),
        FileCheck(paths.package_grid_100m, "provided canonical 100m grid"),
        FileCheck(paths.provided_data / "spatial/osm_raw/osm_tag_class_mapping_active.csv", "OSM tag mapping"),
        FileCheck(paths.provided_data / "panorama/sample_panorama_metadata_100.csv", "sample panorama metadata"),
        FileCheck(paths.surface_metrics_100m_gpkg, "provided 100m surface metrics"),
        FileCheck(paths.bag_verblijfsobject_gpkg, "provided BAG verblijfsobject data"),
        FileCheck(paths.provided_data / "yolo/split_ids.csv", "YOLO26 split IDs"),
        FileCheck(paths.provided_data / "yolo/training_config.yml", "YOLO26 training config"),
        FileCheck(paths.provided_data / "yolo/yolo26n_baseline_results.csv", "YOLO26 held-out result table"),
        FileCheck(paths.provided_data / "spatial/hotspots_grid_100m/overall/total_presence/hotspot_results.csv", "provided total-presence hotspot table"),
        FileCheck(paths.provided_data / "tables/Table_S5_api_cost_estimates.csv", "Supplementary Table S5 API costs"),
        FileCheck(paths.provided_data / "tables/Table_S6_yolo26n_baseline.csv", "Supplementary Table S6 YOLO baseline"),
        FileCheck(
            paths.provided_data / "validation/human_annotation/project-4-at-2026-01-11-23-18-7f2e3460.json",
            "human validation annotations",
        ),
        FileCheck(
            paths.provided_data / "validation/ai_detection/gemini_final/combined/streetview_waste_labels.jsonl",
            "final validation AI detections",
        ),
    ]
    checks.extend(FileCheck(path, f"full-city detection {path.parent.parent.name}/{path.parent.name}") for path in iter_final_detection_files(paths.full_city_detection_root))
    return checks


def _build_full_mode_checks(paths):
    from streetview_waste_repro.checks import FileCheck

    return [
        FileCheck(paths.canonical_grid_100m, "repo canonical 100m grid"),
        FileCheck(paths.boundary_gpkg, "repo Amsterdam Centrum boundary"),
        FileCheck(paths.drive_network_graphml, "repo Amsterdam Centrum drive network"),
        FileCheck(paths.metadata_csv, "repo filtered Amsterdam panorama metadata"),
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check required reproducibility-package inputs.")
    parser.add_argument("--mode", choices=["provided", "full"], default="provided")
    parser.add_argument("--strict", action="store_true", help="Return non-zero if any required input is missing.")
    parser.add_argument("--write-checksums", action="store_true", help="Write checksums.sha256 for files under data/provided and prompts/final.")
    args = parser.parse_args(argv)

    paths = bootstrap()
    from streetview_waste_repro.checks import count_csv_rows, count_jsonl_rows, iter_packaged_files, missing_files, sha256_file
    from streetview_waste_repro.grid import validate_metric_grid

    checks = _build_checks(paths)
    if args.mode == "full":
        checks.extend(_build_full_mode_checks(paths))
    missing = missing_files(checks)
    for check in checks:
        status = "OK" if check.path.exists() else "MISSING"
        print(f"{status}\t{check.label}\t{check.path.relative_to(paths.package_root) if check.path.is_relative_to(paths.package_root) else check.path}")

    if paths.package_grid_100m.exists():
        validate_metric_grid(paths.package_grid_100m, expected_cell_size_m=100)
        print(f"OK\tmetric grid validation\t{paths.package_grid_100m.relative_to(paths.package_root)}")
    if args.mode == "full" and paths.canonical_grid_100m.exists() and paths.canonical_grid_100m != paths.package_grid_100m:
        validate_metric_grid(paths.canonical_grid_100m, expected_cell_size_m=100)
        print(f"OK\trepo metric grid validation\t{paths.canonical_grid_100m}")

    for csv_path in paths.full_city_detection_root.rglob("streetview_waste_labels.csv"):
        print(f"ROWS\t{count_csv_rows(csv_path)}\t{csv_path.relative_to(paths.package_root)}")
    for jsonl_path in paths.full_city_detection_root.rglob("streetview_waste_labels.jsonl"):
        print(f"JSONL\t{count_jsonl_rows(jsonl_path)}\t{jsonl_path.relative_to(paths.package_root)}")

    if args.write_checksums:
        checksum_path = paths.package_root / "checksums.sha256"
        targets = iter_packaged_files(paths.package_root)
        with checksum_path.open("w", encoding="utf-8") as handle:
            for path in sorted(targets):
                handle.write(f"{sha256_file(path)}  {path.relative_to(paths.package_root)}\n")
        print(f"Wrote: {checksum_path}")

    if missing:
        print(f"Missing required files: {len(missing)}", file=sys.stderr)
        return 1 if args.strict else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
