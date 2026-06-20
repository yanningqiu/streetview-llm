from __future__ import annotations

import argparse
from pathlib import Path

from _bootstrap import bootstrap


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Write a small panorama metadata sample, or optionally build the full "
            "crop-to-grid manifest needed for full detection aggregation."
        )
    )
    parser.add_argument("--metadata-csv", type=Path, default=None)
    parser.add_argument("--filter-manifest-csv", type=Path, default=None, help="Optional filter manifest used with --write-filter-summary.")
    parser.add_argument("--detection-root", type=Path, default=None)
    parser.add_argument("--grid-gpkg", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--limit", type=int, default=100, help="Rows to include in the sample metadata table.")
    parser.add_argument(
        "--write-filter-summary",
        action="store_true",
        help="Optionally write a local metadata-filter summary from the full workflow filter manifest.",
    )
    parser.add_argument(
        "--build-crop-manifest",
        action="store_true",
        help=(
            "Also build the full crop manifest by joining full-city detections to metadata and the 100 m grid. "
            "This is intentionally opt-in because the full manifest is a derived workflow file, not packaged data."
        ),
    )
    args = parser.parse_args(argv)

    paths = bootstrap()
    from streetview_waste_repro.panorama_manifest import (
        build_full_city_crop_manifest,
        write_sample_metadata,
    )

    output_dir = (args.output_dir or paths.outputs_dir / "panorama").expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    metadata_csv = args.metadata_csv or paths.metadata_csv
    sample = write_sample_metadata(
        metadata_csv=metadata_csv.expanduser().resolve(),
        output_path=output_dir / f"sample_panorama_metadata_{max(1, int(args.limit))}.csv",
        limit=max(1, int(args.limit)),
    )
    print(f"Wrote sample metadata: {sample}")
    if args.write_filter_summary:
        from streetview_waste_repro.panorama_manifest import write_panorama_filter_summary

        filter_manifest = args.filter_manifest_csv or (
            paths.repo_root
            / "data/ams_amsterdam_centrum/metadata/full_list/processed/amsterdam_centrum_filter_manifest.csv"
        )
        summary = write_panorama_filter_summary(
            filter_manifest_csv=filter_manifest.expanduser().resolve(),
            output_path=output_dir / "panorama_filter_summary.csv",
        )
        print(f"Wrote metadata filter summary: {summary}")
    if args.build_crop_manifest:
        crop_manifest = build_full_city_crop_manifest(
            metadata_csv=metadata_csv.expanduser().resolve(),
            detection_root=(args.detection_root or paths.full_city_detection_root).expanduser().resolve(),
            grid_gpkg=(args.grid_gpkg or paths.package_grid_100m).expanduser().resolve(),
            output_path=output_dir / "full_city_crop_manifest.csv",
            limit=None if int(args.limit) <= 0 else int(args.limit),
        )
        print(f"Wrote full crop manifest: {crop_manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
