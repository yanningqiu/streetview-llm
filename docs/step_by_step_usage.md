# Step-By-Step Usage Guide

This guide assumes you are using the submission reproducibility package in `reproducibility_package/`. The package is scoped to the final Amsterdam Centrum 100 m grid workflow. It does not require, rebuild, or document the older 50 m, hexbin, or cross-scale branches.

Raw street-view images are not redistributed. The default workflow uses the packaged validation labels, final AI detections, full-city Gemini detections, OSM/BAG summaries, and 100 m spatial products to recompute validation, association, and figure/table outputs. Final manuscript PNG/PDF assets are included separately as reference assets.

## 1. Start From The Package Directory

From the repository root:

```bash
cd reproducibility_package
```

All commands below are meant to be run from this directory unless stated otherwise.

## 2. Create Or Activate The Environment

If you are creating a new environment from the package:

```bash
conda env create -f environment.yml
conda activate streetview-waste-repro
```

If you already have a compatible environment, activate it instead. The environment needs Python 3.11 plus the geospatial, plotting, and LLM client packages listed in `environment.yml`.

## 3. Verify The Packaged Inputs

Run the strict input check first:

```bash
python scripts/00_check_inputs.py --strict
```

This verifies the final prompt, 100 m grid, OSM/BAG products, validation files, full-city Gemini detections, and key manuscript figures. It also validates that the provided 100 m grid is a projected metric square grid.

Expected result: the command exits with code `0` and prints `OK` for required inputs.

## 4. Run The Default Provided Workflow

This is the recommended first reproducibility check because it does not need API keys or raw street-view images. It uses the provided key results, rather than downloading new panoramas or making new LLM calls:

```bash
python run_all.py --mode provided
```

This workflow:

- checks required inputs;
- recomputes validation metrics from the packaged human annotation and final Gemini validation detections;
- validates the 100 m grid;
- reruns standalone 100 m association summaries from the packaged `analysis_frame.csv`;
- generates reproducibility figures and tables from the packaged validation, detection, and 100 m spatial products.

Expected outputs:

```text
outputs/validation/metrics.csv
outputs/analysis/grid_100m_presence/
outputs/figures/generated/
```

For a faster integrity check that skips the association step:

```bash
python run_all.py --mode provided --smoke
```

If the goal is to test the fresh data path, use Section 7. That path downloads a small panorama sample, crops images, and optionally sends those crops to the final-prompt LLM detector.

## 5. Recompute Validation Metrics Only

To rerun only the validation step:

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

## 6. Generate Figures And Tables From Packaged Data

To generate reproducibility figures and intermediate tables from the packaged validation, full-city detection, and 100 m analysis products:

```bash
python scripts/08_build_figures.py
```

Generated outputs are written to:

```text
outputs/figures/generated/maintext/
outputs/figures/generated/tables/
```

The generated figures are not a pixel-level recreation of the final Word-layout manuscript panels. They are data-driven audit figures produced from the packaged data. The exact final manuscript PNG/PDF/table assets are retained as reference files under:

```text
data/provided/figures/maintext/
data/provided/figures/supplementary/
data/provided/tables/
```

To copy those reference assets into the output folder for comparison:

```bash
python scripts/08_build_figures.py --copy-provided --no-generate
```

Reference copies are written to:

```text
outputs/figures/reference_assets/
```

## 7. Run A Fresh 20-Panorama Pipeline

This section runs the fresh acquisition/detection path on a small sample. It uses only code under `reproducibility_package/` and keeps raw images/crops under `outputs/`, which is ignored by Git.

### 7.1 Acquire Study-Area Context

```bash
python scripts/01_get_study_area.py
python scripts/02_get_osm.py
python scripts/03_get_bag.py
```

These scripts derive or fetch the Amsterdam Centrum boundary, study-area OSM layers, and PDOK BAG `verblijfsobject` records. They are useful for checking that the external spatial-data acquisition code still works. The default downstream reproducibility workflow uses the packaged OSM/BAG-derived products.

### 7.2 Download Panorama Metadata

Start with metadata only:

```bash
python scripts/04_download_streetview.py \
  --metadata-only \
  --max-items 20 \
  --output-dir outputs/streetview_download
```

Expected metadata output:

```text
outputs/streetview_download/metadata/panorama_metadata_smoke_filtered.csv
```

### 7.3 Download Images And Make Crops

Download the small panorama sample and create left/right 640 px crops:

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

Generated images and crops are local outputs only. They are not redistributed in the submission package.

### 7.4 Run Final-Prompt LLM Detection On The Crops

With a dotenv file that contains a supported Gemini or OpenAI key, run detection on one crop view:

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

Expected outputs:

```text
outputs/detections/smoke_right90/streetview_waste_labels.csv
outputs/detections/smoke_right90/streetview_waste_labels.jsonl
```

Repeat with `outputs/streetview_download/crops/left90` if both views should be classified.

### 7.5 Prepare GCS-Hosted Batch Requests

For a GCS-backed workflow similar to the manuscript-scale run, upload crops and prepare hosted-image Gemini request/provenance files:

```bash
python scripts/04_upload_gcs.py \
  --bucket <unique-bucket-name> \
  --source outputs/streetview_download/crops/right90 \
  --prefix ams_amsterdam_centrum/smoke_20/right90 \
  --manifest outputs/gcs/smoke_right90_gcs_manifest.csv

python scripts/05_detect.py \
  --provider google \
  --model gemini-3-flash-preview \
  --env-file ../configs/api_keys.env \
  --prompt-dir prompts/final \
  --image-dir outputs/streetview_download/crops/right90 \
  --image-url-manifest outputs/gcs/smoke_right90_gcs_manifest.csv \
  --image-url-manifest-root outputs/streetview_download/crops/right90 \
  --output-dir outputs/detections/smoke_right90_batch \
  --batch \
  --batch-chunk-size 500
```

Standalone `--batch` mode prepares request/provenance files. It does not submit or poll remote Gemini batch jobs.

### 7.6 Use The Convenience Smoke Wrapper

The step-by-step commands above can also be run as a single 20-panorama smoke test:

```bash
python scripts/09_smoke_20_package_only.py \
  --env-file ../configs/api_keys.env \
  --n-panoramas 20 \
  --views left90 right90 \
  --provider google \
  --model gemini-3-flash-preview \
  --detect-limit 20
```

For a no-LLM-key or offline detection environment, run through crop generation only:

```bash
python scripts/09_smoke_20_package_only.py \
  --env-file ../configs/api_keys.env \
  --skip-detect
```

Wrapper outputs are written under:

```text
outputs/smoke_20/
```

## 8. Configure API Keys For Fresh Detection

The package can read a dotenv-style file via `--env-file`. If `--env-file` is omitted, detection/smoke scripts look for `.env` or `configs/api_keys.env` in the package folder first, then in the parent repository folder. Keep this file local and do not upload it.

Supported variable names:

```text
AMS_API_KEY=...
GOOGLE_API_KEY=...
GEMINI_API_KEY=...
Gemini_API_KEY=...
OPENAI_API_KEY=...
```

Gemini detection uses one of `GOOGLE_API_KEY`, `GEMINI_API_KEY`, or `Gemini_API_KEY`. OpenAI detection uses `OPENAI_API_KEY`. Amsterdam panorama metadata/image requests use `AMS_API_KEY` when present; public access may still work where the Amsterdam API permits it.

## 9. Run Detection On Local Crops

If you have a local crop directory, run final-prompt detection with:

```bash
python scripts/05_detect.py \
  --image-dir /path/to/crops \
  --prompt-dir prompts/final \
  --provider google \
  --model gemini-3-flash-preview \
  --output-dir outputs/detections/gemini_final
```

For OpenAI:

```bash
python scripts/05_detect.py \
  --image-dir /path/to/crops \
  --prompt-dir prompts/final \
  --provider openai \
  --model gpt-5-mini \
  --output-dir outputs/detections/openai
```

The package exposes only the final prompt:

```text
prompts/final/system_prompt.txt
prompts/final/user_prompt.txt
prompts/final/schema.json
```

## 10. Run GCS-Backed Detection Or Batch Request Preparation

For city-scale detection, the manuscript workflow used Google Cloud Storage to host crops and Gemini remote batch jobs to classify them. The standalone package documents that provenance and provides upload, hosted-URL detection, and request-preparation utilities in:

```text
docs/gcs_batch_detection.md
```

Minimal upload and batch-request-preparation sequence, using crops generated by `scripts/04_download_streetview.py` or `scripts/09_smoke_20_package_only.py`:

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

For a local full-city crop archive, replace `outputs/streetview_download/crops` with that archive path. This writes request/provenance files under `outputs/detections/google/batch/`. The standalone package does not submit or poll remote Gemini batch jobs. To run sequential detection from hosted crop URLs, omit `--batch`.

The packaged full-city detections are the retained final CSV/JSONL outputs from the production GCS-backed batch workflow; GCS-hosted images and batch request files are not redistributed.

## 11. Rebuild 100 m Grid Analyses From Provided Products

The final grid workflow uses:

```text
data/provided/spatial/grid_100m/grid_landuse_zones.gpkg
data/provided/spatial/waste_environment_presence_100m/analysis_frame.csv
data/provided/spatial/waste_environment_count_100m/analysis_frame.csv
```

Presence outcome:

```bash
python scripts/07_grid_100m_analysis.py --outcome presence
```

Count/rate outcome:

```bash
python scripts/07_grid_100m_analysis.py --outcome count
```

These scripts validate the 100 m metric grid before running. Outputs are written under:

```text
outputs/analysis/grid_100m_presence/
outputs/analysis/grid_100m_count/
```

The standalone script recomputes Spearman association tables from the packaged analysis frame and carries through the retained model/heatmap outputs for provenance.

## 12. Fresh OSM, BAG, And Metadata Acquisition

The default package workflow uses provided OSM/BAG-derived products. To refresh external data locally, use package-local full mode:

```bash
python run_all.py --mode full
```

This runs:

```bash
python scripts/01_get_study_area.py
python scripts/02_get_osm.py
python scripts/03_get_bag.py
python scripts/04_download_streetview.py --metadata-only
python scripts/06_validate.py
python scripts/07_grid_100m_analysis.py --outcome presence
python scripts/08_build_figures.py
```

Fresh image download and crop generation are opt-in because raw panoramas are large:

```bash
python scripts/04_download_streetview.py --max-items 20 --download-images --make-crops
```

The acquisition scripts are standalone and use external services directly:

- `01_get_study_area.py` derives the study boundary from the packaged 100 m grid and can optionally download OSMnx road networks with `--download-road-network`.
- `02_get_osm.py` queries Overpass for OSM POI, land-use, green/water/building, and road layers.
- `03_get_bag.py` queries the PDOK BAG OGC API and summarizes `woonfunctie` density to `cell_id`.
- `04_download_streetview.py` fetches Amsterdam panorama metadata and optionally downloads/crops a small image set.

The optional figure `--rebuild` path in `scripts/08_build_figures.py` still requires the original development repository's manuscript asset-generation scripts. The default generation path is standalone and uses only packaged data. Use `--copy-provided --no-generate` only when you want to copy the exact final manuscript reference assets for side-by-side comparison.

## 13. Refresh The Manifest And Checksums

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

The manifest/checksum inventory excludes local generated outputs, cache files, Python caches, `.DS_Store`, and macOS `._*` sidecar files.

## 14. Troubleshooting

- `ModuleNotFoundError`: activate the conda environment and rerun from `reproducibility_package/`.
- Missing API key during detection: pass `--env-file /path/to/api_keys.env` and confirm that it defines a supported key name.
- Overpass `429 Too Many Requests`: wait and retry. For the package-only smoke test, use `--skip-osm` if you only need to test metadata, image download, crop generation, and LLM detection.
- GCS batch cannot find URLs: check `--image-url-manifest-root`; it should normally be the same folder used as `--source` in `scripts/04_upload_gcs.py`.
- Very large local outputs: raw panoramas and crops are generated under `outputs/` by the package-only smoke test and are ignored by `.gitignore`.
- Grid-label concern: only the canonical 100 m grid is used for the final packaged workflow; 50 m and hexbin outputs are intentionally out of scope.
