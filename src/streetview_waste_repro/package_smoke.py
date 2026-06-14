from __future__ import annotations

import argparse
import base64
import csv
import json
import math
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Sequence
from urllib.parse import urlparse

import numpy as np
import pandas as pd
import requests
from PIL import Image


AMSTERDAM_PANORAMA_API = "https://api.data.amsterdam.nl/panorama/panoramas/"
OVERPASS_API = "https://overpass-api.de/api/interpreter"
DEFAULT_CENTER_LAT = 52.373
DEFAULT_CENTER_LON = 4.896


@dataclass(frozen=True)
class SmokePaths:
    package_root: Path
    output_dir: Path
    prompt_dir: Path
    grid_gpkg: Path

    @property
    def osm_dir(self) -> Path:
        return self.output_dir / "osm"

    @property
    def metadata_dir(self) -> Path:
        return self.output_dir / "metadata"

    @property
    def images_dir(self) -> Path:
        return self.output_dir / "images"

    @property
    def crops_dir(self) -> Path:
        return self.output_dir / "crops"

    @property
    def detections_dir(self) -> Path:
        return self.output_dir / "detections"


def find_package_root(start: Path) -> Path:
    for parent in [start.resolve(), *start.resolve().parents]:
        if (parent / "prompts/final").is_dir() and (parent / "data/provided").is_dir():
            return parent
    raise RuntimeError(f"Could not locate reproducibility_package from {start}")


def _json_dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_env_file(path: Path | None) -> bool:
    if path is None or not path.exists():
        return False
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
    return True


def default_env_file(package_root: Path) -> Path | None:
    for candidate in (
        package_root / ".env",
        package_root / "configs/api_keys.env",
        package_root.parent / "configs/api_keys.env",
        package_root.parent / ".env",
    ):
        if candidate.exists():
            return candidate
    return None


def _flatten_record(prefix: str, obj: Any, out: dict[str, Any]) -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            new_key = f"{prefix}.{key}" if prefix else str(key)
            if new_key in {"geometry", "_links"}:
                out[new_key] = value
            else:
                _flatten_record(new_key, value, out)
    elif isinstance(obj, (list, tuple)):
        if all(not isinstance(x, (dict, list, tuple)) for x in obj):
            out[prefix] = ";".join("" if x is None else str(x) for x in obj)
        else:
            out[prefix] = json.dumps(list(obj), ensure_ascii=False)
    else:
        out[prefix] = obj


def _flatten_links(links: Any) -> dict[str, Any]:
    if not isinstance(links, dict):
        return {}
    flat: dict[str, Any] = {}
    for rel, obj in links.items():
        if isinstance(obj, dict) and "href" in obj:
            flat[f"link_{rel}"] = obj["href"]
        else:
            flat[f"link_{rel}"] = obj
    return flat


def normalize_panorama(item: dict[str, Any]) -> dict[str, Any]:
    raw: dict[str, Any] = {}
    _flatten_record("", item, raw)
    geometry = raw.pop("geometry", None)
    if isinstance(geometry, dict):
        coords = geometry.get("coordinates")
        if isinstance(coords, (list, tuple)) and len(coords) >= 2:
            raw["lon"] = coords[0]
            raw["lat"] = coords[1]
            if len(coords) >= 3:
                raw["elevation"] = coords[2]
    links = raw.pop("_links", None)
    raw.update(_flatten_links(links))
    pano_id = raw.get("pano_id") or raw.get("id") or raw.get("identifier")
    if pano_id is not None:
        raw["pano_id"] = pano_id
    if "heading" not in raw:
        for alternate in ("yaw", "camera.heading"):
            if alternate in raw:
                raw["heading"] = raw[alternate]
                break
    if "pitch" not in raw:
        raw["pitch"] = 0.0
    if "filename" not in raw and raw.get("pano_id"):
        raw["filename"] = str(raw["pano_id"]).split("_", 1)[-1]
    return raw


def package_grid_bbox(grid_gpkg: Path) -> tuple[float, float, float, float]:
    try:
        import geopandas as gpd
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("geopandas is required to read the packaged 100m grid.") from exc

    gdf = gpd.read_file(grid_gpkg)
    if gdf.empty:
        raise ValueError(f"Packaged grid is empty: {grid_gpkg}")
    minx, miny, maxx, maxy = gdf.to_crs("EPSG:4326").total_bounds
    return float(minx), float(miny), float(maxx), float(maxy)


def bbox_center(bbox: tuple[float, float, float, float]) -> tuple[float, float]:
    min_lon, min_lat, max_lon, max_lat = bbox
    return (min_lat + max_lat) / 2.0, (min_lon + max_lon) / 2.0


def fetch_osm_smoke(
    *,
    bbox: tuple[float, float, float, float],
    output_dir: Path,
    timeout_seconds: int,
) -> Path:
    min_lon, min_lat, max_lon, max_lat = bbox
    south, west, north, east = min_lat, min_lon, max_lat, max_lon
    output_dir.mkdir(parents=True, exist_ok=True)
    layers = {
        "amenity": 'node["amenity"];way["amenity"];',
        "shop": 'node["shop"];way["shop"];',
        "tourism": 'node["tourism"];way["tourism"];',
        "leisure": 'node["leisure"];way["leisure"];',
        "landuse": 'way["landuse"];relation["landuse"];',
        "natural": 'node["natural"];way["natural"];relation["natural"];',
        "waterway": 'way["waterway"];relation["waterway"];',
        "highway": 'way["highway"];',
        "building": 'way["building"];',
    }

    rows: list[dict[str, Any]] = []
    status_rows: list[dict[str, Any]] = []
    session = requests.Session()
    session.headers.update({"User-Agent": "streetview-waste-repro-smoke/1.0"})
    for layer, selectors in layers.items():
        layer_query = "\n".join(
            f"      {selector.rstrip(';')}({south},{west},{north},{east});" for selector in selectors.split(";") if selector
        )
        query = f"""
        [out:json][timeout:{timeout_seconds}];
        (
{layer_query}
        );
        out tags center 150;
        """
        raw_path = output_dir / f"osm_overpass_smoke_{layer}.json"
        try:
            response = session.post(OVERPASS_API, data={"data": query}, timeout=max(30, timeout_seconds + 10))
            response.raise_for_status()
            payload = response.json()
            _json_dump(raw_path, payload)
            elements = payload.get("elements", [])[:150]
            status_rows.append({"layer": layer, "status": "ok", "n_elements": len(elements), "error": ""})
        except Exception as exc:
            text = ""
            if "response" in locals():
                text = getattr(response, "text", "")[:500]
            _json_dump(raw_path, {"error": f"{type(exc).__name__}: {exc}", "response_text": text})
            status_rows.append({"layer": layer, "status": "error", "n_elements": 0, "error": f"{type(exc).__name__}: {exc}"})
            print(f"[WARN] OSM layer '{layer}' failed: {type(exc).__name__}: {exc}")
            continue

        for element in elements:
            tags = element.get("tags") or {}
            center = element.get("center") or {}
            rows.append(
                {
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
            )
    pd.DataFrame(status_rows).to_csv(output_dir / "osm_overpass_smoke_status.csv", index=False)
    if not rows:
        raise RuntimeError(f"All Overpass smoke layers failed; see {output_dir / 'osm_overpass_smoke_status.csv'}")
    csv_path = output_dir / "osm_overpass_smoke_features.csv"
    pd.DataFrame(rows).to_csv(csv_path, index=False)
    return csv_path


def _metadata_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/hal+json",
        "User-Agent": "streetview-waste-repro-smoke/1.0",
    }
    api_key = _env_value("AMS_API_KEY")
    if api_key:
        headers["X-Api-Key"] = api_key
    return headers


def fetch_metadata_smoke(
    *,
    bbox: tuple[float, float, float, float],
    output_dir: Path,
    target_panoramas: int,
    page_size: int,
    timeout_seconds: int,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    lat, lon = bbox_center(bbox)
    min_lon, min_lat, max_lon, max_lat = bbox
    params = {
        "page_size": max(target_panoramas, page_size),
        "lat": lat,
        "lon": lon,
        "bbox": f"{min_lon:.8f},{min_lat:.8f},{max_lon:.8f},{max_lat:.8f}",
        "sort": "distance",
    }
    response = requests.get(
        AMSTERDAM_PANORAMA_API,
        params=params,
        headers=_metadata_headers(),
        timeout=timeout_seconds,
    )
    response.raise_for_status()
    payload = response.json()
    _json_dump(output_dir / "panorama_metadata_smoke_raw.json", payload)

    items = payload.get("_embedded", {}).get("panoramas") or []
    records = [normalize_panorama(item) for item in items]
    frame = pd.DataFrame(records)
    if frame.empty:
        raise ValueError("Amsterdam panorama API returned no panoramas for the package-grid bbox.")
    for col in ("lat", "lon", "heading", "pitch"):
        if col in frame.columns:
            frame[col] = pd.to_numeric(frame[col], errors="coerce")
    if {"lat", "lon"}.issubset(frame.columns):
        frame = frame[
            frame["lat"].between(min_lat, max_lat, inclusive="both")
            & frame["lon"].between(min_lon, max_lon, inclusive="both")
        ].copy()
    link_col = choose_link_column(frame)
    if link_col is None:
        raise ValueError("Could not find an equirectangular image link in Amsterdam metadata response.")
    frame = frame.dropna(subset=[link_col]).drop_duplicates(subset=[link_col]).head(target_panoramas).copy()
    if len(frame) < target_panoramas:
        print(f"[WARN] Requested {target_panoramas} panoramas; API/bbox yielded {len(frame)} usable rows.")
    csv_path = output_dir / "panorama_metadata_smoke_filtered.csv"
    frame.to_csv(csv_path, index=False)
    return csv_path


def choose_link_column(frame: pd.DataFrame, preferred_size: str = "medium") -> str | None:
    hints = {
        "small": ["link_equirectangular_small", "link_equirectangular_medium", "link_equirectangular_full"],
        "medium": ["link_equirectangular_medium", "link_equirectangular_full", "link_equirectangular_small"],
        "full": ["link_equirectangular_full", "link_equirectangular_medium", "link_equirectangular_small"],
    }
    suffixes = {"small": "_2000.jpg", "medium": "_4000.jpg", "full": "_8000.jpg"}
    for col in hints.get(preferred_size, []):
        if col in frame.columns:
            return col
    suffix = suffixes.get(preferred_size, "_4000.jpg")
    suffix_re = re.compile(re.escape(suffix) + r"(?:[?#].*)?$", re.IGNORECASE)
    for col in frame.columns:
        if frame[col].astype(str).str.contains(suffix_re, na=False).any():
            return col
    return None


def _task_id_from_pano_id(pano_id: str) -> str:
    if "_pano" in pano_id:
        return pano_id.split("_pano", 1)[0]
    return pano_id.split("/", 1)[0]


def _local_image_path(url: str, images_dir: Path) -> Path:
    parsed = urlparse(url)
    parts = [part for part in parsed.path.split("/") if part]
    task_id = next((part for part in parts if re.match(r"^[A-Z]{3}\d{6,}-\d+$", part)), None)
    pano = next((part for part in parts if part.startswith("pano_")), None)
    fname = parts[-1] if parts else "panorama.jpg"
    if task_id and pano:
        return images_dir / task_id / f"{pano}_panorama_{fname}"
    digest = base64.urlsafe_b64encode(url.encode("utf-8"))[:16].decode("ascii")
    return images_dir / "misc" / f"{digest}_{fname}"


def download_images_smoke(
    *,
    metadata_csv: Path,
    images_dir: Path,
    timeout_seconds: int,
) -> Path:
    frame = pd.read_csv(metadata_csv, dtype=str)
    link_col = choose_link_column(frame)
    if link_col is None:
        raise ValueError(f"No equirectangular link column found in {metadata_csv}")
    images_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    session = requests.Session()
    session.headers.update({"User-Agent": "streetview-waste-repro-smoke/1.0"})
    for _, row in frame.iterrows():
        url = str(row[link_col])
        target = _local_image_path(url, images_dir)
        target.parent.mkdir(parents=True, exist_ok=True)
        status = "skipped_exists"
        error = ""
        http_status = 200 if target.exists() and target.stat().st_size > 0 else 0
        if not target.exists() or target.stat().st_size == 0:
            try:
                with session.get(url, stream=True, timeout=timeout_seconds) as response:
                    http_status = response.status_code
                    response.raise_for_status()
                    tmp = target.with_suffix(target.suffix + ".part")
                    with tmp.open("wb") as handle:
                        for chunk in response.iter_content(1 << 15):
                            if chunk:
                                handle.write(chunk)
                    tmp.replace(target)
                status = "ok"
            except Exception as exc:
                status = "error"
                error = f"{type(exc).__name__}: {exc}"
        rows.append(
            {
                "pano_id": row.get("pano_id", ""),
                "url": url,
                "status": status,
                "http_status": http_status,
                "file_path": str(target),
                "error": error,
            }
        )
    manifest_path = images_dir.parent / "image_download_manifest.csv"
    pd.DataFrame(rows).to_csv(manifest_path, index=False)
    return manifest_path


def _equirect_to_perspective(
    img_np: np.ndarray,
    *,
    yaw_deg: float,
    pitch_deg: float,
    hfov_deg: float,
    sample_size: int,
) -> np.ndarray:
    height, width = img_np.shape[:2]
    yaw = math.radians(yaw_deg)
    pitch = math.radians(pitch_deg)
    hfov = math.radians(hfov_deg)
    xs = np.linspace(-math.tan(hfov / 2), math.tan(hfov / 2), sample_size)
    ys = np.linspace(-math.tan(hfov / 2), math.tan(hfov / 2), sample_size)
    x_map, y_map = np.meshgrid(xs, -ys)
    z_map = np.ones_like(x_map)
    norm = np.sqrt(x_map**2 + y_map**2 + z_map**2)
    x = x_map / norm
    y = y_map / norm
    z = z_map / norm
    sin_pitch, cos_pitch = math.sin(pitch), math.cos(pitch)
    y2 = y * cos_pitch - z * sin_pitch
    z2 = y * sin_pitch + z * cos_pitch
    x2 = x
    sin_yaw, cos_yaw = math.sin(yaw), math.cos(yaw)
    x3 = x2 * cos_yaw + z2 * sin_yaw
    z3 = -x2 * sin_yaw + z2 * cos_yaw
    y3 = y2
    lon = np.arctan2(x3, z3)
    lat = np.arctan2(y3, np.sqrt(x3**2 + z3**2))
    u = (lon + math.pi) / (2 * math.pi) * (width - 1)
    v = (math.pi / 2 - lat) / math.pi * (height - 1)
    x0 = np.floor(u).astype(int)
    x1 = (x0 + 1) % width
    y0 = np.floor(v).astype(int)
    y1 = np.clip(y0 + 1, 0, height - 1)
    wx = u - x0
    wy = v - y0
    c00 = img_np[y0 % height, x0 % width]
    c10 = img_np[y0 % height, x1 % width]
    c01 = img_np[y1 % height, x0 % width]
    c11 = img_np[y1 % height, x1 % width]
    out = (
        (1 - wx)[..., None] * (1 - wy)[..., None] * c00
        + wx[..., None] * (1 - wy)[..., None] * c10
        + (1 - wx)[..., None] * wy[..., None] * c01
        + wx[..., None] * wy[..., None] * c11
    )
    return out.astype(np.uint8)


def crop_images_smoke(
    *,
    metadata_csv: Path,
    image_manifest: Path,
    crops_dir: Path,
    views: Sequence[str],
    out_size: int,
    sample_size: int,
) -> Path:
    metadata = pd.read_csv(metadata_csv, dtype=str)
    downloads = pd.read_csv(image_manifest, dtype=str)
    downloads = downloads[downloads["status"].isin(["ok", "skipped_exists"])].copy()
    image_by_pano = dict(zip(downloads["pano_id"].astype(str), downloads["file_path"].astype(str)))
    offsets = {"left90": -90.0, "right90": 90.0, "forward": 0.0, "back": 180.0}
    crop_rows: list[dict[str, Any]] = []
    crops_dir.mkdir(parents=True, exist_ok=True)

    for _, row in metadata.iterrows():
        pano_id = str(row.get("pano_id", ""))
        image_path = Path(image_by_pano.get(pano_id, ""))
        if not image_path.exists():
            continue
        try:
            image = Image.open(image_path).convert("RGB")
        except Exception as exc:
            print(f"[WARN] Could not open panorama {image_path}: {exc}")
            continue
        image_np = np.array(image)
        heading = float(pd.to_numeric(pd.Series([row.get("heading", 0)]), errors="coerce").fillna(0).iloc[0])
        pitch = float(pd.to_numeric(pd.Series([row.get("pitch", 0)]), errors="coerce").fillna(0).iloc[0])
        year_raw = row.get("timestamp_year") or row.get("mission_year") or "unknown"
        try:
            year = f"year_{int(float(year_raw))}"
        except Exception:
            year = "year_unknown"
        task_id = _task_id_from_pano_id(pano_id)
        filename_stem = str(row.get("filename") or pano_id).replace(".jpg", "")
        for view in views:
            if view not in offsets:
                raise ValueError(f"Unsupported view '{view}'. Choose from {sorted(offsets)}")
            yaw = (heading + offsets[view]) % 360.0
            crop = _equirect_to_perspective(
                image_np,
                yaw_deg=yaw,
                pitch_deg=pitch,
                hfov_deg=90.0,
                sample_size=sample_size,
            )
            final = Image.fromarray(crop).resize((out_size, out_size), Image.LANCZOS)
            out_dir = crops_dir / view / year / task_id
            out_dir.mkdir(parents=True, exist_ok=True)
            out_path = out_dir / f"{filename_stem}_heading{yaw:.2f}_pitch{pitch:.2f}_{view}_square_fov90_{out_size}x{out_size}.jpg"
            final.save(out_path, quality=95)
            crop_rows.append(
                {
                    "pano_id": pano_id,
                    "task_id": task_id,
                    "view": view,
                    "year": year,
                    "crop_path": str(out_path),
                }
            )
    manifest_path = crops_dir.parent / "crop_manifest.csv"
    pd.DataFrame(crop_rows).to_csv(manifest_path, index=False)
    return manifest_path


def _read_prompt(prompt_dir: Path) -> tuple[str, str]:
    system_prompt = (prompt_dir / "system_prompt.txt").read_text(encoding="utf-8")
    user_prompt = (prompt_dir / "user_prompt.txt").read_text(encoding="utf-8")
    return system_prompt, user_prompt


def _json_from_text(text: str) -> dict[str, Any]:
    try:
        return json.loads(text)
    except Exception:
        pass
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise ValueError(f"Model response did not contain JSON: {text[:200]}")
    return json.loads(match.group(0))


def _counts_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    mapping = {
        "cardboard": "cardboard",
        "garbage bag": "garbage_bag",
        "litter": "litter",
        "bulky waste": "bulk_waste",
        "other": "other",
    }
    counts = {value: 0 for value in mapping.values()}
    detections = payload.get("detections") or []
    if isinstance(detections, list):
        for item in detections:
            if not isinstance(item, dict):
                continue
            key = mapping.get(str(item.get("category", "")).strip().lower())
            if key:
                counts[key] += 1
    total = int(sum(counts.values()))
    primary = ""
    if total:
        primary = max(counts, key=lambda col: counts[col])
    return {
        "has_waste": bool(payload.get("has_waste", total > 0)),
        "total_count": total,
        "primary_category": primary,
        **counts,
    }


def _env_value(*names: str) -> str | None:
    for name in names:
        value = os.getenv(name)
        if value:
            return value
    lowered = {name.lower() for name in names}
    for key, value in os.environ.items():
        if key.lower() in lowered and value:
            return value
    return None


def _google_key() -> str | None:
    return _env_value("GOOGLE_API_KEY", "GEMINI_API_KEY", "Gemini_API_KEY")


def _openai_key() -> str | None:
    return _env_value("OPENAI_API_KEY")


def classify_crop_google(*, image_path: Path, prompt_dir: Path, model: str) -> dict[str, Any]:
    api_key = _google_key()
    if not api_key:
        raise RuntimeError("Missing GOOGLE_API_KEY or GEMINI_API_KEY/Gemini_API_KEY for Google/Gemini detection.")
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise RuntimeError("google-genai is required for Google/Gemini detection.") from exc

    system_prompt, user_prompt = _read_prompt(prompt_dir)
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model,
        contents=[
            user_prompt,
            types.Part.from_bytes(data=image_path.read_bytes(), mime_type="image/jpeg"),
        ],
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            response_mime_type="application/json",
        ),
    )
    return _json_from_text(response.text or "")


def classify_crop_openai(*, image_path: Path, prompt_dir: Path, model: str) -> dict[str, Any]:
    api_key = _openai_key()
    if not api_key:
        raise RuntimeError("Missing OPENAI_API_KEY for OpenAI detection.")
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("openai is required for OpenAI detection.") from exc

    system_prompt, user_prompt = _read_prompt(prompt_dir)
    encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
    client = OpenAI(api_key=api_key)
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}},
                ],
            },
        ],
        response_format={"type": "json_object"},
    )
    return _json_from_text(response.choices[0].message.content or "")


def classify_crops_smoke(
    *,
    crop_manifest: Path,
    output_dir: Path,
    prompt_dir: Path,
    provider: str,
    model: str,
    detect_limit: int,
) -> tuple[Path, Path]:
    crops = pd.read_csv(crop_manifest)
    crops = crops.head(detect_limit).copy()
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "streetview_waste_labels.csv"
    jsonl_path = output_dir / "streetview_waste_labels.jsonl"
    rows: list[dict[str, Any]] = []
    with jsonl_path.open("w", encoding="utf-8") as jsonl:
        for idx, row in crops.iterrows():
            image_path = Path(str(row["crop_path"]))
            try:
                if provider == "google":
                    payload = classify_crop_google(image_path=image_path, prompt_dir=prompt_dir, model=model)
                elif provider == "openai":
                    payload = classify_crop_openai(image_path=image_path, prompt_dir=prompt_dir, model=model)
                else:
                    raise ValueError(f"Unsupported provider: {provider}")
                parsed = _counts_from_payload(payload)
                error = ""
            except Exception as exc:
                payload = {}
                parsed = {
                    "has_waste": False,
                    "total_count": 0,
                    "primary_category": "",
                    "cardboard": 0,
                    "garbage_bag": 0,
                    "litter": 0,
                    "bulk_waste": 0,
                    "other": 0,
                }
                error = f"{type(exc).__name__}: {exc}"
            out_row = {
                "filename": image_path.name,
                "task_id": row.get("task_id", ""),
                "pano_id": row.get("pano_id", ""),
                "view": row.get("view", ""),
                "year": row.get("year", ""),
                **parsed,
                "error": error,
            }
            rows.append(out_row)
            jsonl.write(json.dumps({**out_row, "raw_response": payload}, ensure_ascii=False) + "\n")
            if error:
                print(f"[WARN] detection failed for {image_path.name}: {error}")
                if "Missing " in error:
                    break
            else:
                print(f"[{idx + 1}/{len(crops)}] {image_path.name}: total={parsed['total_count']}")
            time.sleep(0.2)
    pd.DataFrame(rows).to_csv(csv_path, index=False)
    return csv_path, jsonl_path


def run_smoke(args: argparse.Namespace) -> int:
    package_root = find_package_root(Path(__file__))
    env_file = args.env_file
    if env_file is None:
        env_file = default_env_file(package_root)
    loaded_env = load_env_file(env_file.expanduser().resolve() if env_file else None)
    output_dir = (args.output_dir or (package_root / "outputs/smoke_20")).expanduser().resolve()
    paths = SmokePaths(
        package_root=package_root,
        output_dir=output_dir,
        prompt_dir=(args.prompt_dir or (package_root / "prompts/final")).expanduser().resolve(),
        grid_gpkg=(args.grid_gpkg or (package_root / "data/provided/spatial/grid_100m/grid_landuse_zones.gpkg")).expanduser().resolve(),
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    bbox = package_grid_bbox(paths.grid_gpkg)
    _json_dump(
        output_dir / "smoke_config.json",
        {
            "created_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
            "bbox_wgs84": bbox,
            "target_panoramas": args.n_panoramas,
            "views": args.views,
            "provider": args.provider,
            "model": args.model,
            "detect_limit": args.detect_limit,
            "env_file_loaded": bool(loaded_env),
            "env_file": str(env_file) if loaded_env and env_file else "",
        },
    )
    print(f"Smoke output: {output_dir}")
    print(f"Study-area bbox: {bbox}")
    print(f"Env file loaded: {loaded_env}")

    if not args.skip_osm:
        osm_csv = fetch_osm_smoke(bbox=bbox, output_dir=paths.osm_dir, timeout_seconds=args.timeout_seconds)
        print(f"OSM smoke features: {osm_csv}")

    metadata_csv = fetch_metadata_smoke(
        bbox=bbox,
        output_dir=paths.metadata_dir,
        target_panoramas=args.n_panoramas,
        page_size=args.metadata_page_size,
        timeout_seconds=args.timeout_seconds,
    )
    print(f"Metadata: {metadata_csv}")

    image_manifest = download_images_smoke(
        metadata_csv=metadata_csv,
        images_dir=paths.images_dir,
        timeout_seconds=args.timeout_seconds,
    )
    print(f"Image download manifest: {image_manifest}")

    crop_manifest = crop_images_smoke(
        metadata_csv=metadata_csv,
        image_manifest=image_manifest,
        crops_dir=paths.crops_dir,
        views=args.views,
        out_size=args.out_size,
        sample_size=args.sample_size,
    )
    print(f"Crop manifest: {crop_manifest}")

    if args.skip_detect:
        print("Skipping LLM detection because --skip-detect was supplied.")
        return 0

    csv_path, jsonl_path = classify_crops_smoke(
        crop_manifest=crop_manifest,
        output_dir=paths.detections_dir / args.provider,
        prompt_dir=paths.prompt_dir,
        provider=args.provider,
        model=args.model,
        detect_limit=args.detect_limit,
    )
    print(f"Detection CSV: {csv_path}")
    print(f"Detection JSONL: {jsonl_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Package-only 20-panorama smoke test: OSM, metadata, image download, crops, and optional LLM detection."
    )
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--env-file", type=Path, default=None, help="Dotenv file; defaults to package .env/configs or parent configs.")
    parser.add_argument("--grid-gpkg", type=Path, default=None)
    parser.add_argument("--prompt-dir", type=Path, default=None)
    parser.add_argument("--n-panoramas", type=int, default=20)
    parser.add_argument("--metadata-page-size", type=int, default=50)
    parser.add_argument("--views", nargs="+", default=["left90", "right90"])
    parser.add_argument("--out-size", type=int, default=640)
    parser.add_argument("--sample-size", type=int, default=720)
    parser.add_argument("--timeout-seconds", type=int, default=60)
    parser.add_argument("--skip-osm", action="store_true")
    parser.add_argument("--skip-detect", action="store_true")
    parser.add_argument("--detect-limit", type=int, default=20)
    parser.add_argument("--provider", choices=["google", "openai"], default="google")
    parser.add_argument("--model", default="gemini-3-flash-preview")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return run_smoke(args)


if __name__ == "__main__":
    raise SystemExit(main())
