from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


def _find_package_root(start: Path) -> Path:
    for parent in [start.resolve(), *start.resolve().parents]:
        if (parent / "scripts").is_dir() and (parent / "prompts" / "final").is_dir():
            return parent
    raise RuntimeError(f"Could not locate reproducibility_package from {start}")


@dataclass(frozen=True)
class PackagePaths:
    package_root: Path
    repo_root: Path
    provided_data: Path
    cache_dir: Path
    prompt_dir: Path
    outputs_dir: Path

    @property
    def canonical_grid_100m(self) -> Path:
        return self.repo_root / "data/ams_amsterdam_centrum/spatial_landuse/grid_100m/grid_landuse_zones.gpkg"

    @property
    def package_grid_100m(self) -> Path:
        return self.provided_data / "spatial/grid_100m/grid_landuse_zones.gpkg"

    @property
    def boundary_gpkg(self) -> Path:
        return self.repo_root / "data/raw/road_networks/amsterdam_centrum_boundary.gpkg"

    @property
    def cached_boundary_gpkg(self) -> Path:
        return self.cache_dir / "study_area/road_networks/amsterdam_centrum_boundary.gpkg"

    @property
    def drive_network_graphml(self) -> Path:
        return self.repo_root / "data/raw/road_networks/amsterdam_centrum_drive.graphml"

    @property
    def cached_drive_network_graphml(self) -> Path:
        return self.cache_dir / "study_area/road_networks/amsterdam_centrum_drive.graphml"

    @property
    def metadata_csv(self) -> Path:
        return (
            self.repo_root
            / "data/ams_amsterdam_centrum/metadata/full_list/processed/"
            / "amsterdam_centrum_panoramas_filtered.csv"
        )

    @property
    def crops_root(self) -> Path:
        return self.repo_root / "data/ams_amsterdam_centrum/crops/640px"

    @property
    def full_city_detection_root(self) -> Path:
        return self.provided_data / "detections/full_city/gemini_final"

    @property
    def surface_metrics_100m_gpkg(self) -> Path:
        return self.provided_data / "spatial/surface_metrics_100m/grid_physical_surface_metrics.gpkg"

    @property
    def bag_verblijfsobject_gpkg(self) -> Path:
        return self.provided_data / "spatial/bag/bag_verblijfsobject_centrum.gpkg"

    @property
    def osm_mapping_csv(self) -> Path:
        package_mapping = self.provided_data / "spatial/osm_raw/osm_tag_class_mapping_active.csv"
        if package_mapping.exists():
            return package_mapping
        return self.repo_root / "data/ams_amsterdam_centrum/spatial_landuse/osm_tag_class_mapping.csv"


def default_paths(anchor: Path | None = None) -> PackagePaths:
    package_root = _find_package_root(anchor or Path(__file__))
    repo_root = package_root.parent
    return PackagePaths(
        package_root=package_root,
        repo_root=repo_root,
        provided_data=package_root / "data/provided",
        cache_dir=package_root / "data/cache",
        prompt_dir=package_root / "prompts/final",
        outputs_dir=package_root / "outputs",
    )


def ensure_repo_imports(paths: PackagePaths | None = None) -> PackagePaths:
    resolved = paths or default_paths()
    for candidate in (resolved.package_root / "src",):
        text = str(candidate)
        if text not in sys.path:
            sys.path.insert(0, text)
    os.environ.setdefault("MPLCONFIGDIR", str(resolved.package_root / "outputs/cache/mpl"))
    os.environ.setdefault("XDG_CACHE_HOME", str(resolved.package_root / "outputs/cache/xdg"))
    return resolved
