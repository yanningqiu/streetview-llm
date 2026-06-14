# Data Dictionary

This package ships only the data required for the final 100 m grid workflow.

## Prompt Files

- `prompts/final/system_prompt.txt`: final model system instruction.
- `prompts/final/user_prompt.txt`: final image-classification user prompt.
- `prompts/final/schema.json`: final structured output schema.

## Validation

- `data/provided/validation/human_annotation/project-4-at-2026-01-11-23-18-7f2e3460.json`: human validation annotations exported from the annotation tool.
- `data/provided/validation/ai_detection/gemini_final/combined/streetview_waste_labels.jsonl`: final Gemini validation detections.
- `data/provided/validation/ai_detection/gemini_final/combined/metrics.csv`: packaged validation metrics for the final Gemini validation run.
- `data/provided/validation/ai_detection/final_models/*/combined/`: final validation outputs for the model comparison table.
- `data/provided/validation/manual_compare_summary_final.csv`: model-comparison summary used for validation reporting.

## Full-City Detections

Full-city Gemini final detections are stored by view and year:

```text
data/provided/detections/full_city/gemini_final/{left90,right90}/year_2016...year_2023/
```

Each year-view folder contains:

- `streetview_waste_labels.csv`: tabular detections.
- `streetview_waste_labels.jsonl`: record-level detections.

These outputs allow the 100 m grid analyses to be rebuilt without redistributing raw street-view images.

The manuscript-scale Gemini detections were generated through a GCS-backed batch workflow: local crops were uploaded to Google Cloud Storage, a URL manifest was passed to Gemini remote batch jobs, and the final CSV/JSONL outputs were retained. The GCS bucket contents, raw crop archive, and batch request files are operational intermediates and are not redistributed. See `docs/gcs_batch_detection.md`.

## Spatial Data

- `data/provided/spatial/grid_100m/grid_landuse_zones.gpkg`: canonical 100 m grid geometry with `cell_id`.
- `data/provided/spatial/grid_100m/grid_landuse_zones.csv`: non-spatial grid attributes.
- `data/provided/spatial/osm_raw/`: OSM POI and land-use features plus tag-class mapping and summaries.
- `data/provided/spatial/surface_metrics_100m/`: green, water, building, road, and related surface metrics joined to `cell_id`.
- `data/provided/spatial/bag/`: PDOK BAG `verblijfsobject` records and 100 m residential summaries.
- `data/provided/spatial/waste_environment_presence_100m/`: presence-outcome association frame, model summaries, and heatmaps.
- `data/provided/spatial/waste_environment_count_100m/`: count/rate-outcome association frame, model summaries, and heatmaps.
- `data/provided/spatial/waste_environment_spatial_presence_100m/`: spatial-model summaries for the 100 m presence workflow.

## Figures And Tables

- `data/provided/figures/maintext/`: final manuscript-numbered main-text figures `Figure_1` through `Figure_8`; `figure_index.csv` maps figure numbers to titles, orientations, and source assets.
- `data/provided/figures/supplementary/`: final supplementary figures.
- `data/provided/tables/`: final supplementary tables.
