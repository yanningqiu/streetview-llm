from __future__ import annotations

from pathlib import Path

import pandas as pd


CROP_MANIFEST_COLUMNS = [
    "year",
    "view",
    "filename",
    "task_id",
    "pano_id",
    "mission_year",
    "timestamp",
    "lat",
    "lon",
    "heading",
    "pitch",
    "cell_id",
    "image_url_medium",
    "image_url_full",
]


SAMPLE_METADATA_COLUMNS = [
    "pano_id",
    "timestamp",
    "mission_year",
    "filename",
    "heading",
    "pitch",
    "lat",
    "lon",
    "link_equirectangular_medium",
    "link_equirectangular_full",
]


def write_sample_metadata(metadata_csv: Path, output_path: Path, *, limit: int = 100) -> Path:
    frame = pd.read_csv(metadata_csv, usecols=SAMPLE_METADATA_COLUMNS, nrows=max(1, int(limit)))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output_path, index=False)
    return output_path


def _detection_rows(detection_root: Path, *, limit: int | None = None) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for csv_path in sorted(detection_root.glob("*/*/streetview_waste_labels.csv")):
        view = csv_path.parent.parent.name
        year = int(csv_path.parent.name.replace("year_", ""))
        frame = pd.read_csv(
            csv_path,
            usecols=["filename", "task_id", "pano_id"],
            dtype=str,
        )
        frame["view"] = view
        frame["year"] = year
        frames.append(frame)
    if not frames:
        raise FileNotFoundError(f"No detection CSV files found under {detection_root}")
    out = pd.concat(frames, ignore_index=True)
    out = out.drop_duplicates(subset=["year", "view", "filename", "pano_id"])
    if limit is not None and limit > 0:
        out = out.head(int(limit)).copy()
    return out


def _metadata_subset(metadata_csv: Path, pano_ids: set[str]) -> pd.DataFrame:
    usecols = [
        "pano_id",
        "timestamp",
        "mission_year",
        "heading",
        "pitch",
        "lat",
        "lon",
        "link_equirectangular_medium",
        "link_equirectangular_full",
    ]
    chunks: list[pd.DataFrame] = []
    for chunk in pd.read_csv(metadata_csv, usecols=usecols, dtype={"pano_id": str}, chunksize=100_000):
        filtered = chunk.loc[chunk["pano_id"].isin(pano_ids)].copy()
        if not filtered.empty:
            chunks.append(filtered)
    if not chunks:
        raise ValueError(f"No packaged detection pano_id values matched metadata CSV: {metadata_csv}")
    meta = pd.concat(chunks, ignore_index=True)
    return meta.drop_duplicates(subset=["pano_id"], keep="first")


def _assign_grid_cells(frame: pd.DataFrame, grid_gpkg: Path) -> pd.DataFrame:
    import geopandas as gpd

    points = gpd.GeoDataFrame(
        frame.copy(),
        geometry=gpd.points_from_xy(frame["lon"], frame["lat"]),
        crs="EPSG:4326",
    )
    grid = gpd.read_file(grid_gpkg)
    if "cell_id" not in grid.columns:
        raise ValueError(f"Grid must contain cell_id: {grid_gpkg}")
    joined = gpd.sjoin(points.to_crs(grid.crs), grid[["cell_id", "geometry"]], how="left", predicate="within")
    return pd.DataFrame(joined.drop(columns=["geometry", "index_right"], errors="ignore"))


def build_full_city_crop_manifest(
    *,
    metadata_csv: Path,
    detection_root: Path,
    grid_gpkg: Path,
    output_path: Path,
    limit: int | None = None,
) -> Path:
    detections = _detection_rows(detection_root, limit=limit)
    meta = _metadata_subset(metadata_csv, set(detections["pano_id"].astype(str)))
    merged = detections.merge(meta, on="pano_id", how="left", validate="many_to_one")
    missing = int(merged["lat"].isna().sum())
    if missing:
        raise ValueError(f"{missing} detection rows could not be matched to panorama metadata.")
    for col in ("lat", "lon", "heading", "pitch", "mission_year"):
        merged[col] = pd.to_numeric(merged[col], errors="coerce")
    merged = _assign_grid_cells(merged, grid_gpkg)
    merged = merged.rename(
        columns={
            "link_equirectangular_medium": "image_url_medium",
            "link_equirectangular_full": "image_url_full",
        }
    )
    merged = merged[CROP_MANIFEST_COLUMNS].sort_values(["year", "view", "task_id", "filename"])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(output_path, index=False)
    return output_path


def write_panorama_filter_summary(filter_manifest_csv: Path, output_path: Path) -> Path:
    manifest = pd.read_csv(filter_manifest_csv)
    summary = pd.DataFrame(
        [
            {
                "source_files": int(len(manifest)),
                "rows_read": int(pd.to_numeric(manifest["rows_read"], errors="coerce").fillna(0).sum()),
                "rows_inside_amsterdam_centrum": int(pd.to_numeric(manifest["matches"], errors="coerce").fillna(0).sum()),
                "duplicates_dropped": int(pd.to_numeric(manifest["duplicates_dropped"], errors="coerce").fillna(0).sum()),
                "spatial_filter": bool(manifest["spatial_filter"].astype(bool).all())
                if "spatial_filter" in manifest.columns
                else True,
            }
        ]
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(output_path, index=False)
    return output_path
