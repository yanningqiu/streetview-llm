from __future__ import annotations

import argparse
import csv
import json
import math
import random
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import unquote

import yaml

from _bootstrap import bootstrap

bootstrap()

from streetview_waste_repro.validation import compute_metrics, load_manual_labels, load_predictions


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VALIDATION_ROOT = ROOT / "outputs/yolo_validation_work"
DEFAULT_MANUAL_LABELS = (
    ROOT / "data/provided/validation/human_annotation/project-4-at-2026-01-11-23-18-7f2e3460.json"
)
DEFAULT_YOLO_ROOT = ROOT / "outputs/yolo26_baseline"

CLASS_NAMES = ["cardboard", "garbage_bag", "litter", "bulk_waste", "other"]
CLASS_TO_ID = {name: idx for idx, name in enumerate(CLASS_NAMES)}
EXPECTED_TOTALS = {
    "cardboard": 49,
    "garbage_bag": 141,
    "litter": 380,
    "bulk_waste": 45,
    "other": 22,
}
SPLITS = ("train", "val", "test")
SPLIT_RATIOS = {"train": 0.70, "val": 0.15, "test": 0.15}
DEFAULT_THRESHOLDS = [0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50]


@dataclass
class YoloBox:
    class_name: str
    x_center: float
    y_center: float
    width: float
    height: float


@dataclass
class ImageRecord:
    filename: str
    rel_path: str
    source_path: Path
    boxes: List[YoloBox] = field(default_factory=list)
    split: str = ""
    transfer_mode: str = ""
    yolo_image: Path = Path()
    yolo_label: Path = Path()

    @property
    def has_waste(self) -> bool:
        return bool(self.boxes)

    @property
    def primary_class(self) -> str:
        if not self.boxes:
            return "negative"
        counts = Counter(box.class_name for box in self.boxes)
        return min(
            (name for name in counts),
            key=lambda name: (-counts[name], CLASS_TO_ID[name]),
        )

    @property
    def stratum(self) -> str:
        return self.primary_class


def _extract_rel_path(image_url: str) -> str:
    if "?d=" in image_url:
        rel_path = image_url.split("?d=", 1)[1]
    else:
        rel_path = image_url
    return unquote(rel_path).lstrip("/")


def _normalize_manual_label(label: str) -> Optional[str]:
    cleaned = str(label or "").strip().lower()
    if not cleaned:
        return None
    if "cardboard" in cleaned:
        return "cardboard"
    if "garbage" in cleaned:
        return "garbage_bag"
    if "litter" in cleaned:
        return "litter"
    if "bulky waste" in cleaned or "bulk waste" in cleaned:
        return "bulk_waste"
    if cleaned in {"other", "others"}:
        return "other"
    return None


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _yolo_box_from_labelstudio(value: Dict[str, object]) -> Optional[Tuple[float, float, float, float]]:
    try:
        x = float(value["x"]) / 100.0
        y = float(value["y"]) / 100.0
        width = float(value["width"]) / 100.0
        height = float(value["height"]) / 100.0
    except (KeyError, TypeError, ValueError):
        return None

    x0 = _clamp01(x)
    y0 = _clamp01(y)
    x1 = _clamp01(x + width)
    y1 = _clamp01(y + height)
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0 + x1) / 2.0, (y0 + y1) / 2.0, x1 - x0, y1 - y0


def load_labelstudio_records(manual_labels: Path, validation_root: Path) -> List[ImageRecord]:
    data = json.loads(manual_labels.read_text(encoding="utf-8"))
    records: List[ImageRecord] = []
    seen_filenames: set[str] = set()

    for task in data:
        image_url = task.get("data", {}).get("image", "")
        rel_path = _extract_rel_path(image_url)
        filename = Path(rel_path).name
        if not filename:
            raise ValueError(f"Could not parse filename from Label Studio image URL: {image_url!r}")
        if filename in seen_filenames:
            raise ValueError(f"Duplicate filename in manual labels: {filename}")
        seen_filenames.add(filename)

        source_path = validation_root / rel_path
        if not source_path.exists():
            raise FileNotFoundError(f"Label Studio image is missing: {source_path}")

        boxes: List[YoloBox] = []
        for ann in task.get("annotations", []) or []:
            for res in ann.get("result", []) or []:
                if res.get("type") != "rectanglelabels":
                    continue
                value = res.get("value", {}) or {}
                yolo_box = _yolo_box_from_labelstudio(value)
                if yolo_box is None:
                    continue
                for label in value.get("rectanglelabels", []) or []:
                    class_name = _normalize_manual_label(label)
                    if not class_name:
                        continue
                    boxes.append(YoloBox(class_name, *yolo_box))

        records.append(
            ImageRecord(
                filename=filename,
                rel_path=rel_path,
                source_path=source_path,
                boxes=boxes,
            )
        )

    return records


def _target_split_sizes(n_records: int) -> Dict[str, int]:
    train = int(round(n_records * SPLIT_RATIOS["train"]))
    val = int(round(n_records * SPLIT_RATIOS["val"]))
    test = n_records - train - val
    return {"train": train, "val": val, "test": test}


def _allocate_stratified_counts(group_sizes: Dict[str, int], targets: Dict[str, int]) -> Dict[str, Dict[str, int]]:
    allocations: Dict[str, Dict[str, int]] = {}
    raw_targets: Dict[Tuple[str, str], float] = {}

    for stratum, n_items in group_sizes.items():
        counts: Dict[str, int] = {}
        for split in SPLITS:
            raw = n_items * SPLIT_RATIOS[split]
            raw_targets[(stratum, split)] = raw
            counts[split] = int(math.floor(raw))
        remaining = n_items - sum(counts.values())
        ordered = sorted(
            SPLITS,
            key=lambda split: (raw_targets[(stratum, split)] - counts[split], split),
            reverse=True,
        )
        for split in ordered[:remaining]:
            counts[split] += 1
        allocations[stratum] = counts

    def totals() -> Dict[str, int]:
        return {split: sum(counts[split] for counts in allocations.values()) for split in SPLITS}

    current = totals()
    while current != targets:
        over = max(SPLITS, key=lambda split: current[split] - targets[split])
        under = max(SPLITS, key=lambda split: targets[split] - current[split])
        if current[over] <= targets[over] or current[under] >= targets[under]:
            break

        best_stratum: Optional[str] = None
        best_cost = float("inf")
        for stratum, counts in allocations.items():
            if counts[over] <= 0:
                continue
            raw_over = raw_targets[(stratum, over)]
            raw_under = raw_targets[(stratum, under)]
            before = (counts[over] - raw_over) ** 2 + (counts[under] - raw_under) ** 2
            after = (counts[over] - 1 - raw_over) ** 2 + (counts[under] + 1 - raw_under) ** 2
            cost = after - before
            if cost < best_cost:
                best_cost = cost
                best_stratum = stratum
        if best_stratum is None:
            raise RuntimeError("Could not rebalance stratified split allocations.")

        allocations[best_stratum][over] -= 1
        allocations[best_stratum][under] += 1
        current = totals()

    if current != targets:
        raise RuntimeError(f"Could not create exact split sizes; got {current}, expected {targets}")
    return allocations


def assign_splits(records: List[ImageRecord], seed: int) -> Dict[str, int]:
    rng = random.Random(seed)
    grouped: Dict[str, List[ImageRecord]] = defaultdict(list)
    for record in records:
        grouped[record.stratum].append(record)

    for items in grouped.values():
        rng.shuffle(items)

    targets = _target_split_sizes(len(records))
    allocations = _allocate_stratified_counts(
        {stratum: len(items) for stratum, items in grouped.items()},
        targets,
    )

    for stratum, items in grouped.items():
        start = 0
        for split in SPLITS:
            stop = start + allocations[stratum][split]
            for record in items[start:stop]:
                record.split = split
            start = stop

    split_counts = Counter(record.split for record in records)
    if dict(split_counts) != targets:
        raise AssertionError(f"Split sizes do not match targets: {split_counts} vs {targets}")
    return targets


def _safe_reset_dir(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def _remove_appledouble_files(path: Path) -> int:
    removed = 0
    if not path.exists():
        return removed
    for metadata_file in path.rglob("._*"):
        if metadata_file.is_file() or metadata_file.is_symlink():
            metadata_file.unlink()
            removed += 1
    return removed


def _link_or_copy(source: Path, destination: Path) -> str:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() or destination.is_symlink():
        destination.unlink()
    try:
        destination.symlink_to(source.resolve())
        return "symlink"
    except OSError:
        shutil.copy2(source, destination)
        return "copy"


def _write_label_file(record: ImageRecord, label_path: Path) -> None:
    label_path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for box in record.boxes:
        lines.append(
            f"{CLASS_TO_ID[box.class_name]} "
            f"{box.x_center:.8f} {box.y_center:.8f} {box.width:.8f} {box.height:.8f}"
        )
    label_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def _write_dataset_yaml(yolo_root: Path) -> Path:
    dataset_yaml = yolo_root / "dataset.yaml"
    payload = {
        "path": str(yolo_root.resolve()),
        "train": "images/train",
        "val": "images/val",
        "test": "images/test",
        "names": {idx: name for idx, name in enumerate(CLASS_NAMES)},
    }
    dataset_yaml.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return dataset_yaml


def _write_manifest(records: Sequence[ImageRecord], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "split",
        "filename",
        "rel_path",
        "source_path",
        "yolo_image",
        "yolo_label",
        "transfer_mode",
        "n_boxes",
        "has_waste",
        "primary_class",
        *[f"{name}_boxes" for name in CLASS_NAMES],
    ]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for record in sorted(records, key=lambda item: (item.split, item.filename)):
            counts = Counter(box.class_name for box in record.boxes)
            row = {
                "split": record.split,
                "filename": record.filename,
                "rel_path": record.rel_path,
                "source_path": str(record.source_path),
                "yolo_image": str(record.yolo_image),
                "yolo_label": str(record.yolo_label),
                "transfer_mode": record.transfer_mode,
                "n_boxes": len(record.boxes),
                "has_waste": int(record.has_waste),
                "primary_class": record.primary_class,
            }
            row.update({f"{name}_boxes": counts.get(name, 0) for name in CLASS_NAMES})
            writer.writerow(row)


def _write_label_stats(records: Sequence[ImageRecord], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "split",
        "images",
        "positive_images",
        "negative_images",
        "boxes_total",
        *[f"{name}_boxes" for name in CLASS_NAMES],
    ]
    rows = []
    for split in [*SPLITS, "all"]:
        subset = records if split == "all" else [record for record in records if record.split == split]
        box_counts = Counter(box.class_name for record in subset for box in record.boxes)
        rows.append(
            {
                "split": split,
                "images": len(subset),
                "positive_images": sum(record.has_waste for record in subset),
                "negative_images": sum(not record.has_waste for record in subset),
                "boxes_total": sum(len(record.boxes) for record in subset),
                **{f"{name}_boxes": box_counts.get(name, 0) for name in CLASS_NAMES},
            }
        )

    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _validate_prepared_dataset(records: Sequence[ImageRecord], yolo_root: Path, targets: Dict[str, int]) -> None:
    if len(records) != 2000:
        raise AssertionError(f"Expected 2000 source images, got {len(records)}")
    missing_sources = [record.source_path for record in records if not record.source_path.exists()]
    if missing_sources:
        raise AssertionError(f"Missing source images: {missing_sources[:5]}")

    split_counts = Counter(record.split for record in records)
    if dict(split_counts) != targets:
        raise AssertionError(f"Expected split sizes {targets}, got {split_counts}")

    label_files = [
        path
        for path in (yolo_root / "labels").glob("*/*.txt")
        if not path.name.startswith("._")
    ]
    if len(label_files) != 2000:
        raise AssertionError(f"Expected 2000 label files, got {len(label_files)}")

    image_entries = [
        path
        for path in (yolo_root / "images").glob("*/*")
        if (path.is_file() or path.is_symlink()) and not path.name.startswith("._")
    ]
    if len(image_entries) != 2000:
        raise AssertionError(f"Expected 2000 YOLO image entries, got {len(image_entries)}")

    total_boxes = sum(len(record.boxes) for record in records)
    if total_boxes != 637:
        raise AssertionError(f"Expected 637 total boxes, got {total_boxes}")

    class_counts = Counter(box.class_name for record in records for box in record.boxes)
    if dict(class_counts) != EXPECTED_TOTALS:
        raise AssertionError(f"Class counts do not match expected totals: {dict(class_counts)}")


def prepare_dataset(args: argparse.Namespace) -> Path:
    validation_root = args.validation_root
    yolo_root = args.yolo_root
    records = load_labelstudio_records(args.manual_labels, validation_root)
    targets = assign_splits(records, args.seed)

    for subdir in ("images", "labels"):
        _safe_reset_dir(yolo_root / subdir)
        for split in SPLITS:
            (yolo_root / subdir / split).mkdir(parents=True, exist_ok=True)
    (yolo_root / "eval").mkdir(parents=True, exist_ok=True)

    for record in records:
        image_path = yolo_root / "images" / record.split / record.filename
        label_path = yolo_root / "labels" / record.split / f"{Path(record.filename).stem}.txt"
        record.transfer_mode = _link_or_copy(record.source_path, image_path)
        record.yolo_image = image_path
        record.yolo_label = label_path
        _write_label_file(record, label_path)

    dataset_yaml = _write_dataset_yaml(yolo_root)
    _write_manifest(records, yolo_root / "split_manifest.csv")
    _write_label_stats(records, yolo_root / "label_stats.csv")
    removed = _remove_appledouble_files(yolo_root)
    if removed:
        print(f"Removed {removed} macOS AppleDouble metadata files from {yolo_root}")
    _validate_prepared_dataset(records, yolo_root, targets)

    print(f"Prepared YOLO dataset: {dataset_yaml}")
    print(f"Split sizes: {targets}")
    return dataset_yaml


def _ensure_ultralytics(install_missing: bool) -> None:
    try:
        import ultralytics  # noqa: F401
    except ImportError:
        if not install_missing:
            raise SystemExit(
                "ultralytics is not installed. Run `python -m pip install -U ultralytics` "
                "or pass --install-missing."
            )
        subprocess.run([sys.executable, "-m", "pip", "install", "-U", "ultralytics"], check=True)


def select_device(requested: str) -> str:
    if requested != "auto":
        return requested
    try:
        import torch
    except ImportError:
        print("torch is not installed; falling back to CPU.")
        return "cpu"
    if torch.cuda.is_available():
        return "0"
    mps = getattr(torch.backends, "mps", None)
    if mps is not None and torch.backends.mps.is_available():
        return "mps"
    print("No CUDA or Apple MPS device detected; CPU training may be slow.")
    return "cpu"


def _load_dataset_yaml(dataset_yaml: Path) -> Dict[str, object]:
    payload = yaml.safe_load(dataset_yaml.read_text(encoding="utf-8"))
    names = payload.get("names", {})
    if isinstance(names, dict):
        names_list = [names[idx] for idx in sorted(names)]
    else:
        names_list = list(names)
    if names_list != CLASS_NAMES:
        raise AssertionError(f"Unexpected dataset class names: {names_list}")
    return payload


def train_model(args: argparse.Namespace) -> Path:
    _ensure_ultralytics(args.install_missing)
    from ultralytics import YOLO

    dataset_yaml = args.yolo_root / "dataset.yaml"
    if not dataset_yaml.exists():
        raise FileNotFoundError(f"Dataset YAML does not exist: {dataset_yaml}")
    _load_dataset_yaml(dataset_yaml)

    device = select_device(args.device)
    print(f"Training YOLO26 with device={device}")
    model = YOLO(args.model)
    model.train(
        data=str(dataset_yaml),
        imgsz=args.imgsz,
        epochs=args.epochs,
        batch=args.batch,
        seed=args.seed,
        deterministic=True,
        project=str(args.yolo_root / "runs"),
        name=args.name,
        plots=True,
        exist_ok=True,
        device=device,
    )
    best_pt = args.yolo_root / "runs" / args.name / "weights" / "best.pt"
    if not best_pt.exists():
        raise FileNotFoundError(f"Training finished but best.pt is missing: {best_pt}")
    print(f"Best checkpoint: {best_pt}")
    return best_pt


def _image_paths(yolo_root: Path, split: str) -> List[Path]:
    image_dir = yolo_root / "images" / split
    paths = sorted(
        path
        for path in image_dir.iterdir()
        if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"} and not path.name.startswith("._")
    )
    if not paths:
        raise FileNotFoundError(f"No images found for split={split}: {image_dir}")
    return paths


def _prediction_records_from_results(results: Iterable[object], expected_paths: Sequence[Path]) -> List[Dict[str, object]]:
    result_list = list(results)
    if len(result_list) != len(expected_paths):
        raise AssertionError(
            f"Expected {len(expected_paths)} model results, got {len(result_list)}"
        )

    records: List[Dict[str, object]] = []
    for expected_path, result in zip(expected_paths, result_list):
        filename = expected_path.name
        by_class: Dict[str, List[Dict[str, object]]] = {name: [] for name in CLASS_NAMES}
        boxes = getattr(result, "boxes", None)
        if boxes is not None and len(boxes) > 0:
            xyxyn = boxes.xyxyn.cpu().tolist()
            xyxy = boxes.xyxy.cpu().tolist()
            classes = boxes.cls.cpu().tolist()
            confs = boxes.conf.cpu().tolist()
            for norm_box, px_box, class_id, conf in zip(xyxyn, xyxy, classes, confs):
                idx = int(class_id)
                if idx < 0 or idx >= len(CLASS_NAMES):
                    continue
                class_name = CLASS_NAMES[idx]
                x_min, y_min, x_max, y_max = [_clamp01(float(value)) for value in norm_box]
                px_x_min, px_y_min, px_x_max, px_y_max = [float(value) for value in px_box]
                by_class[class_name].append(
                    {
                        "box": {
                            "x_min": x_min,
                            "y_min": y_min,
                            "x_max": x_max,
                            "y_max": y_max,
                        },
                        "confidence": float(conf),
                        "box_px": {
                            "x_min": px_x_min,
                            "y_min": px_y_min,
                            "x_max": px_x_max,
                            "y_max": px_y_max,
                        },
                    }
                )
        wastes = [
            {"category": class_name, "detections": detections}
            for class_name, detections in by_class.items()
            if detections
        ]
        records.append(
            {
                "filename": filename,
                "has_waste": "yes" if wastes else "no",
                "wastes": wastes,
                "primary_category": wastes[0]["category"] if wastes else "",
                "total_count": sum(len(item["detections"]) for item in wastes),
            }
        )
    return records


def export_predictions_jsonl(
    *,
    model_path: Path,
    yolo_root: Path,
    split: str,
    conf: float,
    imgsz: int,
    device: str,
    output_path: Path,
) -> Path:
    from ultralytics import YOLO

    image_paths = _image_paths(yolo_root, split)
    model = YOLO(str(model_path))
    results = model.predict(
        source=[str(path) for path in image_paths],
        imgsz=imgsz,
        conf=conf,
        device=device,
        verbose=False,
        stream=True,
    )
    records = _prediction_records_from_results(results, image_paths)
    if len(records) != len(image_paths):
        raise AssertionError(
            f"Expected {len(image_paths)} prediction records for {split}, got {len(records)}"
        )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as fh:
        for record in records:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return output_path


def _write_metrics_csv(metrics: Dict[str, float], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(metrics.keys()))
        writer.writeheader()
        writer.writerow(metrics)


def _metric_value(metrics_obj: object, attr_path: str) -> Optional[float]:
    current = metrics_obj
    for attr in attr_path.split("."):
        current = getattr(current, attr, None)
        if current is None:
            return None
    try:
        return float(current)
    except (TypeError, ValueError):
        return None


def _write_summary(
    *,
    output_path: Path,
    selected_threshold: float,
    yolo_metrics: object,
    repo_metrics: Dict[str, float],
    model_path: Path,
) -> None:
    lines = [
        "# YOLO26 validation_new baseline",
        "",
        f"- Model: `{model_path}`",
        f"- Selected confidence threshold: `{selected_threshold:.2f}`",
        f"- Test images: `{int(repo_metrics.get('n_images', 0))}`",
        "",
        "## Ultralytics test metrics",
        "",
    ]
    for label, attr in [
        ("mAP50-95", "box.map"),
        ("mAP50", "box.map50"),
        ("Precision", "box.mp"),
        ("Recall", "box.mr"),
    ]:
        value = _metric_value(yolo_metrics, attr)
        lines.append(f"- {label}: `{value:.6f}`" if value is not None else f"- {label}: `NA`")

    lines.extend(
        [
            "",
            "## Repo-compatible test metrics",
            "",
            f"- Total F1: `{repo_metrics.get('total_f1', 0.0):.6f}`",
            f"- Total precision: `{repo_metrics.get('total_precision', 0.0):.6f}`",
            f"- Total recall: `{repo_metrics.get('total_recall', 0.0):.6f}`",
            f"- Total count MAE: `{repo_metrics.get('total_count_mae', 0.0):.6f}`",
            f"- Total F1 with litter >= 5: `{repo_metrics.get('total_f1_litter_threshold', 0.0):.6f}`",
            "",
            "## Per-class F1",
            "",
        ]
    )
    for class_name in CLASS_NAMES:
        lines.append(f"- {class_name}: `{repo_metrics.get(f'{class_name}_f1', 0.0):.6f}`")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def evaluate_model(args: argparse.Namespace) -> Path:
    _ensure_ultralytics(args.install_missing)
    from ultralytics import YOLO

    dataset_yaml = args.yolo_root / "dataset.yaml"
    if not dataset_yaml.exists():
        raise FileNotFoundError(f"Dataset YAML does not exist: {dataset_yaml}")
    _load_dataset_yaml(dataset_yaml)

    model_path = args.model_path or (args.yolo_root / "runs" / args.name / "weights" / "best.pt")
    if not model_path.exists():
        raise FileNotFoundError(f"Model checkpoint does not exist: {model_path}")

    eval_dir = args.yolo_root / "eval"
    eval_dir.mkdir(parents=True, exist_ok=True)
    device = select_device(args.device)

    print(f"Running Ultralytics test validation with device={device}")
    model = YOLO(str(model_path))
    yolo_metrics = model.val(
        data=str(dataset_yaml),
        split="test",
        imgsz=args.imgsz,
        batch=args.batch,
        project=str(eval_dir),
        name="test_val",
        plots=True,
        exist_ok=True,
        device=device,
    )

    manual = load_manual_labels(args.manual_labels)
    sweep_rows: List[Dict[str, float]] = []
    best_row: Optional[Dict[str, float]] = None
    for conf in args.thresholds:
        pred_path = eval_dir / f"val_predictions_conf_{conf:.2f}.jsonl"
        export_predictions_jsonl(
            model_path=model_path,
            yolo_root=args.yolo_root,
            split="val",
            conf=conf,
            imgsz=args.imgsz,
            device=device,
            output_path=pred_path,
        )
        metrics = compute_metrics(manual, load_predictions(pred_path), litter_threshold=args.litter_threshold)
        row = {
            "conf": conf,
            "n_images": metrics["n_images"],
            "total_precision": metrics["total_precision"],
            "total_recall": metrics["total_recall"],
            "total_f1": metrics["total_f1"],
            "total_count_mae": metrics["total_count_mae"],
            "total_f1_litter_threshold": metrics["total_f1_litter_threshold"],
        }
        sweep_rows.append(row)
        if best_row is None or (
            row["total_f1"],
            row["total_precision"],
            -row["total_count_mae"],
            -row["conf"],
        ) > (
            best_row["total_f1"],
            best_row["total_precision"],
            -best_row["total_count_mae"],
            -best_row["conf"],
        ):
            best_row = row

    if best_row is None:
        raise RuntimeError("No confidence thresholds were evaluated.")
    selected_threshold = float(best_row["conf"])

    sweep_path = eval_dir / "val_threshold_sweep.csv"
    with sweep_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(sweep_rows[0].keys()))
        writer.writeheader()
        writer.writerows(sweep_rows)
    (eval_dir / "selected_threshold.txt").write_text(f"{selected_threshold:.2f}\n", encoding="utf-8")

    test_predictions = export_predictions_jsonl(
        model_path=model_path,
        yolo_root=args.yolo_root,
        split="test",
        conf=selected_threshold,
        imgsz=args.imgsz,
        device=device,
        output_path=eval_dir / "test_predictions.jsonl",
    )
    test_metrics = compute_metrics(
        manual,
        load_predictions(test_predictions),
        litter_threshold=args.litter_threshold,
    )
    if int(test_metrics.get("n_images", 0)) != 300:
        raise AssertionError(f"Expected 300 matched test images, got {test_metrics.get('n_images')}")
    _write_metrics_csv(test_metrics, eval_dir / "test_metrics.csv")
    _write_summary(
        output_path=eval_dir / "summary.md",
        selected_threshold=selected_threshold,
        yolo_metrics=yolo_metrics,
        repo_metrics=test_metrics,
        model_path=model_path,
    )

    print(f"Selected threshold: {selected_threshold:.2f}")
    print(f"Test metrics: {eval_dir / 'test_metrics.csv'}")
    return eval_dir / "summary.md"


def _add_common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--validation-root", type=Path, default=DEFAULT_VALIDATION_ROOT)
    parser.add_argument("--manual-labels", type=Path, default=DEFAULT_MANUAL_LABELS)
    parser.add_argument("--yolo-root", type=Path, default=DEFAULT_YOLO_ROOT)


def _add_train_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--model", default="yolo26n.pt")
    parser.add_argument("--name", default="yolo26n_100ep")
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--install-missing", action="store_true")


def _add_eval_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--name", default="yolo26n_100ep")
    parser.add_argument("--model-path", type=Path)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--thresholds", type=float, nargs="+", default=DEFAULT_THRESHOLDS)
    parser.add_argument("--litter-threshold", type=int, default=5)
    parser.add_argument("--install-missing", action="store_true")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Prepare, train, and evaluate a YOLO26 baseline for validation_new."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    prepare = subparsers.add_parser("prepare", help="Create the YOLO dataset from Label Studio labels.")
    _add_common_args(prepare)
    prepare.add_argument("--seed", type=int, default=42)

    train = subparsers.add_parser("train", help="Train YOLO26 on the prepared dataset.")
    _add_common_args(train)
    _add_train_args(train)

    evaluate = subparsers.add_parser("evaluate", help="Evaluate a trained YOLO26 checkpoint.")
    _add_common_args(evaluate)
    _add_eval_args(evaluate)

    all_cmd = subparsers.add_parser("all", help="Run prepare, train, and evaluate.")
    _add_common_args(all_cmd)
    _add_train_args(all_cmd)
    all_cmd.add_argument("--thresholds", type=float, nargs="+", default=DEFAULT_THRESHOLDS)
    all_cmd.add_argument("--litter-threshold", type=int, default=5)

    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.command == "prepare":
        prepare_dataset(args)
    elif args.command == "train":
        train_model(args)
    elif args.command == "evaluate":
        evaluate_model(args)
    elif args.command == "all":
        prepare_dataset(args)
        best_pt = train_model(args)
        args.model_path = best_pt
        evaluate_model(args)
    else:
        raise ValueError(f"Unknown command: {args.command}")


if __name__ == "__main__":
    main()
