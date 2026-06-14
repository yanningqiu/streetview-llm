# Street-View Waste Detection Reproducibility Package

This folder contains the standalone submission-oriented workflow for the Amsterdam Centrum street-view waste detection study.

Raw street-view imagery is not redistributed. The package provides code for metadata download, optional image download/cropping, detection, validation, OSM/BAG acquisition, 100 m grid analysis, and manuscript figure/table reproduction. It also ships the key provided results needed to run the default workflow without the raw images.

The recommended reproducibility path uses only files inside this folder. It validates the packaged inputs, recomputes validation metrics, reruns the 100 m association summaries from the packaged analysis frame, and regenerates manuscript-supporting figures/tables from the packaged data. Fresh external downloads and LLM calls are optional.

## Quick Start

For the full repository usage sequence, start with `docs/step_by_step_usage.md`.

Run from this directory:

```bash
python scripts/00_check_inputs.py --strict
python run_all.py --mode provided
```

The provided workflow validates required inputs, recomputes validation metrics from the provided human annotations and final AI detections, reruns the standalone 100 m association summaries, and generates reproducibility figures/tables under `outputs/figures/generated/`.

For a faster integrity check that skips the association step:

```bash
python run_all.py --mode provided --smoke
```

For optional fresh external downloads:

```bash
python run_all.py --mode full
```

`full` mode uses package-local acquisition scripts for the study-area boundary, Overpass OSM, PDOK BAG, and Amsterdam panorama metadata. It may require network access and API keys. The full-city raw crop archive is not redistributed; use the provided detections for downstream reproduction, or run the small package-only smoke test.

## Contents

- `scripts/`: end-to-end command-line entry points.
- `src/streetview_waste_repro/`: package path helpers, checks, and small reusable utilities.
- `prompts/final/`: the final system prompt, user prompt, and response schema only.
- `data/provided/`: human validation labels, final AI detection outputs, full-city Gemini detections, OSM/BAG/100 m spatial products, final figures, and final tables.
- `data/cache/`: optional cache location for fresh OSM/BAG/street-view products.
- `docs/`: step-by-step usage, GCS-backed detection provenance/request preparation, workflow notes, data dictionary, validation notes, OSM/BAG provenance, and figure provenance.
- `manifest.csv`: generated inventory of packaged prompt and provided-data files.
- `checksums.sha256`: SHA-256 checksums for packaged prompt and provided-data files.

## Core Commands

```bash
python scripts/01_get_study_area.py
python scripts/02_get_osm.py
python scripts/03_get_bag.py
python scripts/04_download_streetview.py --metadata-only
python scripts/04_upload_gcs.py --bucket <bucket> --source /path/to/crops/right90 --manifest outputs/gcs/right90_gcs_manifest.csv
python scripts/05_detect.py --image-dir /path/to/crops --prompt-dir prompts/final
python scripts/06_validate.py
python scripts/07_grid_100m_analysis.py --outcome presence
python scripts/07_grid_100m_analysis.py --outcome count
python scripts/08_build_figures.py
```

Packaged final manuscript PNG/PDF/table assets are also included as reference outputs. To copy those exact manuscript assets into `outputs/figures/reference_assets/`, run:

```bash
python scripts/08_build_figures.py --copy-provided --no-generate
```

`scripts/05_detect.py` uses `prompts/final` by default. The package exposes only this final prompt.
For GCS-backed detection provenance and hosted-image request preparation, see `docs/gcs_batch_detection.md`.

## Map Defaults

Map-producing workflows follow the manuscript black-frame convention:

- `carto-positron` basemap
- basemap alpha `0.65`
- `paper-contrast` color preset where available
- longitude/latitude coordinates shown by default
- DMS coordinate labels, at most 3 ticks, coordinate grid enabled where the upstream script exposes those options

Before any 100 m grid analysis is exported, the package validates that the grid is a true projected metric square grid.
