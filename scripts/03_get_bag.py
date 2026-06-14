from __future__ import annotations

import argparse
from pathlib import Path

from _bootstrap import bootstrap


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch PDOK BAG verblijfsobject data for the study area and summarize it on the 100m grid.")
    parser.add_argument("--grid-gpkg", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--limit", type=int, default=1000)
    args = parser.parse_args(argv)

    paths = bootstrap()
    from streetview_waste_repro.bag import fetch_bag_verblijfsobject

    fetch_bag_verblijfsobject(
        grid_gpkg=(args.grid_gpkg or paths.package_grid_100m).expanduser().resolve(),
        output_dir=(args.output_dir or (paths.package_root / "outputs/bag")).expanduser().resolve(),
        limit=max(1, int(args.limit)),
    )
    print(f"BAG outputs: {args.output_dir or (paths.package_root / 'outputs/bag')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
