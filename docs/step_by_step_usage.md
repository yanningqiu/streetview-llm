# Step-By-Step Usage Guide

This guide describes how to use the standalone reproducibility package for:

**Tracking Street-Level Urban Waste Dynamics with Multimodal Large Language Models**

The package is scoped to the final Amsterdam Centrum 100 m grid workflow used in the manuscript. It does not rebuild the older 50 m, hexbin, or exploratory cross-scale branches.

Raw street-view panoramas, crops, GCS bucket contents, remote batch-job handles, and final manuscript figure assets are not redistributed. The package instead retains the final prompt, validation annotations, full-city Gemini detections, OSM/BAG-derived spatial products, 100 m analysis frames, model outputs, and final supplementary tables.

The final submission folder is `manuscript_cowork/20260618_final`. The 20260618 main and supplementary DOCX files use the same embedded figure assets as the 20260614 final files; the 20260618 supplementary table numbering is used in this package, with API cost estimates as Supplementary Table S5 and the YOLO26n baseline as Supplementary Table S6.

## 0. Start From The Package Directory

From the repository root:

```bash
cd reproducibility_package
```

All commands below assume this working directory.

Create the environment if needed:

```bash
conda env create -f environment.yml
conda activate streetview-waste-repro
```

If you already have a compatible Python 3.11 geospatial environment, activate it instead.

## 1. First Reproduce The Packaged Results

Run the strict input check:

```bash
python scripts/00_check_inputs.py --strict
```

Then run the default package-local workflow:

```bash
python run_all.py --mode provided
```

This fully local workflow:

- validates required packaged inputs and checks the 100 m grid as a true metric square grid;
- recomputes validation metrics from human labels and final Gemini validation detections;
- checks the packaged sample panorama metadata table for audit;
- rebuilds OSM/BAG/surface urban-factor indicators from packaged 100 m products;
- reruns presence- and count-based 100 m association analyses from packaged `analysis_frame.csv` files;
- recomputes Spearman summaries, VIF diagnostics, and non-spatial negative-binomial model tables;
- recomputes 100 m presence hotspot CSVs from the packaged analysis frame;
- regenerates audit figures/tables from packaged validation, detection, and spatial products.

Expected outputs:

```text
outputs/validation/metrics.csv
outputs/urban_factors/grid_100m/
outputs/hotspots/grid_100m/
outputs/analysis/grid_100m_presence/
outputs/analysis/grid_100m_count/
outputs/figures/generated/
```

To include the spatially adjusted Moran-eigenvector-filter models in the one-command run:

```bash
python run_all.py --mode provided --include-spatial
```

For a faster integrity check that skips the association models:

```bash
python run_all.py --mode provided --smoke
```

## 2. Study-Area Boundary And OSM Context

The manuscript study area is Amsterdam Centrum. To avoid drift between workflows, this package treats the canonical Amsterdam Centrum 100 m grid as the geometry source of truth and derives the study-area boundary from it.

Create the package-local boundary files:

```bash
python scripts/01_get_study_area.py
```

Expected outputs:

```text
data/cache/study_area/road_networks/amsterdam_centrum_boundary.gpkg
data/cache/study_area/road_networks/amsterdam_centrum_boundary.geojson
```

Optionally download OSMnx road-network context for the same boundary:

```bash
python scripts/01_get_study_area.py --download-road-network
```

This may require network access and can write GraphML files under:

```text
data/cache/study_area/road_networks/
```

If a separate OSM administrative boundary is used outside this package, compare it against the package boundary before using it for grid, detection, or urban-factor joins.

## 3. Panorama Metadata And Image Download

The manuscript used the Municipality of Amsterdam open panorama archive for 2016-2023. The production run retrieved 182,338 panoramas and produced 364,676 left/right planar images. The submission package does not redistribute those raw images, but it provides a small fresh download path for reproducibility checks.

A 100-row sample of the filtered Amsterdam panorama metadata is included for inspection:

```text
data/provided/panorama/sample_panorama_metadata_100.csv
```

The full metadata table is intentionally not included because it is large; readers should download/rebuild it locally with the commands below.

### 3.1 Download Metadata Only

Start with metadata:

```bash
python scripts/04_download_streetview.py \
  --metadata-only \
  --limit 100 \
  --output-dir outputs/streetview_download
```

Expected metadata output:

```text
outputs/streetview_download/metadata/panorama_metadata_smoke_filtered.csv
outputs/streetview_download/metadata/panorama_metadata_smoke_raw.json
```

Use `--limit 100` for a small sample. For a full local rebuild, increase the limit or omit it in a controlled external workflow.

### 3.2 Download Raw Panorama Images

Using the metadata CSV, download the corresponding equirectangular images:

```bash
python scripts/04_download_streetview.py \
  --skip-download \
  --metadata-csv outputs/streetview_download/metadata/panorama_metadata_smoke_filtered.csv \
  --download-images \
  --output-dir outputs/streetview_download
```

Expected outputs:

```text
outputs/streetview_download/images/
outputs/streetview_download/image_download_manifest.csv
```

Generated images are local outputs only and are ignored by Git.

## 4. Panorama Image Processing

The manuscript converted each panorama into planar perspective views and retained the left and right views for analysis. The package smoke path uses the same convention: 90 degree field of view, 640 x 640 pixel output crops, and `left90`/`right90` view labels.

Download images and make crops in one command:

```bash
python scripts/04_download_streetview.py \
  --skip-download \
  --metadata-csv outputs/streetview_download/metadata/panorama_metadata_smoke_filtered.csv \
  --download-images \
  --make-crops \
  --views left90 right90 \
  --out-size 640 \
  --output-dir outputs/streetview_download
```

Expected outputs:

```text
outputs/streetview_download/images/
outputs/streetview_download/crops/left90/
outputs/streetview_download/crops/right90/
outputs/streetview_download/image_download_manifest.csv
outputs/streetview_download/crop_manifest.csv
```

The full manuscript crop archive is not included. To run city-scale inference, point `scripts/05_detect.py` to a local full-city crop archive or use the retained full-city Gemini outputs already packaged under:

```text
data/provided/detections/full_city/gemini_final/
```

For a detection-to-grid rebuild, first create a crop manifest that links local crop filenames back to panorama metadata and `cell_id`:

```bash
python scripts/10_build_panorama_manifest.py \
  --metadata-csv outputs/streetview_download/metadata/panorama_metadata_smoke_filtered.csv \
  --build-crop-manifest \
  --limit 100
```

Use `--limit 0` only when the metadata and crop/detection inputs are full-city products. The provided package ships only the sample metadata table, not the full crop manifest.

## 5. MLLM Analysis

The final detection prompt is packaged as:

```text
prompts/final/system_prompt.txt
prompts/final/user_prompt.txt
prompts/final/schema.json
```

The prompt asks the model to detect visible waste, classify waste into garbage bag, cardboard, litter, bulky waste, and other waste, and return a structured JSON response.

### 5.1 Run Final-Prompt Detection On Local Crops

For Gemini:

```bash
python scripts/05_detect.py \
  --env-file ../configs/api_keys.env \
  --provider google \
  --model gemini-3-flash-preview \
  --prompt-dir prompts/final \
  --image-dir outputs/streetview_download/crops/right90 \
  --output-dir outputs/detections/smoke_right90 \
  --limit 20
```

For OpenAI:

```bash
python scripts/05_detect.py \
  --env-file ../configs/api_keys.env \
  --provider openai \
  --model gpt-5-mini \
  --prompt-dir prompts/final \
  --image-dir outputs/streetview_download/crops/right90 \
  --output-dir outputs/detections/openai_smoke \
  --limit 20
```

Expected detection outputs:

```text
outputs/detections/smoke_right90/streetview_waste_labels.csv
outputs/detections/smoke_right90/streetview_waste_labels.jsonl
```

Repeat with `outputs/streetview_download/crops/left90` if both retained views should be classified.

### 5.2 Recompute Validation Metrics

The manuscript benchmark used 2,000 manually annotated images. Raw validation images are not redistributed, but the human labels and final Gemini predictions are packaged.

Recompute validation metrics:

```bash
python scripts/06_validate.py
```

Inputs:

```text
data/provided/validation/human_annotation/project-4-at-2026-01-11-23-18-7f2e3460.json
data/provided/validation/ai_detection/gemini_final/combined/streetview_waste_labels.jsonl
```

Output:

```text
outputs/validation/metrics.csv
```

The model-comparison validation outputs used for the manuscript tables are retained under:

```text
data/provided/validation/ai_detection/final_models/
data/provided/validation/manual_compare_summary_final.csv
```

### 5.3 YOLO26n Baseline

The final supplementary materials include a conventional detector baseline as Supplementary Text S4 / Supplementary Table S6. The package provides the held-out result separately from the MLLM validation outputs:

```text
data/provided/yolo/split_ids.csv
data/provided/yolo/training_config.yml
data/provided/yolo/dataset_template.yaml
data/provided/yolo/label_stats.csv
data/provided/yolo/val_threshold_sweep.csv
data/provided/yolo/test_metrics.csv
data/provided/yolo/yolo26n_baseline_results.csv
```

The split manifest records the deterministic 1,400 / 300 / 300 train/validation/test assignment and per-image class counts. Raw validation crops and trained YOLO weights are not redistributed.

The package-local training/evaluation script is:

```bash
python scripts/15_yolo26_baseline.py --help
```

When validation crops are available locally, prepare the YOLO dataset and train/evaluate with:

```bash
python scripts/15_yolo26_baseline.py prepare \
  --validation-root /path/to/validation_new \
  --yolo-root outputs/yolo26_baseline

python scripts/15_yolo26_baseline.py train \
  --yolo-root outputs/yolo26_baseline \
  --model yolo26n.pt \
  --epochs 100 \
  --imgsz 640 \
  --batch 8 \
  --seed 42

python scripts/15_yolo26_baseline.py evaluate \
  --yolo-root outputs/yolo26_baseline \
  --thresholds 0.05 0.10 0.15 0.20 0.25 0.30 0.40 0.50 \
  --litter-threshold 5
```

The selected validation confidence threshold was `0.20`; the 300-image test result was total F1 `0.351`, binary accuracy `0.840`, and count MAE `0.283`.

### 5.4 GCS-Backed Batch Provenance

For city-scale inference, the production workflow uploaded local crops to Google Cloud Storage and used hosted crop URLs for Gemini processing. The package provides upload and request-preparation utilities:

```bash
python scripts/04_upload_gcs.py \
  --bucket <unique-bucket-name> \
  --source outputs/streetview_download/crops/right90 \
  --prefix ams_amsterdam_centrum/crops/640px/right90 \
  --manifest outputs/gcs/right90_gcs_manifest.csv

python scripts/05_detect.py \
  --provider google \
  --model gemini-3-flash-preview \
  --env-file ../configs/api_keys.env \
  --prompt-dir prompts/final \
  --image-dir outputs/streetview_download/crops \
  --view right90 \
  --image-url-manifest outputs/gcs/right90_gcs_manifest.csv \
  --image-url-manifest-root outputs/streetview_download/crops/right90 \
  --batch \
  --batch-chunk-size 500
```

Standalone `--batch` mode writes request/provenance files but does not submit or poll remote Gemini jobs. See `docs/gcs_batch_detection.md` for details.

## 6. Urban Factors From OSM And BAG

The urban-environment analysis used OSM and BAG data summarized to the same 100 m grid as the waste detections.

### 6.1 OSM POI, Surface, Building, Water, Green, And Road Layers

Fetch OSM layers from Overpass for the packaged 100 m grid extent:

```bash
python scripts/02_get_osm.py
```

Expected output root:

```text
outputs/spatial_landuse/
```

The packaged manuscript-ready OSM-derived products are under:

```text
data/provided/spatial/osm_raw/
data/provided/spatial/surface_metrics_100m/
```

The active tag-to-theme mapping is:

```text
data/provided/spatial/osm_raw/osm_tag_class_mapping_active.csv
```

### 6.2 BAG Residential Function

Fetch PDOK BAG `verblijfsobject` records and summarize residential function (`woonfunctie`) to the 100 m grid:

```bash
python scripts/03_get_bag.py
```

Expected output root:

```text
outputs/bag/
```

Packaged BAG products are under:

```text
data/provided/spatial/bag/
```

Key packaged files:

```text
data/provided/spatial/bag/bag_verblijfsobject_centrum.gpkg
data/provided/spatial/bag/bag_verblijfsobject_grid100m_summary.csv
```

### 6.3 Rebuild Urban-Factor Analysis Columns

Rebuild the 100 m urban-factor frame from packaged OSM/grid, physical-surface, and BAG summaries:

```bash
python scripts/12_build_urban_factors.py
```

Expected outputs:

```text
outputs/urban_factors/grid_100m/grid_100m_urban_factors.csv
outputs/urban_factors/grid_100m/urban_factor_comparison_to_provided.csv
```

This step recomputes POI densities, `log1p` transformations, standardized predictor columns, and BAG residential density, then compares them with the packaged manuscript `analysis_frame.csv`.

## 7. Spatial Analysis Of MLLM Results

The city-scale analysis combines left/right detections at the panorama/grid level, normalizes by image availability, and summarizes waste presence and normalized counts by 100 m grid cell.

The packaged full-city detections are organized by view and year:

```text
data/provided/detections/full_city/gemini_final/{left90,right90}/year_2016...year_2023/
```

The final 100 m analysis frames are:

```text
data/provided/spatial/waste_environment_presence_100m/analysis_frame.csv
data/provided/spatial/waste_environment_count_100m/analysis_frame.csv
```

These files include:

- `image_count`: number of image observations in the cell;
- `*_presence`: image-level waste presence rate by category;
- `*_count` and `*_rate`: detected item counts and normalized counts by category;
- OSM, BAG, surface, and urban-function predictors joined by `cell_id`;
- standardized predictor columns used in the negative-binomial models.

### 7.1 Detection-To-Grid Aggregation

If a full crop manifest is available, aggregate full-city detections to the canonical 100 m grid:

```bash
python scripts/11_aggregate_detections_100m.py \
  --crop-manifest-csv outputs/panorama/full_city_crop_manifest.csv \
  --limit 0
```

For a small sample manifest made with `--limit 100`, run the matching sample aggregation:

```bash
python scripts/11_aggregate_detections_100m.py \
  --crop-manifest-csv outputs/panorama/full_city_crop_manifest.csv \
  --limit 100
```

Outputs:

```text
outputs/spatial_aggregation/grid_100m/grid_100m_detection_summary.csv
outputs/spatial_aggregation/grid_100m/grid_100m_detection_summary_by_year.csv
outputs/spatial_aggregation/grid_100m/grid_100m_detection_analysis_ready.csv
```

The manuscript-ready full-city analysis frames are already packaged under `data/provided/spatial/waste_environment_*_100m/` so that downstream analysis is reproducible without redistributing raw crops.

### 7.2 Getis-Ord Gi* Hotspot Tables

Recompute 100 m hotspot tables from the packaged analysis frames:

```bash
python scripts/13_hotspot_analysis_100m.py --value-mode presence
python scripts/13_hotspot_analysis_100m.py --value-mode rate
```

Outputs:

```text
outputs/hotspots/grid_100m/presence/
outputs/hotspots/grid_100m/rate/
```

The exact final overall 100 m hotspot CSV/GPKG products used for manuscript provenance are retained under:

```text
data/provided/spatial/hotspots_grid_100m/overall/
```

Generate package-local audit figures from these products:

```bash
python scripts/08_build_figures.py
```

Generated outputs:

```text
outputs/figures/generated/maintext/
outputs/figures/generated/tables/
```

Final manuscript figure PNG/PDF assets are not redistributed. Copy retained supplementary table assets for comparison:

```bash
python scripts/08_build_figures.py --copy-provided --no-generate
```

Table copies are written to:

```text
outputs/figures/reference_assets/
```

## 8. Urban-Function Correlations And Negative-Binomial Models

Run the 100 m association workflow for waste presence rates:

```bash
python scripts/07_grid_100m_analysis.py --outcome presence
```

Run the same workflow for normalized waste counts:

```bash
python scripts/07_grid_100m_analysis.py --outcome count
```

Outputs:

```text
outputs/analysis/grid_100m_presence/
outputs/analysis/grid_100m_count/
```

Each output folder contains:

- `analysis_frame.csv`: the grid-level waste/environment analysis table used for the outcome;
- `surface_spearman_summary.csv`: Spearman correlations with green, water, building, and road metrics;
- `function_indicator_spearman_summary.csv`: Spearman correlations with OSM POI-density themes and BAG residential density;
- `poi_count_spearman_summary.csv`: count-outcome POI-count correlations where applicable;
- `predictor_vif.csv`: VIF diagnostics for model predictor groups;
- `model_fit_summary.csv`: recomputed non-spatial negative-binomial model fit table;
- `nb_model_coefficients.csv`: recomputed non-spatial negative-binomial coefficients, IRRs, CIs, p-values, and BH-adjusted q-values;
- heatmap PNGs and retained summary files copied from packaged manuscript products.

The non-spatial negative-binomial models are fit with:

```text
response = category-specific waste-positive image count or item count
offset = log(image_count)
predictors = standardized surface metrics and/or standardized OSM/BAG function indicators
model = statsmodels.NegativeBinomial
```

The spatially adjusted presence model outputs with Moran eigenvector spatial filters are retained under:

```text
data/provided/spatial/waste_environment_spatial_presence_100m/
```

Refit the spatially adjusted presence models locally with:

```bash
python scripts/14_spatial_presence_model.py
```

Outputs:

```text
outputs/analysis/grid_100m_spatial_presence/spatial_model_fit_summary.csv
outputs/analysis/grid_100m_spatial_presence/spatial_model_coefficients.csv
outputs/analysis/grid_100m_spatial_presence/spatial_filter_selection.csv
outputs/analysis/grid_100m_spatial_presence/spatial_model_summary.md
```

The spatial specification uses Moran eigenvector spatial filters derived from Queen contiguity on the canonical 100 m grid. It keeps the same negative-binomial response and `image_count` exposure structure as the non-spatial presence model.

## 9. One-Command Fresh 20-Panorama Smoke Test

The small fresh-data path can be run with:

```bash
python scripts/09_smoke_20_package_only.py \
  --env-file ../configs/api_keys.env \
  --n-panoramas 20 \
  --views left90 right90 \
  --provider google \
  --model gemini-3-flash-preview \
  --detect-limit 20
```

For no-key or offline LLM environments, run through crop generation only:

```bash
python scripts/09_smoke_20_package_only.py \
  --env-file ../configs/api_keys.env \
  --skip-detect
```

Wrapper outputs are written under:

```text
outputs/smoke_20/
```

## 10. API Keys

The package can read a dotenv-style file via `--env-file`. If omitted, detection scripts look for `.env` or `configs/api_keys.env` in the package folder first, then in the parent repository folder.

Supported variable names:

```text
AMS_API_KEY=...
GOOGLE_API_KEY=...
GEMINI_API_KEY=...
Gemini_API_KEY=...
OPENAI_API_KEY=...
```

Gemini detection uses `GOOGLE_API_KEY`, `GEMINI_API_KEY`, or `Gemini_API_KEY`. OpenAI detection uses `OPENAI_API_KEY`. Amsterdam panorama requests use `AMS_API_KEY` when available; public access may still work where the Amsterdam API permits it.

## 11. Manifest And Checksums

After changing package files or provided data:

```bash
python scripts/build_manifest.py
python scripts/00_check_inputs.py --strict --write-checksums
```

This updates:

```text
manifest.csv
checksums.sha256
```

The inventory excludes local outputs, caches, Python bytecode, `.DS_Store`, and macOS `._*` sidecar files.

## 12. Troubleshooting

- `ModuleNotFoundError`: activate the conda environment and rerun from `reproducibility_package/`.
- Missing API key during detection: pass `--env-file /path/to/api_keys.env` and confirm that it defines a supported key.
- Overpass `429 Too Many Requests`: wait and retry; for the smoke wrapper, use `--skip-osm` if only panorama download/cropping needs to be tested.
- No images found for detection: point `--image-dir` to a directory containing `.jpg` crops, or add `--view left90`/`--view right90` when using a view-organized crop root.
- GCS batch cannot find URLs: set `--image-url-manifest-root` to the same folder used as `--source` in `scripts/04_upload_gcs.py`.
- Grid-label concern: the final package uses the canonical 100 m grid only; metric grid validation runs before 100 m association output.
