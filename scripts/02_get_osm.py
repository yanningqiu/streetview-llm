from __future__ import annotations

import argparse
from pathlib import Path

from _bootstrap import bootstrap


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch study-area OSM POI, land-use, surface, building, and road layers via Overpass.")
    parser.add_argument("--boundary", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--grid-gpkg", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--force-refresh-osm", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--timeout-seconds", type=int, default=120)
    parser.add_argument("--max-elements-per-layer", type=int, default=None)
    parser.add_argument("--map-formats", default="png,pdf", help=argparse.SUPPRESS)
    parser.add_argument("--dpi", type=int, default=220, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    paths = bootstrap()
    from streetview_waste_repro.osm_fetch import fetch_osm_layers

    output_dir = args.output_dir or (paths.package_root / "outputs/spatial_landuse")
    grid = args.grid_gpkg or paths.package_grid_100m
    csv_path, status_path = fetch_osm_layers(
        grid_gpkg=grid.expanduser().resolve(),
        output_dir=output_dir.expanduser().resolve(),
        timeout_seconds=max(30, int(args.timeout_seconds)),
        max_elements_per_layer=args.max_elements_per_layer,
    )
    print(f"OSM features: {csv_path}")
    print(f"OSM status: {status_path}")
    print("Packaged OSM-derived 100m summaries remain in data/provided/spatial/osm_raw and data/provided/spatial/grid_100m.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
