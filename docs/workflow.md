# Workflow

This package supports two reproducibility paths:

1. **Provided mode**: fully local reproduction from packaged validation labels, final Gemini detections, OSM/BAG products, 100 m analysis frames, and retained supplementary tables.
2. **Fresh external path**: optional study-area, OSM, BAG, panorama metadata/image download, crop generation, and LLM detection steps that require network access and API credentials.

For command-by-command usage, see `docs/step_by_step_usage.md`.

## Provided Mode

```bash
python scripts/00_check_inputs.py --strict
python run_all.py --mode provided
```

This mode:

1. Verifies the final prompt, validation inputs, full-city detections, OSM/BAG products, 100 m grid, and key supplementary tables.
2. Validates the packaged 100 m grid as a projected metric square grid.
3. Recomputes validation metrics from the human annotation JSON and final AI detection JSONL.
4. Reruns presence- and count-based 100 m association workflows from the packaged `analysis_frame.csv` files.
5. Rebuilds the urban-factor audit frame from packaged OSM/grid, surface, and BAG summaries.
6. Recomputes Spearman summaries, VIF diagnostics, non-spatial negative-binomial model tables, and optional Gi* hotspot / spatial-filter outputs.
7. Generates audit figures/tables under `outputs/figures/generated/`.

Use `python run_all.py --mode provided --smoke` for a faster integrity check that skips step 4 and step 5.

## Manuscript Analysis Steps

The manuscript workflow maps to the package as follows:

1. `01_get_study_area.py`: derive Amsterdam Centrum boundary from the canonical 100 m grid; optionally download OSMnx road networks.
2. `04_download_streetview.py --metadata-only`: download Amsterdam panorama metadata for the study-area extent.
3. `04_download_streetview.py --download-images --make-crops`: download raw panoramas and create 640 x 640 planar crops for left/right views.
4. `05_detect.py`: run the final MLLM prompt/schema on local or hosted crop images.
5. `06_validate.py`: recompute detection metrics from packaged human labels and final Gemini validation outputs.
6. `02_get_osm.py` and `03_get_bag.py`: acquire OSM and BAG urban-environment inputs.
7. `10_build_panorama_manifest.py`: write a sample metadata table, or opt into building a full crop-to-grid manifest from downloaded metadata.
8. `11_aggregate_detections_100m.py`: aggregate full-city detections to the canonical 100 m grid when a full crop manifest is available.
9. `12_build_urban_factors.py`: rebuild OSM/BAG/surface urban-factor indicators and compare them with the packaged analysis frame.
10. `13_hotspot_analysis_100m.py`: recompute Getis-Ord Gi* hotspot tables for 100 m grid presence or count-rate outcomes.
11. `07_grid_100m_analysis.py`: recompute 100 m correlations and non-spatial negative-binomial models from packaged analysis frames.
12. `14_spatial_presence_model.py`: refit the spatially adjusted Moran-eigenvector-filter presence models.
13. `15_yolo26_baseline.py`: prepare, train, and evaluate the YOLO26n baseline when validation crops are available.
14. `08_build_figures.py`: regenerate audit figures/tables and optionally copy retained supplementary table assets.

Raw full-city crops, full Amsterdam panorama metadata, and remote batch artifacts are not redistributed. The retained full-city detections, sample metadata table, YOLO split IDs, and 100 m spatial products are the package-local inputs for downstream reproduction and audit.

## Fresh External Path

```bash
python run_all.py --mode full
```

This additionally runs:

- `01_get_study_area.py`
- `02_get_osm.py`
- `03_get_bag.py`
- `04_download_streetview.py --metadata-only`

Fresh image download and crop generation are opt-in:

```bash
python scripts/04_download_streetview.py \
  --metadata-csv outputs/streetview_download/metadata/panorama_metadata_smoke_filtered.csv \
  --skip-download \
  --download-images \
  --make-crops \
  --views left90 right90 \
  --out-size 640
```

Use `--limit 100` for a small metadata/image sample. Use a larger limit or omit the limit in a controlled local workflow to rebuild full-city metadata and crops.

## Detection And GCS Provenance

The final prompt lives in `prompts/final/`. Detection can be run on a local crop directory:

```bash
python scripts/05_detect.py \
  --image-dir outputs/streetview_download/crops/right90 \
  --prompt-dir prompts/final \
  --output-dir outputs/detections/smoke_right90 \
  --limit 20
```

For manuscript-scale processing, crops can be uploaded to Google Cloud Storage and used to prepare hosted-image request/provenance files:

```bash
python scripts/04_upload_gcs.py \
  --bucket <bucket> \
  --source /path/to/crops/right90 \
  --manifest outputs/gcs/right90_gcs_manifest.csv

python scripts/05_detect.py \
  --image-dir /path/to/crops \
  --view right90 \
  --image-url-manifest outputs/gcs/right90_gcs_manifest.csv \
  --image-url-manifest-root /path/to/crops/right90 \
  --batch
```

See `docs/gcs_batch_detection.md`.

## 100 m Grid Analysis

All packaged spatial workflows use:

```text
data/provided/spatial/grid_100m/grid_landuse_zones.gpkg
```

This is a copy of the repository's canonical Amsterdam Centrum 100 m grid. Joins are keyed by `cell_id`.

Run the association workflows with:

```bash
python scripts/07_grid_100m_analysis.py --outcome presence
python scripts/07_grid_100m_analysis.py --outcome count
```

The script validates the metric grid, recomputes Spearman summaries, recomputes VIF diagnostics, and refits the non-spatial negative-binomial models with `log(image_count)` as the offset.

Hotspot and spatial-filter model tables can be recomputed with:

```bash
python scripts/13_hotspot_analysis_100m.py --value-mode presence
python scripts/13_hotspot_analysis_100m.py --value-mode rate
python scripts/14_spatial_presence_model.py
```

The exact final 100 m hotspot CSV/GPKG products are retained under:

```text
data/provided/spatial/hotspots_grid_100m/overall/
```

## Figure And Table Outputs

Generate audit figures/tables:

```bash
python scripts/08_build_figures.py
```

Copy retained final supplementary table assets:

```bash
python scripts/08_build_figures.py --copy-provided --no-generate
```

The optional `--rebuild` flag calls manuscript asset-generation scripts in the original development repository and is not required for the standalone submission attachment.
