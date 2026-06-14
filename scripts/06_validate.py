from __future__ import annotations

import argparse
from pathlib import Path

from _bootstrap import bootstrap


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Recompute validation metrics from human annotations and final AI detections.")
    parser.add_argument("--manual-json", type=Path, default=None)
    parser.add_argument("--pred-jsonl", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--litter-threshold", type=int, default=1)
    args = parser.parse_args(argv)

    paths = bootstrap()
    import csv

    from streetview_waste_repro.validation import compute_metrics, load_manual_labels, load_predictions

    manual = args.manual_json or (
        paths.provided_data / "validation/human_annotation/project-4-at-2026-01-11-23-18-7f2e3460.json"
    )
    pred = args.pred_jsonl or (
        paths.provided_data / "validation/ai_detection/gemini_final/combined/streetview_waste_labels.jsonl"
    )
    output_dir = args.output_dir or (paths.package_root / "outputs/validation")
    output_dir.mkdir(parents=True, exist_ok=True)

    manual_records = load_manual_labels(manual)
    pred_records = load_predictions(pred)
    metrics = compute_metrics(manual_records, pred_records, litter_threshold=max(1, int(args.litter_threshold)))
    metrics_path = output_dir / "metrics.csv"
    with metrics_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(metrics.keys()))
        writer.writeheader()
        writer.writerow(metrics)
    print(f"Wrote: {metrics_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
