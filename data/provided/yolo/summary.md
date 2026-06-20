# YOLO26 validation_new baseline

- Model: `/Volumes/Extreme SSD/Postdoc_TUDelft/streetview-ai/data/ams_amsterdam_centrum/validation_new/yolo/runs/yolo26n_100ep/weights/best.pt`
- Selected confidence threshold: `0.20`
- Test images: `300`

## Ultralytics test metrics

- mAP50-95: `0.036480`
- mAP50: `0.077830`
- Precision: `0.148193`
- Recall: `0.136496`

## Repo-compatible test metrics

- Total F1: `0.351351`
- Total precision: `0.464286`
- Total recall: `0.282609`
- Total count MAE: `0.283333`
- Total F1 with litter >= 5: `0.111111`

## Per-class F1

- cardboard: `0.000000`
- garbage_bag: `0.222222`
- litter: `0.400000`
- bulk_waste: `0.000000`
- other: `0.000000`
