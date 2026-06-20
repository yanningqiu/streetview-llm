from __future__ import annotations

import argparse
from pathlib import Path

from _bootstrap import bootstrap


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Refit the spatially adjusted 100 m presence negative-binomial models with Moran eigenvector filters."
    )
    parser.add_argument("--analysis-frame-csv", type=Path, default=None)
    parser.add_argument("--grid-gpkg", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--max-spatial-filters", type=int, default=10)
    parser.add_argument("--max-candidate-filters", type=int, default=30)
    parser.add_argument("--max-search-per-step", type=int, default=15)
    parser.add_argument("--min-delta-aic", type=float, default=2.0)
    args = parser.parse_args(argv)

    paths = bootstrap()
    from streetview_waste_repro.grid import validate_metric_grid
    from streetview_waste_repro.spatial_presence import run_spatial_presence_analysis

    grid_gpkg = (args.grid_gpkg or paths.package_grid_100m).expanduser().resolve()
    validate_metric_grid(grid_gpkg, expected_cell_size_m=100)
    output_dir = (args.output_dir or paths.outputs_dir / "analysis/grid_100m_spatial_presence").expanduser().resolve()
    run_spatial_presence_analysis(
        analysis_frame_csv=(
            args.analysis_frame_csv
            or paths.provided_data / "spatial/waste_environment_presence_100m/analysis_frame.csv"
        ).expanduser().resolve(),
        grid_gpkg=grid_gpkg,
        output_dir=output_dir,
        max_spatial_filters=max(0, int(args.max_spatial_filters)),
        max_candidate_filters=max(1, int(args.max_candidate_filters)),
        max_search_per_step=max(1, int(args.max_search_per_step)),
        min_delta_aic=float(args.min_delta_aic),
    )
    print(f"Wrote spatial presence model outputs: {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
