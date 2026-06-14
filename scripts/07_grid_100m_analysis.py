from __future__ import annotations

import argparse
from pathlib import Path

from _bootstrap import bootstrap


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Run the standalone 100m-grid waste/environment association step "
            "from the packaged analysis frame."
        )
    )
    parser.add_argument("--grid-gpkg", type=Path, default=None)
    parser.add_argument("--surface-gpkg", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--bag-gpkg", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--outcome", choices=["presence", "count"], default="presence")
    args = parser.parse_args(argv)

    paths = bootstrap()
    from streetview_waste_repro.association import run_packaged_association
    from streetview_waste_repro.grid import validate_metric_grid

    validate_metric_grid(args.grid_gpkg or paths.package_grid_100m, expected_cell_size_m=100)
    output_dir = args.output_dir or (paths.package_root / f"outputs/analysis/grid_100m_{args.outcome}")
    run_packaged_association(
        provided_dir=paths.provided_data,
        output_dir=output_dir.expanduser().resolve(),
        outcome=args.outcome,
    )
    print(f"Wrote standalone 100m association outputs: {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
