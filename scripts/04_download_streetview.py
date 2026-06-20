from __future__ import annotations

import argparse
from pathlib import Path

from _bootstrap import bootstrap


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download Amsterdam street-view metadata/images and optionally build square crops.")
    parser.add_argument("--region", default="Amsterdam_centrum", help=argparse.SUPPRESS)
    parser.add_argument("--paths-config", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--metadata-only", action="store_true", help="Download/filter metadata only; do not download images or make crops.")
    parser.add_argument("--skip-download", action="store_true", help="Reuse an existing metadata CSV supplied with --metadata-csv.")
    parser.add_argument("--metadata-csv", type=Path, default=None, help="Existing metadata CSV for image download/crop generation.")
    parser.add_argument("--max-items", type=int, default=20, help="Number of panoramas to fetch; default keeps the package workflow small.")
    parser.add_argument("--limit", type=int, dest="max_items", help="Alias for --max-items; use --limit 100 for a small reproducible sample.")
    parser.add_argument("--metadata-page-size", type=int, default=50)
    parser.add_argument("--timeout-seconds", type=int, default=60)
    parser.add_argument("--grid-gpkg", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--download-images", action="store_true", help="Download raw panorama images after metadata filtering.")
    parser.add_argument("--make-crops", action="store_true", help="Create 640px left/right crops after image download.")
    parser.add_argument("--views", nargs="+", default=["left90", "right90"])
    parser.add_argument("--out-size", type=int, default=640)
    parser.add_argument("--sample-size", type=int, default=720)
    args = parser.parse_args(argv)

    paths = bootstrap()
    from streetview_waste_repro.package_smoke import (
        crop_images_smoke,
        download_images_smoke,
        fetch_metadata_smoke,
        package_grid_bbox,
    )

    output_dir = (args.output_dir or (paths.package_root / "outputs/streetview_download")).expanduser().resolve()
    metadata_dir = output_dir / "metadata"
    images_dir = output_dir / "images"
    crops_dir = output_dir / "crops"
    if args.skip_download:
        if args.metadata_csv is None:
            raise ValueError("--skip-download requires --metadata-csv")
        metadata_csv = args.metadata_csv.expanduser().resolve()
    else:
        metadata_csv = fetch_metadata_smoke(
            bbox=package_grid_bbox(args.grid_gpkg or paths.package_grid_100m),
            output_dir=metadata_dir,
            target_panoramas=max(1, int(args.max_items)),
            page_size=max(1, int(args.metadata_page_size)),
            timeout_seconds=max(10, int(args.timeout_seconds)),
        )
    print(f"Metadata: {metadata_csv}")
    if args.metadata_only or not args.download_images:
        return 0

    manifest = download_images_smoke(
        metadata_csv=metadata_csv,
        images_dir=images_dir,
        timeout_seconds=max(10, int(args.timeout_seconds)),
    )
    print(f"Images: {images_dir}")
    print(f"Download manifest: {manifest}")

    if args.make_crops:
        crop_manifest = crop_images_smoke(
            metadata_csv=metadata_csv,
            image_manifest=manifest,
            crops_dir=crops_dir,
            views=args.views,
            out_size=max(1, int(args.out_size)),
            sample_size=max(1, int(args.sample_size)),
        )
        print(f"Crops: {crops_dir}")
        print(f"Crop manifest: {crop_manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
