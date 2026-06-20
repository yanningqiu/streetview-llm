from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


SURFACE_Z = {
    "green_share": "green_z",
    "water_share": "water_z",
    "building_share": "building_z",
    "road_all_length_m_per_km2": "road_density_z",
}

POI_DENSITY_SPECS = {
    "detail_poi_count_food_drink_nightlife": "poi_food_drink_nightlife_density_per_km2",
    "detail_poi_count_retail": "poi_retail_density_per_km2",
    "detail_poi_count_culture_tourism": "poi_culture_tourism_density_per_km2",
    "detail_poi_count_lodging": "poi_lodging_density_per_km2",
    "detail_poi_count_green_leisure": "poi_green_leisure_density_per_km2",
    "poi_count_public_service": "poi_public_service_density_per_km2",
}

FUNCTION_Z = {
    "poi_food_drink_nightlife_density_per_km2": "poi_food_drink_nightlife_density_z",
    "poi_retail_density_per_km2": "poi_retail_density_z",
    "poi_culture_tourism_density_per_km2": "poi_culture_tourism_density_z",
    "poi_lodging_density_per_km2": "poi_lodging_density_z",
    "poi_green_leisure_density_per_km2": "poi_green_leisure_density_z",
    "poi_public_service_density_per_km2": "poi_public_service_density_z",
    "bag_vbo_density_woonfunctie_per_km2": "bag_woonfunctie_density_z",
}


def _standardize(series: pd.Series, mask: pd.Series) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce").astype(float)
    ref = values.loc[mask & values.notna()]
    std = float(ref.std(ddof=0)) if len(ref) else np.nan
    mean = float(ref.mean()) if len(ref) else np.nan
    if not np.isfinite(std) or std == 0:
        return pd.Series(np.nan, index=series.index)
    return (values - mean) / std


def _valid_analysis_mask(frame: pd.DataFrame) -> pd.Series:
    if "image_count" not in frame.columns:
        return pd.Series(True, index=frame.index)
    excluded = (
        frame["excluded_low_sample"].astype(str).str.lower().isin({"true", "1", "yes"})
        if "excluded_low_sample" in frame.columns
        else pd.Series(False, index=frame.index)
    )
    return pd.to_numeric(frame["image_count"], errors="coerce").fillna(0).gt(0) & ~excluded


def build_urban_factor_frame(
    *,
    grid_csv: Path,
    surface_csv: Path,
    bag_summary_csv: Path,
    output_dir: Path,
    provided_analysis_csv: Path | None = None,
) -> tuple[Path, Path]:
    grid = pd.read_csv(grid_csv)
    surface = pd.read_csv(surface_csv)
    bag = pd.read_csv(bag_summary_csv)
    frame = grid.merge(surface, on="cell_id", how="left", suffixes=("", "_surface"), validate="one_to_one")
    keep_bag = ["cell_id", "bag_vbo_count_woonfunctie", "bag_vbo_density_woonfunctie_per_km2"]
    frame = frame.merge(bag[keep_bag], on="cell_id", how="left", validate="one_to_one")

    area_m2 = pd.to_numeric(frame.get("cell_area_m2_surface", frame.get("cell_area_m2")), errors="coerce")
    frame["cell_area_km2"] = area_m2 / 1_000_000.0
    area_km2 = frame["cell_area_km2"].replace(0, np.nan)
    for count_col, density_col in POI_DENSITY_SPECS.items():
        frame[density_col] = pd.to_numeric(frame[count_col], errors="coerce").fillna(0) / area_km2

    valid_mask = _valid_analysis_mask(frame)
    for source_col, z_col in SURFACE_Z.items():
        frame[z_col] = _standardize(frame[source_col], valid_mask)
    for source_col, z_col in FUNCTION_Z.items():
        log_col = source_col.replace("_per_km2", "_log1p")
        frame[log_col] = np.log1p(pd.to_numeric(frame[source_col], errors="coerce").fillna(0))
        frame[z_col] = _standardize(frame[log_col], valid_mask)

    output_dir.mkdir(parents=True, exist_ok=True)
    frame_path = output_dir / "grid_100m_urban_factors.csv"
    frame.to_csv(frame_path, index=False)
    comparison_path = output_dir / "urban_factor_comparison_to_provided.csv"
    if provided_analysis_csv and provided_analysis_csv.exists():
        provided = pd.read_csv(provided_analysis_csv)
        compare_cols = [
            *SURFACE_Z.values(),
            *POI_DENSITY_SPECS.values(),
            *[col.replace("_per_km2", "_log1p") for col in FUNCTION_Z],
            *FUNCTION_Z.values(),
        ]
        rows = []
        merged = frame[["cell_id", *[c for c in compare_cols if c in frame.columns]]].merge(
            provided[["cell_id", *[c for c in compare_cols if c in provided.columns]]],
            on="cell_id",
            suffixes=("_recomputed", "_provided"),
            how="inner",
            validate="one_to_one",
        )
        for col in compare_cols:
            left = f"{col}_recomputed"
            right = f"{col}_provided"
            if left not in merged.columns or right not in merged.columns:
                continue
            diff = pd.to_numeric(merged[left], errors="coerce") - pd.to_numeric(merged[right], errors="coerce")
            rows.append(
                {
                    "column": col,
                    "n_compared": int(diff.notna().sum()),
                    "max_abs_diff": float(diff.abs().max()) if diff.notna().any() else np.nan,
                    "mean_abs_diff": float(diff.abs().mean()) if diff.notna().any() else np.nan,
                }
            )
        pd.DataFrame(rows).to_csv(comparison_path, index=False)
    else:
        pd.DataFrame().to_csv(comparison_path, index=False)
    return frame_path, comparison_path
