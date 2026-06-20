from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


CATEGORIES = ["cardboard", "garbage_bag", "litter", "bulk_waste", "other"]
OUTCOMES = ["total", *CATEGORIES]


def load_detection_rows(detection_root: Path, *, limit: int | None = None) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    usecols = ["filename", "task_id", "pano_id", "has_waste", "total_count", *CATEGORIES]
    for csv_path in sorted(detection_root.glob("*/*/streetview_waste_labels.csv")):
        view = csv_path.parent.parent.name
        year = int(csv_path.parent.name.replace("year_", ""))
        frame = pd.read_csv(csv_path, usecols=usecols, dtype={"filename": str, "task_id": str, "pano_id": str})
        frame["view"] = view
        frame["year"] = year
        frames.append(frame)
    if not frames:
        raise FileNotFoundError(f"No full-city detection CSV files found under {detection_root}")
    out = pd.concat(frames, ignore_index=True)
    if limit is not None and limit > 0:
        out = out.head(int(limit)).copy()
    for col in ["total_count", *CATEGORIES]:
        out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0)
    out["has_waste_bool"] = (
        out["has_waste"].astype(str).str.lower().isin({"yes", "true", "1"})
        | out["total_count"].gt(0)
    )
    return out


def merge_detections_to_manifest(detections: pd.DataFrame, crop_manifest: pd.DataFrame) -> pd.DataFrame:
    keys = ["year", "view", "filename", "pano_id"]
    missing = [col for col in keys if col not in detections.columns or col not in crop_manifest.columns]
    if missing:
        raise ValueError(f"Missing join columns for detections/crop manifest: {missing}")
    manifest_cols = [*keys, "cell_id", "lat", "lon"]
    merged = detections.merge(crop_manifest[manifest_cols], on=keys, how="left", validate="many_to_one")
    unmatched = int(merged["cell_id"].isna().sum())
    if unmatched:
        raise ValueError(f"{unmatched} detection rows could not be joined to crop manifest cell_id.")
    return merged


def _empty_grid_frame(grid_csv: Path) -> pd.DataFrame:
    grid = pd.read_csv(grid_csv, usecols=["cell_id", "grid_x", "grid_y"])
    return grid.drop_duplicates(subset=["cell_id"])


def _aggregate(grouped: pd.core.groupby.generic.DataFrameGroupBy, keys: list[str]) -> pd.DataFrame:
    rows = grouped.size().rename("image_count").reset_index()
    sum_cols = ["total_count", *CATEGORIES]
    sums = grouped[sum_cols].sum().reset_index()
    rows = rows.merge(sums, on=keys, how="left", validate="one_to_one")

    presence = grouped["has_waste_bool"].sum().rename("total_presence_image_count").reset_index()
    rows = rows.merge(presence, on=keys, how="left", validate="one_to_one")
    for category in CATEGORIES:
        present = grouped[category].apply(lambda s: pd.to_numeric(s, errors="coerce").fillna(0).gt(0).sum())
        present = present.rename(f"{category}_presence_image_count").reset_index()
        rows = rows.merge(present, on=keys, how="left", validate="one_to_one")
    return rows


def _add_rates(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    image_count = pd.to_numeric(out["image_count"], errors="coerce").replace(0, np.nan)
    for outcome in OUTCOMES:
        count_col = f"{outcome}_count"
        if count_col not in out.columns and outcome in out.columns:
            out[count_col] = out[outcome]
        out[f"{outcome}_rate"] = pd.to_numeric(out[count_col], errors="coerce") / image_count
        present_col = f"{outcome}_presence_image_count"
        if present_col in out.columns:
            out[f"{outcome}_presence"] = pd.to_numeric(out[present_col], errors="coerce") / image_count
    out["excluded_low_sample"] = False
    return out


def aggregate_detection_grid(
    *,
    detection_root: Path,
    crop_manifest_csv: Path,
    grid_csv: Path,
    output_dir: Path,
    limit: int | None = None,
) -> tuple[Path, Path, Path]:
    detections = load_detection_rows(detection_root, limit=limit)
    crop_manifest = pd.read_csv(crop_manifest_csv, dtype={"filename": str, "pano_id": str, "cell_id": str})
    merged = merge_detections_to_manifest(detections, crop_manifest)
    base_grid = _empty_grid_frame(grid_csv)

    overall = _aggregate(merged.groupby("cell_id", dropna=False), ["cell_id"])
    overall = base_grid.merge(overall, on="cell_id", how="left", validate="one_to_one")
    fill_cols = ["image_count", "total_count", *CATEGORIES, *[f"{outcome}_presence_image_count" for outcome in OUTCOMES]]
    for col in fill_cols:
        if col in overall.columns:
            overall[col] = pd.to_numeric(overall[col], errors="coerce").fillna(0)
    overall = _add_rates(overall)

    yearly = _aggregate(merged.groupby(["year", "cell_id"], dropna=False), ["year", "cell_id"])
    yearly = yearly.merge(base_grid, on="cell_id", how="left", validate="many_to_one")
    yearly = _add_rates(yearly)
    yearly = yearly.sort_values(["year", "cell_id"])

    analysis_ready = overall.loc[overall["image_count"].gt(0)].copy().sort_values("cell_id")
    output_dir.mkdir(parents=True, exist_ok=True)
    overall_path = output_dir / "grid_100m_detection_summary.csv"
    yearly_path = output_dir / "grid_100m_detection_summary_by_year.csv"
    analysis_path = output_dir / "grid_100m_detection_analysis_ready.csv"
    overall.to_csv(overall_path, index=False)
    yearly.to_csv(yearly_path, index=False)
    analysis_ready.to_csv(analysis_path, index=False)
    return overall_path, yearly_path, analysis_path
