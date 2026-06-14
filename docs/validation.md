# Validation

Validation can be recomputed from the packaged human annotations and final AI detections:

```bash
python scripts/06_validate.py
```

The output is written to:

```text
outputs/validation/metrics.csv
```

The script reads:

```text
data/provided/validation/human_annotation/project-4-at-2026-01-11-23-18-7f2e3460.json
data/provided/validation/ai_detection/gemini_final/combined/streetview_waste_labels.jsonl
```

The package also includes final model-comparison validation outputs under:

```text
data/provided/validation/ai_detection/final_models/
```

Raw validation images are not included. To create a small local sample from a machine that has the validation image archive:

```bash
python scripts/make_validation_sample.py --sample-size 24
```

This writes to `outputs/validation_image_sample/` by default.

