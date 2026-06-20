from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def run_script(name: str, *args: str) -> None:
    cmd = [sys.executable, str(ROOT / "scripts" / name), *args]
    print("[RUN]", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the reproducibility workflow.")
    parser.add_argument("--mode", choices=["provided", "full"], default="provided")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--include-spatial", action="store_true", help="Also refit the spatially adjusted MESF presence models.")
    parser.add_argument("--hotspot-permutations", type=int, default=199)
    args = parser.parse_args(argv)

    run_script("00_check_inputs.py", "--strict")
    if args.mode == "full":
        run_script("01_get_study_area.py")
        run_script("02_get_osm.py")
        run_script("03_get_bag.py")
        run_script("04_download_streetview.py", "--metadata-only")
    run_script("06_validate.py")
    if not args.smoke:
        run_script("07_grid_100m_analysis.py", "--outcome", "presence")
        run_script("07_grid_100m_analysis.py", "--outcome", "count")
        run_script("12_build_urban_factors.py")
        run_script(
            "13_hotspot_analysis_100m.py",
            "--value-mode",
            "presence",
            "--permutations",
            str(max(0, int(args.hotspot_permutations))),
        )
        if args.include_spatial:
            run_script("14_spatial_presence_model.py")
    run_script("08_build_figures.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
