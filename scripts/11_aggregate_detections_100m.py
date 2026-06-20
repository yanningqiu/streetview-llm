from __future__ import annotations

import argparse
from pathlib import Path

from _bootstrap import bootstrap


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Aggregate full-city LLM crop detections to the canonical Amsterdam Centrum 100 m grid."
    )
    parser.add_argument("--detection-root", type=Path, default=None)
    parser.add_argument("--crop-manifest-csv", type=Path, default=None)
    parser.add_argument("--grid-csv", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Limit detection rows for a sample run. Use 0 for the full detection set.",
    )
    args = parser.parse_args(argv)

    paths = bootstrap()
    from streetview_waste_repro.grid import validate_metric_grid
    from streetview_waste_repro.spatial_aggregation import aggregate_detection_grid

    validate_metric_grid(paths.package_grid_100m, expected_cell_size_m=100)
    output_dir = (args.output_dir or paths.outputs_dir / "spatial_aggregation/grid_100m").expanduser().resolve()
    crop_manifest = (
        args.crop_manifest_csv or paths.outputs_dir / "panorama/full_city_crop_manifest.csv"
    ).expanduser().resolve()
    if not crop_manifest.exists():
        raise FileNotFoundError(
            "Full crop manifest is required for detection-to-grid aggregation. "
            "Create it with `python scripts/10_build_panorama_manifest.py --build-crop-manifest --limit 100` "
            "and then run this script with `--limit 100` for a sample run, or pass --crop-manifest-csv "
            "for a full downloaded metadata workflow."
        )
    overall, yearly, analysis = aggregate_detection_grid(
        detection_root=(args.detection_root or paths.full_city_detection_root).expanduser().resolve(),
        crop_manifest_csv=crop_manifest,
        grid_csv=(args.grid_csv or paths.provided_data / "spatial/grid_100m/grid_landuse_zones.csv").expanduser().resolve(),
        output_dir=output_dir,
        limit=None if int(args.limit) <= 0 else int(args.limit),
    )
    print(f"Wrote overall 100 m detection summary: {overall}")
    print(f"Wrote yearly 100 m detection summary: {yearly}")
    print(f"Wrote analysis-ready detection summary: {analysis}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
