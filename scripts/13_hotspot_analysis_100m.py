from __future__ import annotations

import argparse
from pathlib import Path

from _bootstrap import bootstrap


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Recompute Getis-Ord Gi* hotspot tables for the packaged 100 m analysis frame."
    )
    parser.add_argument("--analysis-frame-csv", type=Path, default=None)
    parser.add_argument("--grid-gpkg", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--value-mode", choices=["presence", "rate", "count"], default="presence")
    parser.add_argument("--k", type=int, default=8)
    parser.add_argument("--permutations", type=int, default=199)
    parser.add_argument("--alpha", type=float, default=0.05)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)

    paths = bootstrap()
    from streetview_waste_repro.grid import validate_metric_grid
    from streetview_waste_repro.hotspots import compute_grid_hotspots

    grid_gpkg = (args.grid_gpkg or paths.package_grid_100m).expanduser().resolve()
    validate_metric_grid(grid_gpkg, expected_cell_size_m=100)
    outcome = "presence" if args.value_mode == "presence" else "count"
    analysis_frame = (
        args.analysis_frame_csv
        or paths.provided_data / f"spatial/waste_environment_{outcome}_100m/analysis_frame.csv"
    ).expanduser().resolve()
    output_dir = (args.output_dir or paths.outputs_dir / f"hotspots/grid_100m/{args.value_mode}").expanduser().resolve()
    summary = compute_grid_hotspots(
        analysis_frame_csv=analysis_frame,
        grid_gpkg=grid_gpkg,
        output_dir=output_dir,
        value_mode=args.value_mode,
        k=max(1, int(args.k)),
        permutations=max(0, int(args.permutations)),
        alpha=float(args.alpha),
        seed=int(args.seed),
    )
    print(f"Wrote hotspot summary: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
