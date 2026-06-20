from __future__ import annotations

import argparse
from pathlib import Path

from _bootstrap import bootstrap


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Rebuild OSM/BAG/surface urban-factor indicators joined to the canonical 100 m grid."
    )
    parser.add_argument("--grid-csv", type=Path, default=None)
    parser.add_argument("--surface-csv", type=Path, default=None)
    parser.add_argument("--bag-summary-csv", type=Path, default=None)
    parser.add_argument("--provided-analysis-csv", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    args = parser.parse_args(argv)

    paths = bootstrap()
    from streetview_waste_repro.urban_factors import build_urban_factor_frame

    output_dir = (args.output_dir or paths.outputs_dir / "urban_factors/grid_100m").expanduser().resolve()
    frame, comparison = build_urban_factor_frame(
        grid_csv=(args.grid_csv or paths.provided_data / "spatial/grid_100m/grid_landuse_zones.csv").expanduser().resolve(),
        surface_csv=(
            args.surface_csv
            or paths.provided_data / "spatial/surface_metrics_100m/grid_physical_surface_metrics.csv"
        ).expanduser().resolve(),
        bag_summary_csv=(
            args.bag_summary_csv
            or paths.provided_data / "spatial/bag/bag_verblijfsobject_grid100m_summary.csv"
        ).expanduser().resolve(),
        provided_analysis_csv=(
            args.provided_analysis_csv
            or paths.provided_data / "spatial/waste_environment_presence_100m/analysis_frame.csv"
        ).expanduser().resolve(),
        output_dir=output_dir,
    )
    print(f"Wrote urban-factor frame: {frame}")
    print(f"Wrote comparison table: {comparison}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
