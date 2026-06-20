# Code, Sample Data, and Results

This folder contains the code, sample data, retained analysis results, and
workflow documentation for the manuscript:

**Tracking Street-Level Urban Waste Dynamics with Multimodal Large Language Models**

The study maps visible street-level urban waste in Amsterdam Centrum from municipal street-view panoramas, evaluates multimodal large language models (MLLMs), aggregates detections to a 100 m grid, and relates waste patterns to urban-environment indicators derived from OpenStreetMap (OSM) and BAG.

Raw street-view images, crops, and full Amsterdam panorama metadataare not redistributed. 
The provided materials include the final prompt, a sample panorama metadata table, validation labels and predictions, full-city Gemini detection outputs, OSM/BAG-derived spatial products, 100 m analysis frames, final supplementary tables, and standalone scripts for checking, rerunning, and auditing the workflow.


## What Is Reproducible Here

The default path is fully package-local:

```bash
cd reproducibility_package
python scripts/00_check_inputs.py --strict
python run_all.py --mode provided
```

This validates the packaged inputs, recomputes validation metrics, validates the 100 m metric grid, reruns both presence- and count-based 100 m association summaries, rebuilds urban-factor audit tables, recomputes 100 m hotspot CSVs, and regenerates audit figures/tables under:

```text
outputs/validation/
outputs/analysis/grid_100m_presence/
outputs/analysis/grid_100m_count/
outputs/urban_factors/grid_100m/
outputs/hotspots/grid_100m/
outputs/figures/generated/
```

For a faster integrity check that skips the association step:

```bash
python run_all.py --mode provided --smoke
```

Fresh external acquisition and inference are also supported, but require network access and API credentials:

```bash
python run_all.py --mode full
```

`full` mode refreshes the study boundary, OSM layers, BAG records, and panorama metadata. Raw image download, crop generation, and new LLM calls are opt-in because they can be large and/or billable.

## Paper Workflow Steps

The detailed command-by-command guide is in `docs/step_by_step_usage.md`. The full manuscript workflow is organized as:

1. **Study-area boundary**: derive Amsterdam Centrum from the canonical 100 m grid and optionally download OSM road-network context.
2. **Panorama acquisition**: download Amsterdam panorama metadata and, when requested, download raw panorama images.
3. **Panorama processing**: convert panoramas to 640 x 640 planar crops; the manuscript retained left90 and right90 views.
4. **MLLM analysis**: run the final prompt/schema on crops, validate predictions against 2,000 manual labels, and use the retained final Gemini detections for city-scale reproduction.
5. **Urban factors**: fetch/process OSM POI, land-use, surface, building, and road layers; fetch BAG `verblijfsobject` records and summarize residential function.
6. **Spatial analysis of MLLM outputs**: aggregate detections to the canonical 100 m grid, normalize by image availability, and recompute Getis-Ord Gi* hotspot tables.
7. **Urban-function association and NBM analysis**: recompute Spearman correlations, VIF diagnostics, non-spatial negative-binomial models, and the spatially adjusted Moran-eigenvector-filter presence model.

## Repository Contents

- `scripts/`: standalone command-line workflow steps.
- `src/streetview_waste_repro/`: reusable package utilities for paths, checks, validation, grid validation, OSM/BAG fetching, and association summaries.
- `prompts/final/`: final system prompt, user prompt, and JSON schema used for the detection task.
- `data/provided/validation/`: human validation labels and final AI validation detections.
- `data/provided/panorama/`: sample Amsterdam panorama metadata; full metadata/images are downloaded by readers.
- `data/provided/detections/full_city/gemini_final/`: final full-city Gemini detections by view and year.
- `data/provided/yolo/`: YOLO26n split IDs, training config, validation-threshold sweep, and held-out test results.
- `data/provided/spatial/`: canonical 100 m grid, OSM/BAG/surface metrics, hotspot tables, analysis frames, correlation summaries, and model outputs.
- `data/provided/tables/`: final supplementary tables retained as lightweight manuscript reference assets.
- `docs/`: workflow, step-by-step usage, GCS batch provenance, data dictionary, validation notes, OSM/BAG provenance, and figure provenance.
- `manifest.csv` and `checksums.sha256`: packaged file inventory and checksums.

## Environment

Create the conda environment from the package:

```bash
conda env create -f environment.yml
conda activate streetview-waste-repro
```

API keys are only needed for fresh downloads or new LLM inference. The detection scripts can read a local dotenv file with:

```text
AMS_API_KEY=...
GOOGLE_API_KEY=...
GEMINI_API_KEY=...
OPENAI_API_KEY=...
```

Keep this file local; it is not part of the package.

Security check before upload: do not include `.env`, `configs/api_keys.env`,
service-account JSON files, or other local credential files. The API-key names
shown above are placeholders only; no credentials are required for the default
provided-data workflow.

## Core Commands

```bash
python scripts/01_get_study_area.py
python scripts/02_get_osm.py
python scripts/03_get_bag.py
python scripts/04_download_streetview.py --metadata-only
python scripts/04_download_streetview.py --metadata-only --limit 100
python scripts/04_download_streetview.py --metadata-csv outputs/streetview_download/metadata/panorama_metadata_smoke_filtered.csv --skip-download --download-images --make-crops
python scripts/05_detect.py --image-dir outputs/streetview_download/crops/right90 --prompt-dir prompts/final
python scripts/06_validate.py
python scripts/12_build_urban_factors.py
python scripts/13_hotspot_analysis_100m.py --value-mode presence
python scripts/07_grid_100m_analysis.py --outcome presence
python scripts/07_grid_100m_analysis.py --outcome count
python scripts/14_spatial_presence_model.py
python scripts/15_yolo26_baseline.py --help
python scripts/08_build_figures.py
```

`python run_all.py --mode provided --include-spatial` also refits the spatially adjusted Moran-eigenvector-filter presence models.

For GCS-hosted crop uploads and Gemini batch-request preparation:

```bash
python scripts/04_upload_gcs.py --bucket <bucket> --source /path/to/crops/right90 --manifest outputs/gcs/right90_gcs_manifest.csv
python scripts/05_detect.py --image-dir /path/to/crops --view right90 --image-url-manifest outputs/gcs/right90_gcs_manifest.csv --image-url-manifest-root /path/to/crops/right90 --batch
```

See `docs/gcs_batch_detection.md` for details.

## Figure And Table Outputs

Generate audit figures/tables from packaged data:

```bash
python scripts/08_build_figures.py
```
