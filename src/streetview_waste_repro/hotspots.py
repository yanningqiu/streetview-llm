from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


CATEGORIES = ["cardboard", "garbage_bag", "litter", "bulk_waste", "other"]


def _ensure_deps() -> None:
    try:
        import geopandas  # noqa: F401
        from esda.getisord import G_Local  # noqa: F401
        from libpysal.weights import KNN  # noqa: F401
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("geopandas, libpysal, and esda are required for hotspot analysis.") from exc


def _value_column(category: str, value_mode: str) -> str:
    if value_mode == "presence":
        return f"{category}_presence"
    if value_mode == "rate":
        return f"{category}_rate"
    return f"{category}_count" if category == "total" else category


def _classify(z: np.ndarray, p: np.ndarray, alpha: float) -> np.ndarray:
    labels = np.full(z.shape, "not_significant", dtype=object)
    significant = p <= alpha
    labels[significant & (z > 0)] = "hotspot"
    labels[significant & (z < 0)] = "coldspot"
    return labels


def compute_grid_hotspots(
    *,
    analysis_frame_csv: Path,
    grid_gpkg: Path,
    output_dir: Path,
    value_mode: str = "presence",
    k: int = 8,
    permutations: int = 199,
    alpha: float = 0.05,
    seed: int = 42,
) -> Path:
    _ensure_deps()
    import geopandas as gpd
    from esda.getisord import G_Local
    from libpysal.weights import KNN

    analysis = pd.read_csv(analysis_frame_csv)
    grid = gpd.read_file(grid_gpkg)
    if "cell_id" not in grid.columns:
        raise ValueError(f"Grid must contain cell_id: {grid_gpkg}")
    gdf = grid[["cell_id", "geometry"]].merge(analysis, on="cell_id", how="left", validate="one_to_one")
    gdf = gdf.reset_index(drop=True)
    image_count = pd.to_numeric(gdf.get("image_count", 0), errors="coerce").fillna(0)
    no_data_mask = image_count.le(0).to_numpy()
    excluded = (
        gdf["excluded_low_sample"].astype(str).str.lower().isin({"true", "1", "yes"}).to_numpy()
        if "excluded_low_sample" in gdf.columns
        else np.zeros(len(gdf), dtype=bool)
    )
    valid_mask = (~no_data_mask) & (~excluded)
    valid = gdf.loc[valid_mask].copy()
    if len(valid) < max(2, int(k) + 1):
        raise ValueError(f"Too few valid cells for KNN Gi*: {len(valid)} valid cells, k={k}.")

    centroids = valid.to_crs(valid.estimate_utm_crs() or "EPSG:32631").geometry.centroid
    coords = np.column_stack([centroids.x.to_numpy(), centroids.y.to_numpy()])
    weights = KNN.from_array(coords, k=max(1, int(k)))
    weights.transform = "r"
    categories = ["total", *CATEGORIES]
    output_dir.mkdir(parents=True, exist_ok=True)
    summary_rows: list[dict[str, object]] = []

    for category in categories:
        value_col = _value_column(category, value_mode)
        if value_col not in gdf.columns:
            raise ValueError(f"Missing hotspot value column `{value_col}` in {analysis_frame_csv}")
        out = gdf.copy()
        values = pd.to_numeric(out[value_col], errors="coerce").fillna(0.0).to_numpy(dtype=float)
        gi = G_Local(
            values[valid_mask],
            weights,
            transform="r",
            star=True,
            permutations=max(0, int(permutations)),
            n_jobs=1,
            seed=int(seed),
        )
        p_values = getattr(gi, "p_sim", None)
        if p_values is None:
            p_values = getattr(gi, "p_norm", None)
        if p_values is None:
            raise RuntimeError("Could not resolve Gi* p-values from esda.getisord.G_Local.")

        out["gi_value"] = values
        out["gi_z"] = np.nan
        out["gi_p"] = np.nan
        out["gi_category"] = np.where(no_data_mask, "no_data", "insufficient_data")
        out.loc[valid_mask, "gi_z"] = gi.Zs
        out.loc[valid_mask, "gi_p"] = p_values
        out.loc[valid_mask, "gi_category"] = _classify(np.asarray(gi.Zs), np.asarray(p_values), float(alpha))

        metric = out.to_crs(out.estimate_utm_crs() or "EPSG:32631")
        cent_wgs = metric.geometry.centroid.to_crs("EPSG:4326")
        out_wgs = out.to_crs("EPSG:4326")
        out_wgs["longitude"] = cent_wgs.x
        out_wgs["latitude"] = cent_wgs.y

        value_dir = output_dir / f"{category}_{value_mode}"
        value_dir.mkdir(parents=True, exist_ok=True)
        keep_cols = [
            "cell_id",
            "image_count",
            "total_count",
            "total_rate",
            "total_presence",
            f"{category}_count" if category != "total" else "total_count",
            f"{category}_rate" if category != "total" else "total_rate",
            f"{category}_presence" if category != "total" else "total_presence",
            "excluded_low_sample",
            "gi_value",
            "gi_z",
            "gi_p",
            "gi_category",
            "longitude",
            "latitude",
            "geometry",
        ]
        keep_cols = list(dict.fromkeys(col for col in keep_cols if col in out_wgs.columns))
        out_wgs = out_wgs[keep_cols].copy()
        out_wgs.drop(columns=["geometry"]).to_csv(value_dir / "hotspot_results.csv", index=False)
        gpkg_path = value_dir / "hotspot_results.gpkg"
        try:
            if gpkg_path.exists():
                gpkg_path.unlink()
            out_wgs.to_file(gpkg_path, driver="GPKG")
        except Exception as exc:
            (value_dir / "hotspot_gpkg_warning.txt").write_text(
                f"GeoPackage export failed; CSV output is complete. {type(exc).__name__}: {exc}\n",
                encoding="utf-8",
            )
        counts = out_wgs["gi_category"].value_counts().rename_axis("category").reset_index(name="count")
        counts.to_csv(value_dir / "hotspot_summary.csv", index=False)
        for row in counts.itertuples(index=False):
            summary_rows.append(
                {
                    "waste_category": category,
                    "value_mode": value_mode,
                    "gi_category": row.category,
                    "count": int(row.count),
                }
            )

    combined = pd.DataFrame(summary_rows)
    combined_path = output_dir / f"hotspot_summary_{value_mode}.csv"
    combined.to_csv(combined_path, index=False)
    return combined_path
