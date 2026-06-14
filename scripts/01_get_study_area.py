from __future__ import annotations

import argparse
from pathlib import Path

from _bootstrap import bootstrap


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Create a standalone Amsterdam Centrum study-area boundary from the packaged 100m grid."
    )
    parser.add_argument("--region", default="Amsterdam_centrum", help=argparse.SUPPRESS)
    parser.add_argument("--raw-root", type=Path, default=None, help="Road-network output root; defaults to data/cache/study_area.")
    parser.add_argument("--grid-gpkg", type=Path, default=None)
    parser.add_argument("--download-road-network", action="store_true", help="Also download OSMnx drive/all road GraphML files.")
    parser.add_argument("--no-simplify", action="store_true", help="Pass simplify=False to OSMnx when downloading roads.")
    args = parser.parse_args(argv)

    paths = bootstrap()
    from streetview_waste_repro.study_area import create_boundary_from_grid, download_osm_road_networks

    raw_root = args.raw_root or (paths.cache_dir / "study_area")
    output_dir = raw_root / "road_networks"
    products = create_boundary_from_grid(grid_gpkg=args.grid_gpkg or paths.package_grid_100m, output_dir=output_dir)
    print(f"Boundary: {products.boundary_gpkg}")
    print(f"Boundary GeoJSON: {products.boundary_geojson}")
    if args.download_road_network:
        road_products = download_osm_road_networks(
            boundary_gpkg=products.boundary_gpkg,
            output_dir=output_dir,
            simplify=not args.no_simplify,
        )
        print(f"Drive graph: {road_products.drive_graphml}")
        print(f"All-roads graph: {road_products.all_graphml}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
