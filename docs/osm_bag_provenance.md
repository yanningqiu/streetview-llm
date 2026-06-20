# OSM And BAG Provenance

## OSM

`scripts/02_get_osm.py` is a standalone Overpass fetcher for the study area. It collects POI features, land-use tags, green/water/building/surface-related tags, and road-related layers for the packaged 100 m grid extent, then writes raw JSON, a status table, and flattened representative-point CSV/GPKG outputs under `outputs/spatial_landuse/`.

The manuscript-ready OSM-derived 100 m summaries are packaged as provided data. They were produced from the same source family and are joined to the canonical grid using `cell_id`.

Packaged OSM outputs are stored in:

```text
data/provided/spatial/osm_raw/
```

The tag mapping used by the reproducibility package is:

```text
data/provided/spatial/osm_raw/osm_tag_class_mapping_active.csv
```

## BAG

`scripts/03_get_bag.py` fetches PDOK BAG `verblijfsobject` records for the study-area grid extent and summarizes residential-use indicators to the 100 m grid. The packaged data include the clipped `verblijfsobject` records and `woonfunctie` residential-density summaries.

Packaged BAG outputs are stored in:

```text
data/provided/spatial/bag/
```

Key files:

- `bag_verblijfsobject_centrum.gpkg`: clipped BAG `verblijfsobject` geometries.
- `bag_verblijfsobject_centrum.csv`: non-spatial BAG attributes.
- `bag_verblijfsobject_grid100m_summary.csv`: 100 m grid residential-use summary.
- `bag_verblijfsobject_usage_summary.csv`: use-function summary.

## Grid Alignment

All OSM, BAG, surface, and detection-derived indicators are summarized to:

```text
data/provided/spatial/grid_100m/grid_landuse_zones.gpkg
```

The package-local audit rebuild for model-ready urban factors is:

```bash
python scripts/12_build_urban_factors.py
```

It joins the packaged OSM/grid attributes, physical surface metrics, and BAG residential summaries by `cell_id`, recomputes POI densities, `log1p` transforms, standardized predictor columns, and writes a comparison against the packaged `analysis_frame.csv`.

The grid is validated as a projected metric square grid before 100 m analysis is exported.
