from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
import pandas as pd


_GRID_SIZE_PATTERN = re.compile(r"(?<!\d)(\d{2,4})m(?!\d)", re.IGNORECASE)


def infer_expected_grid_size_m(path_like: Path | str) -> int | None:
    match = _GRID_SIZE_PATTERN.search(str(path_like))
    if not match:
        return None
    try:
        return int(match.group(1))
    except Exception:
        return None


def _infer_metric_crs(gdf, expected_cell_size_m: float) -> object:
    if not expected_cell_size_m or expected_cell_size_m <= 0:
        return "EPSG:3857"
    try:
        lonlat = gdf.to_crs("EPSG:4326")
        points = lonlat.geometry.representative_point()
        lon = float(pd.to_numeric(points.x, errors="coerce").dropna().median())
        lat = float(pd.to_numeric(points.y, errors="coerce").dropna().median())
        if np.isfinite(lon) and np.isfinite(lat):
            zone = int(math.floor((lon + 180.0) / 6.0) + 1)
            zone = max(1, min(60, zone))
            return f"EPSG:{32600 + zone if lat >= 0 else 32700 + zone}"
    except Exception:
        pass
    try:
        utm_crs = gdf.estimate_utm_crs()
    except Exception:
        utm_crs = None
    return utm_crs or "EPSG:3857"


def validate_square_grid_frame(
    gdf,
    *,
    expected_cell_size_m: int | float,
    source_name: str,
    min_full_cells: int = 5,
    full_cell_area_ratio: float = 0.97,
    size_tolerance_ratio: float = 0.03,
) -> dict[str, object]:
    if gdf is None or gdf.empty:
        raise ValueError(f"Cannot validate empty grid frame: {source_name}")
    if gdf.crs is None:
        raise ValueError(f"Grid frame has no CRS: {source_name}")

    expected = float(expected_cell_size_m)
    if expected <= 0:
        raise ValueError(f"expected_cell_size_m must be > 0 for {source_name}")

    geom_types = set(gdf.geometry.geom_type.astype(str))
    if not geom_types.issubset({"Polygon", "MultiPolygon"}):
        raise ValueError(f"Grid validation requires polygon geometries, got {sorted(geom_types)} for {source_name}")

    metric_crs = _infer_metric_crs(gdf, expected)
    projected = gdf.to_crs(metric_crs)
    bounds = projected.geometry.bounds
    widths = (bounds["maxx"] - bounds["minx"]).to_numpy(dtype=float)
    heights = (bounds["maxy"] - bounds["miny"]).to_numpy(dtype=float)
    areas = projected.geometry.area.to_numpy(dtype=float)

    expected_area = expected * expected
    full_mask = np.isfinite(areas) & (areas >= expected_area * float(full_cell_area_ratio))
    n_full = int(np.count_nonzero(full_mask))
    if n_full < int(min_full_cells):
        raise ValueError(
            f"{source_name} does not contain enough full square cells to validate a {int(expected)} m grid "
            f"(found {n_full}, need at least {min_full_cells})."
        )

    full_widths = widths[full_mask]
    full_heights = heights[full_mask]
    tol = expected * float(size_tolerance_ratio)
    width_ok = np.all(np.abs(full_widths - expected) <= tol)
    height_ok = np.all(np.abs(full_heights - expected) <= tol)
    if not width_ok or not height_ok:
        raise ValueError(
            f"{source_name} is not consistent with a true {int(expected)} m square grid in {metric_crs}. "
            f"Full-cell width range: {float(np.nanmin(full_widths)):.3f}-{float(np.nanmax(full_widths)):.3f} m; "
            f"height range: {float(np.nanmin(full_heights)):.3f}-{float(np.nanmax(full_heights)):.3f} m."
        )

    return {
        "metric_crs": str(metric_crs),
        "expected_cell_size_m": expected,
        "n_cells": int(len(projected)),
        "n_full_cells": n_full,
        "full_width_range_m": (float(np.nanmin(full_widths)), float(np.nanmax(full_widths))),
        "full_height_range_m": (float(np.nanmin(full_heights)), float(np.nanmax(full_heights))),
        "full_area_range_m2": (float(np.nanmin(areas[full_mask])), float(np.nanmax(areas[full_mask]))),
    }


def validate_metric_grid(grid_gpkg: Path, expected_cell_size_m: int = 100) -> None:
    import geopandas as gpd

    gdf = gpd.read_file(grid_gpkg)
    validate_square_grid_frame(
        gdf,
        expected_cell_size_m=expected_cell_size_m,
        source_name=str(grid_gpkg),
    )
