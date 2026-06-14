# Workflow

The default reproducibility workflow is `provided` mode. It uses the packaged final prompt, validation records, full-city Gemini detections, OSM/BAG-derived 100 m products, and packaged 100 m analysis frame to regenerate validation, association, and figure/table outputs. Exact manuscript-ready figure/table assets are retained separately as reference files.

For a complete command-by-command usage guide, see `docs/step_by_step_usage.md`.

## Provided Mode

```bash
python scripts/00_check_inputs.py --strict
python run_all.py --mode provided
```

This mode:

1. Verifies the packaged final prompt, validation inputs, full-city detections, OSM/BAG products, 100 m grid, and key figures.
2. Validates the packaged 100 m grid as a projected metric square grid.
3. Recomputes validation metrics from the human annotation JSON and final AI detection JSONL.
4. Reruns standalone 100 m association summaries from `data/provided/spatial/waste_environment_*_100m/analysis_frame.csv`.
5. Generates reproducibility figures and tables under `outputs/figures/generated/`.

Use `python run_all.py --mode provided --smoke` for a faster integrity check that skips step 4.

## Full Mode

```bash
python run_all.py --mode full
```

This mode additionally runs package-local external acquisition scripts:

- `01_get_study_area.py`: derive the Amsterdam Centrum study-area boundary from the packaged 100 m grid, with optional OSMnx road-network download.
- `02_get_osm.py`: fetch OSM POI, land-use, green/water/building/surface, and road layers from Overpass.
- `03_get_bag.py`: fetch PDOK BAG `verblijfsobject` records and summarize residential-use indicators on the 100 m grid.
- `04_download_streetview.py --metadata-only`: download/filter a small Amsterdam panorama metadata set without downloading raw images.

Fresh image download and crop generation are opt-in:

```bash
python scripts/04_download_streetview.py --download-images --make-crops
```

Raw street-view images are not part of the package.

## 20-Panorama Package-Only Smoke Test

The package includes a self-contained smoke script that uses only code under `reproducibility_package/`. It fetches a small OSM subset, downloads Amsterdam panorama metadata and images, creates left/right crops, and optionally runs LLM detection with the final prompt:

```bash
python scripts/09_smoke_20_package_only.py --env-file ../configs/api_keys.env
```

For offline or no-key environments, run through crop generation only:

```bash
python scripts/09_smoke_20_package_only.py --env-file ../configs/api_keys.env --skip-detect
```

The env file may define `AMS_API_KEY`, `GOOGLE_API_KEY`, `GEMINI_API_KEY`, `Gemini_API_KEY`, or `OPENAI_API_KEY`. Detection defaults to Gemini and `prompts/final/`.

## Detection

The final prompt lives in `prompts/final/`. Detection can be run on a local crop directory:

```bash
python scripts/05_detect.py --image-dir /path/to/crops --output-dir outputs/detections/gemini_final
```

For manuscript-scale processing, crops can be uploaded to Google Cloud Storage. The package can run sequential detection from hosted URLs or prepare batch request/provenance files:

```bash
python scripts/04_upload_gcs.py --bucket <bucket> --source /path/to/crops/right90 --manifest outputs/gcs/right90_gcs_manifest.csv
python scripts/05_detect.py --image-dir /path/to/crops --view right90 --image-url-manifest outputs/gcs/right90_gcs_manifest.csv --image-url-manifest-root /path/to/crops/right90 --batch --batch-no-wait
```

See `docs/gcs_batch_detection.md` for the GCS-backed detection provenance and standalone upload/request-preparation commands.
The standalone package does not submit or poll remote batch jobs; the retained full-city Gemini CSV/JSONL outputs are provided.

The provided full-city Gemini detections are already packaged under:

```text
data/provided/detections/full_city/gemini_final/{left90,right90}/year_2016...year_2023/
```

## 100 m Grid Analysis

All packaged spatial workflows use:

```text
data/provided/spatial/grid_100m/grid_landuse_zones.gpkg
```

This is a copy of the repository's canonical Amsterdam Centrum 100 m grid. All joins are keyed by `cell_id`.

Run the provided 100 m association workflow with:

```bash
python scripts/07_grid_100m_analysis.py --outcome presence
python scripts/07_grid_100m_analysis.py --outcome count
```

The script validates the metric grid before running.

## Figure And Table Outputs

`scripts/08_build_figures.py` is standalone and generates figures/tables from the packaged validation metrics, full-city detections, 100 m grid products, Spearman summaries, and spatial model coefficients.

The exact final manuscript PNG/PDF/table assets are packaged under `data/provided/figures/` and `data/provided/tables/` as reference outputs. To copy those reference assets for comparison, run:

```bash
python scripts/08_build_figures.py --copy-provided --no-generate
```

The optional `--rebuild` flag calls manuscript asset-generation scripts in the original development repository and is not required for the standalone submission attachment.
