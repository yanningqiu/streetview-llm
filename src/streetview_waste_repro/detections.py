from __future__ import annotations

from pathlib import Path


YEARS = tuple(range(2016, 2024))
VIEWS = ("left90", "right90")


def iter_final_detection_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for view in VIEWS:
        for year in YEARS:
            year_dir = root / view / f"year_{year}"
            files.extend([year_dir / "streetview_waste_labels.csv", year_dir / "streetview_waste_labels.jsonl"])
    return files


def classification_csv_args(root: Path) -> list[str]:
    args: list[str] = []
    for view in VIEWS:
        for year in YEARS:
            csv_path = root / view / f"year_{year}" / "streetview_waste_labels.csv"
            args.extend(["--classification-csv", str(csv_path)])
    return args
