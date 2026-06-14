from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import requests


OVERPASS_API = "https://overpass-api.de/api/interpreter"

OSM_LAYERS = {
    "poi_amenity": 'node["amenity"];way["amenity"];relation["amenity"];',
    "poi_shop": 'node["shop"];way["shop"];relation["shop"];',
    "poi_tourism": 'node["tourism"];way["tourism"];relation["tourism"];',
    "poi_leisure": 'node["leisure"];way["leisure"];relation["leisure"];',
    "landuse": 'way["landuse"];relation["landuse"];',
    "green_water_natural": 'node["natural"];way["natural"];relation["natural"];',
    "waterway": 'way["waterway"];relation["waterway"];',
    "building": 'way["building"];relation["building"];',
    "road": 'way["highway"];',
}


def _load_bbox(grid_gpkg: Path) -> tuple[float, float, float, float]:
    try:
        import geopandas as gpd
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("geopandas is required to derive the OSM query bbox.") from exc
    grid = gpd.read_file(grid_gpkg)
    if grid.empty:
        raise ValueError(f"Grid is empty: {grid_gpkg}")
    minx, miny, maxx, maxy = grid.to_crs("EPSG:4326").total_bounds
    return float(minx), float(miny), float(maxx), float(maxy)


def _json_dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _layer_query(selectors: str, bbox: tuple[float, float, float, float], timeout_seconds: int) -> str:
    min_lon, min_lat, max_lon, max_lat = bbox
    south, west, north, east = min_lat, min_lon, max_lat, max_lon
    selector_lines = "\n".join(
        f"  {selector.rstrip(';')}({south},{west},{north},{east});" for selector in selectors.split(";") if selector.strip()
    )
    return f"""
[out:json][timeout:{int(timeout_seconds)}];
(
{selector_lines}
);
out tags center;
""".strip()


def _row_from_element(layer: str, element: dict[str, Any]) -> dict[str, Any]:
    tags = element.get("tags") or {}
    center = element.get("center") or {}
    return {
        "osm_layer": layer,
        "osm_type": element.get("type"),
        "osm_id": element.get("id"),
        "lat": element.get("lat", center.get("lat")),
        "lon": element.get("lon", center.get("lon")),
        "name": tags.get("name"),
        "amenity": tags.get("amenity"),
        "shop": tags.get("shop"),
        "tourism": tags.get("tourism"),
        "leisure": tags.get("leisure"),
        "landuse": tags.get("landuse"),
        "natural": tags.get("natural"),
        "waterway": tags.get("waterway"),
        "highway": tags.get("highway"),
        "building": tags.get("building"),
    }


def fetch_osm_layers(
    *,
    grid_gpkg: Path,
    output_dir: Path,
    timeout_seconds: int = 120,
    max_elements_per_layer: int | None = None,
) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    bbox = _load_bbox(grid_gpkg)
    session = requests.Session()
    session.headers.update({"User-Agent": "streetview-waste-repro/1.0"})

    rows: list[dict[str, Any]] = []
    status_rows: list[dict[str, Any]] = []
    for layer, selectors in OSM_LAYERS.items():
        query = _layer_query(selectors, bbox, timeout_seconds)
        raw_path = output_dir / f"osm_overpass_{layer}.json"
        try:
            response = session.post(
                OVERPASS_API,
                data={"data": query},
                timeout=max(30, timeout_seconds + 10),
            )
            response.raise_for_status()
            payload = response.json()
            _json_dump(raw_path, payload)
            elements = payload.get("elements", [])
            if max_elements_per_layer is not None:
                elements = elements[: max(1, int(max_elements_per_layer))]
            status_rows.append({"layer": layer, "status": "ok", "n_elements": len(elements), "error": ""})
            rows.extend(_row_from_element(layer, element) for element in elements)
        except Exception as exc:
            text = getattr(locals().get("response", None), "text", "")[:500]
            _json_dump(raw_path, {"error": f"{type(exc).__name__}: {exc}", "response_text": text})
            status_rows.append({"layer": layer, "status": "error", "n_elements": 0, "error": f"{type(exc).__name__}: {exc}"})
            print(f"[WARN] OSM layer '{layer}' failed: {type(exc).__name__}: {exc}")

    status_path = output_dir / "osm_overpass_status.csv"
    pd.DataFrame(status_rows).to_csv(status_path, index=False)
    if not rows:
        raise RuntimeError(f"No OSM features were downloaded; see {status_path}")

    csv_path = output_dir / "osm_overpass_features.csv"
    frame = pd.DataFrame(rows)
    frame.to_csv(csv_path, index=False)

    try:
        import geopandas as gpd
    except ImportError:
        return csv_path, status_path

    point_frame = frame.dropna(subset=["lon", "lat"]).copy()
    point_frame["lon"] = pd.to_numeric(point_frame["lon"], errors="coerce")
    point_frame["lat"] = pd.to_numeric(point_frame["lat"], errors="coerce")
    point_frame = point_frame.dropna(subset=["lon", "lat"])
    if not point_frame.empty:
        gdf = gpd.GeoDataFrame(
            point_frame,
            geometry=gpd.points_from_xy(point_frame["lon"], point_frame["lat"]),
            crs="EPSG:4326",
        )
        gdf.to_file(output_dir / "osm_overpass_features.gpkg", layer="features", driver="GPKG")
    return csv_path, status_path
