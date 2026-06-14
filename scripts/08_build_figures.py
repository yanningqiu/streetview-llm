from __future__ import annotations

import argparse
import csv
import shutil
import subprocess
import sys
from pathlib import Path

from _bootstrap import bootstrap


def _normalize_prompt_label_csv(path: Path) -> None:
    if path.suffix.lower() != ".csv":
        return
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    if not rows or not rows[0] or rows[0][0].replace("_", "").lower() != "promptversion":
        return
    rows[0][0] = "prompt_label"
    for row in rows[1:]:
        if row and row[0]:
            row[0] = "final"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerows(rows)


def _copy_final_assets(paths, output_dir: Path) -> None:
    sources = {
        paths.provided_data / "figures/maintext": output_dir / "maintext",
        paths.provided_data / "figures/supplementary": output_dir / "supplementary",
        paths.provided_data / "tables": output_dir / "tables",
    }
    copied_count = 0
    for source, target in sources.items():
        if not source.exists():
            raise FileNotFoundError(f"Packaged asset folder not found: {source}")
        target.mkdir(parents=True, exist_ok=True)
        for path in source.iterdir():
            if path.is_file() and not path.name.startswith("._"):
                copied = target / path.name
                shutil.copy2(path, copied)
                _normalize_prompt_label_csv(copied)
                copied_count += 1
    print(f"Copied packaged figure/table assets: {copied_count}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build or copy final manuscript figures/tables for the reproducibility package.")
    parser.add_argument("--copy-provided", action="store_true", help="Copy already generated final assets into outputs/figures.")
    parser.add_argument("--rebuild", action="store_true", help="Run the manuscript asset builders before copying outputs.")
    parser.add_argument("--output-dir", type=Path, default=None)
    args = parser.parse_args(argv)

    paths = bootstrap()
    output_dir = args.output_dir or (paths.package_root / "outputs/figures")
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.rebuild:
        if not (paths.repo_root / "manuscript_cowork").exists():
            raise RuntimeError("--rebuild requires the full parent repository with manuscript_cowork/.")
        subprocess.run(
            [sys.executable, str(paths.repo_root / "manuscript_cowork/20260603_revision/asset_generation_scripts/build_assets_20260603_revision.py")],
            cwd=paths.repo_root,
            check=True,
        )
        print("Rebuilt 20260603 revision check assets. The 20260423 final bundle is copied from its archived generated assets.")

    _copy_final_assets(paths, output_dir)
    print(f"Wrote/copied final assets to: {output_dir}")
    print("Use --copy-provided for packaged results; full rebuild is documented but intentionally not the smoke-test default.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
