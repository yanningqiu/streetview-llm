from __future__ import annotations

from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
import requests


BAG_COLLECTION_URL = "https://api.pdok.nl/kadaster/bag/ogc/v2/collections/verblijfsobject/items"

SELECTED_USAGE_ORDER = (
    "woonfunctie",
    "winkelfunctie",
    "kantoorfunctie",
    "logiesfunctie",
    "bijeenkomstfunctie",
    "onderwijsfunctie",
    "gezondheidszorgfunctie",
    "sportfunctie",
    "industriefunctie",
    "overige gebruiksfunctie",
    "celfunctie",
)


def _split_usage_values(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        items = list(value)
    else:
        text = str(value).strip()
        if not text:
            return []
        items = [part.strip() for part in text.replace(";", ",").split(",")]
    return [str(item).strip().lower() for item in items if str(item).strip()]


def _read_grid(path: Path):
    try:
        import geopandas as gpd
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("geopandas is required for BAG acquisition.") from exc
    if not path.exists():
        raise FileNotFoundError(f"Grid file not found: {path}")
    grid = gpd.read_file(path)
    if grid.empty:
        raise ValueError(f"Grid file is empty: {path}")
    if grid.crs is None:
        grid = grid.set_crs("EPSG:4326")
    return grid


def _collect_features(*, bbox: tuple[float, float, float, float], limit: int) -> list[dict[str, object]]:
    params = {"bbox": ",".join(f"{value:.8f}" for value in bbox), "limit": str(int(limit)), "f": "json"}
    session = requests.Session()
    session.headers.update({"User-Agent": "streetview-waste-repro/1.0"})
    next_url: str | None = BAG_COLLECTION_URL
    next_params: dict[str, str] | None = params
    features: list[dict[str, object]] = []
    while next_url:
        response = session.get(next_url, params=next_params, timeout=60)
        response.raise_for_status()
        payload = response.json()
        features.extend(payload.get("features", []))
        next_url = None
        next_params = None
        for link in payload.get("links", []):
            if str(link.get("rel")) == "next" and link.get("href"):
                next_url = str(link["href"])
                break
    return features


def _features_to_gdf(features: list[dict[str, object]]):
    try:
        import geopandas as gpd
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("geopandas is required for BAG acquisition.") from exc
    if not features:
        return gpd.GeoDataFrame(columns=["geometry"], geometry="geometry", crs="EPSG:4326")
    gdf = gpd.GeoDataFrame.from_features(features, crs="EPSG:4326")
    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:4326")
    return gdf


def _usage_indicator_columns(frame: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    df = frame.copy()
    usage_lists = df["gebruiksdoel"].map(_split_usage_values) if "gebruiksdoel" in df.columns else pd.Series([[]] * len(df))
    usage_values = sorted({value for values in usage_lists for value in values})
    ordered_usage = [value for value in SELECTED_USAGE_ORDER if value in usage_values]
    remainder = [value for value in usage_values if value not in ordered_usage]
    usage_cols: list[str] = []
    for usage in [*ordered_usage, *remainder]:
        safe = usage.replace(" ", "_").replace("/", "_").replace("-", "_").replace(".", "_")
        col = f"has_{safe}"
        df[col] = usage_lists.map(lambda values, usage=usage: int(usage in values))
        usage_cols.append(col)
    df["usage_count"] = usage_lists.map(len).astype(int)
    df["has_any_usage"] = usage_lists.map(lambda values: int(bool(values))).astype(int)
    return df, usage_cols


def _usage_summary(frame: pd.DataFrame, usage_cols: Iterable[str]) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    area = pd.to_numeric(frame.get("oppervlakte"), errors="coerce").fillna(0.0)
    for col in usage_cols:
        mask = frame[col].astype(bool)
        usage = col.removeprefix("has_")
        rows.append(
            {
                "usage": usage,
                "object_count": int(mask.sum()),
                "share_of_objects": float(mask.mean()) if len(frame) else np.nan,
                "sum_oppervlakte_m2": float(area.loc[mask].sum()),
                "mean_oppervlakte_m2": float(area.loc[mask].mean()) if bool(mask.any()) else np.nan,
            }
        )
    return pd.DataFrame(rows).sort_values(["object_count", "usage"], ascending=[False, True]).reset_index(drop=True)


def _grid_aggregate(bag_gdf, grid_gdf, usage_cols: list[str]) -> pd.DataFrame:
    bag = bag_gdf.to_crs(grid_gdf.crs)
    id_col = "identificatie" if "identificatie" in bag.columns else bag.index.name or "index"
    if id_col == "index":
        bag = bag.reset_index()
    joined = bag[["geometry", id_col, "oppervlakte", *usage_cols]]
    joined = joined.sjoin(grid_gdf[["cell_id", "geometry"]], how="inner", predicate="within")
    if joined.empty:
        out = pd.DataFrame({"cell_id": grid_gdf["cell_id"].astype(str)})
        out["bag_vbo_count_total"] = 0
        out["bag_vbo_oppervlakte_total_m2"] = 0.0
    else:
        area = pd.to_numeric(joined["oppervlakte"], errors="coerce").fillna(0.0)
        out = (
            joined.assign(oppervlakte_num=area)
            .groupby("cell_id", dropna=False)
            .agg(
                bag_vbo_count_total=(id_col, "count"),
                bag_vbo_oppervlakte_total_m2=("oppervlakte_num", "sum"),
            )
            .reset_index()
        )
        for usage_col in usage_cols:
            usage_name = usage_col.removeprefix("has_")
            counts = joined.groupby("cell_id", dropna=False)[usage_col].sum().rename(f"bag_vbo_count_{usage_name}").reset_index()
            out = out.merge(counts, on="cell_id", how="left")
            area_counts = (
                joined.loc[joined[usage_col].astype(bool)]
                .assign(oppervlakte_num=area.loc[joined[usage_col].astype(bool)])
                .groupby("cell_id", dropna=False)["oppervlakte_num"]
                .sum()
                .rename(f"bag_vbo_oppervlakte_{usage_name}_m2")
                .reset_index()
            )
            out = out.merge(area_counts, on="cell_id", how="left")
        out = pd.DataFrame({"cell_id": grid_gdf["cell_id"].astype(str)}).merge(out, on="cell_id", how="left")

    for col in out.columns:
        if col == "cell_id":
            continue
        out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0.0)
    area = grid_gdf[["cell_id", "geometry"]].to_crs("EPSG:28992").copy()
    area["cell_area_km2"] = area.geometry.area / 1_000_000.0
    out = out.merge(area[["cell_id", "cell_area_km2"]], on="cell_id", how="left")
    for col in list(out.columns):
        if col.startswith("bag_vbo_count_"):
            density_col = col.replace("bag_vbo_count_", "bag_vbo_density_") + "_per_km2"
            out[density_col] = np.divide(
                out[col].to_numpy(dtype=float),
                out["cell_area_km2"].to_numpy(dtype=float),
                out=np.zeros(len(out), dtype=float),
                where=out["cell_area_km2"].to_numpy(dtype=float) > 0,
            )
    return out


def _write_summary(path: Path, *, grid_gpkg: Path, bbox: tuple[float, float, float, float], bag_count: int, usage_summary: pd.DataFrame) -> None:
    lines = [
        "# BAG Verblijfsobject Acquisition",
        "",
        f"- Source API: `{BAG_COLLECTION_URL}`",
        f"- Grid: `{grid_gpkg}`",
        f"- Query bbox (EPSG:4326): `{bbox[0]:.6f}, {bbox[1]:.6f}, {bbox[2]:.6f}, {bbox[3]:.6f}`",
        f"- Downloaded verblijfsobjecten: `{bag_count:,}`",
        "",
        "## Top Usage Categories",
        "",
    ]
    for row in usage_summary.head(10).itertuples(index=False):
        lines.append(f"- `{row.usage}`: {row.object_count:,} objects ({row.share_of_objects:.1%})")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def fetch_bag_verblijfsobject(*, grid_gpkg: Path, output_dir: Path, limit: int = 1000) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    grid = _read_grid(grid_gpkg)
    bbox = tuple(float(value) for value in grid.to_crs("EPSG:4326").total_bounds)
    grid_union = grid.to_crs("EPSG:4326").geometry.union_all()
    features = _collect_features(bbox=bbox, limit=limit)
    if not features:
        raise RuntimeError("No BAG verblijfsobject features were returned for the study-area bbox.")

    bag = _features_to_gdf(features).to_crs("EPSG:4326")
    bag = bag.loc[bag.geometry.notna() & (~bag.geometry.is_empty)].copy()
    bag = bag.loc[bag.geometry.within(grid_union) | bag.geometry.intersects(grid_union)].copy()
    bag, usage_cols = _usage_indicator_columns(bag)

    bag.to_file(output_dir / "bag_verblijfsobject_centrum.geojson", driver="GeoJSON")
    bag.to_file(output_dir / "bag_verblijfsobject_centrum.gpkg", layer="verblijfsobject", driver="GPKG")
    bag.drop(columns="geometry").to_csv(output_dir / "bag_verblijfsobject_centrum.csv", index=False)

    usage_summary = _usage_summary(bag.drop(columns="geometry"), usage_cols)
    usage_summary.to_csv(output_dir / "bag_verblijfsobject_usage_summary.csv", index=False)
    grid_summary = _grid_aggregate(bag, grid, usage_cols)
    grid_summary.to_csv(output_dir / "bag_verblijfsobject_grid100m_summary.csv", index=False)
    _write_summary(
        output_dir / "bag_verblijfsobject_exploration.md",
        grid_gpkg=grid_gpkg,
        bbox=bbox,
        bag_count=len(bag),
        usage_summary=usage_summary,
    )
