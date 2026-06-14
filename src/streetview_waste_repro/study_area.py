from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class StudyAreaProducts:
    boundary_gpkg: Path
    boundary_geojson: Path
    drive_graphml: Path | None = None
    all_graphml: Path | None = None


def _read_grid(grid_gpkg: Path):
    try:
        import geopandas as gpd
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("geopandas is required for study-area boundary creation.") from exc

    if not grid_gpkg.exists():
        raise FileNotFoundError(f"100m grid not found: {grid_gpkg}")
    grid = gpd.read_file(grid_gpkg)
    if grid.empty:
        raise ValueError(f"100m grid is empty: {grid_gpkg}")
    if grid.crs is None:
        grid = grid.set_crs("EPSG:4326")
    return grid


def _write_vector(frame, path: Path, *, driver: str, layer: str | None = None) -> None:
    kwargs = {"driver": driver}
    if layer is not None:
        kwargs["layer"] = layer
    with tempfile.TemporaryDirectory(prefix="streetview_waste_repro_") as tmpdir:
        tmp_path = Path(tmpdir) / path.name
        frame.to_file(tmp_path, **kwargs)
        if path.exists():
            path.unlink()
        shutil.copy2(tmp_path, path)


def create_boundary_from_grid(*, grid_gpkg: Path, output_dir: Path) -> StudyAreaProducts:
    try:
        import geopandas as gpd
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("geopandas is required for study-area boundary creation.") from exc

    output_dir.mkdir(parents=True, exist_ok=True)
    grid = _read_grid(grid_gpkg)
    geometry = grid.to_crs("EPSG:4326").geometry.union_all()
    boundary = gpd.GeoDataFrame(
        [{"name": "amsterdam_centrum_grid_extent", "source": str(grid_gpkg)}],
        geometry=[geometry],
        crs="EPSG:4326",
    )
    gpkg = output_dir / "amsterdam_centrum_boundary.gpkg"
    geojson = output_dir / "amsterdam_centrum_boundary.geojson"
    _write_vector(boundary, gpkg, layer="boundary", driver="GPKG")
    _write_vector(boundary, geojson, driver="GeoJSON")
    return StudyAreaProducts(boundary_gpkg=gpkg, boundary_geojson=geojson)


def download_osm_road_networks(
    *,
    boundary_gpkg: Path,
    output_dir: Path,
    simplify: bool = True,
) -> StudyAreaProducts:
    try:
        import geopandas as gpd
        import osmnx as ox
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("geopandas and osmnx are required for road-network download.") from exc

    boundary = gpd.read_file(boundary_gpkg).to_crs("EPSG:4326")
    if boundary.empty:
        raise ValueError(f"Boundary is empty: {boundary_gpkg}")
    polygon = boundary.geometry.union_all()
    output_dir.mkdir(parents=True, exist_ok=True)

    drive_graphml = output_dir / "amsterdam_centrum_drive.graphml"
    all_graphml = output_dir / "amsterdam_centrum_all.graphml"
    if not drive_graphml.exists():
        drive = ox.graph_from_polygon(polygon, network_type="drive", simplify=simplify)
        ox.save_graphml(drive, filepath=drive_graphml)
    if not all_graphml.exists():
        all_roads = ox.graph_from_polygon(polygon, network_type="all", simplify=simplify)
        ox.save_graphml(all_roads, filepath=all_graphml)
    return StudyAreaProducts(
        boundary_gpkg=boundary_gpkg,
        boundary_geojson=boundary_gpkg.with_suffix(".geojson"),
        drive_graphml=drive_graphml,
        all_graphml=all_graphml,
    )
