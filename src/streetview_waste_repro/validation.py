from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from urllib.parse import unquote


CATEGORIES = ("cardboard", "garbage_bag", "litter", "bulk_waste", "other")


@dataclass
class LabelRecord:
    filename: str
    rel_path: str
    counts: dict[str, int] = field(default_factory=lambda: {cat: 0 for cat in CATEGORIES})

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    @property
    def has_waste(self) -> bool:
        return self.total > 0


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


def _normalize_pred_label(label: str) -> Optional[str]:
    cleaned = str(label or "").strip().lower().replace("-", " ").replace("_", " ")
    if not cleaned:
        return None
    if "cardboard" in cleaned:
        return "cardboard"
    if "garbage" in cleaned:
        return "garbage_bag"
    if "litter" in cleaned:
        return "litter"
    if "bulk" in cleaned:
        return "bulk_waste"
    if "other" in cleaned:
        return "other"
    return None


def _normalized_box_from_manual(value: dict[str, object]) -> tuple[float, float, float, float] | None:
    try:
        x = float(value["x"]) / 100.0
        y = float(value["y"]) / 100.0
        w = float(value["width"]) / 100.0
        h = float(value["height"]) / 100.0
    except (KeyError, TypeError, ValueError):
        return None
    x0 = max(0.0, min(1.0, x))
    y0 = max(0.0, min(1.0, y))
    x1 = max(0.0, min(1.0, x + w))
    y1 = max(0.0, min(1.0, y + h))
    if x0 == x1 or y0 == y1:
        return None
    return x0, y0, x1, y1


def load_manual_labels(path: Path) -> dict[str, LabelRecord]:
    data = json.loads(path.read_text(encoding="utf-8"))
    records: dict[str, LabelRecord] = {}
    for task in data:
        image_url = task.get("data", {}).get("image", "")
        rel_path = _extract_rel_path(image_url)
        filename = Path(rel_path).name
        if not filename:
            continue
        record = records.setdefault(filename, LabelRecord(filename=filename, rel_path=rel_path))
        for ann in task.get("annotations", []):
            for res in ann.get("result", []):
                if res.get("type") != "rectanglelabels":
                    continue
                labels = res.get("value", {}).get("rectanglelabels", [])
                if not labels or not _normalized_box_from_manual(res.get("value", {})):
                    continue
                for label in labels:
                    cat = _normalize_manual_label(label)
                    if cat:
                        record.counts[cat] += 1
    return records


def _count_pred_detections(item: dict[str, object]) -> int:
    detections = item.get("detections")
    if isinstance(detections, list):
        return len(detections)
    if "count" in item:
        try:
            return int(item["count"])
        except (TypeError, ValueError):
            return 0
    return 0


def load_predictions(jsonl_path: Path) -> dict[str, LabelRecord]:
    records: dict[str, LabelRecord] = {}
    with jsonl_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            filename = obj.get("filename", "")
            if not filename or str(filename).startswith("._"):
                continue
            record = records.setdefault(filename, LabelRecord(filename=filename, rel_path=""))
            for item in obj.get("wastes", []) or []:
                cat = _normalize_pred_label(item.get("category"))
                if cat:
                    record.counts[cat] += _count_pred_detections(item)

            if "total_count" in obj:
                try:
                    total = int(float(obj.get("total_count") or 0))
                except (TypeError, ValueError):
                    total = record.total
                if total != record.total:
                    record.counts["other"] += max(0, total - record.total)
    return records


def _safe_div(num: float, denom: float) -> float:
    return num / denom if denom else 0.0


def _has_waste_with_threshold(record: LabelRecord, litter_threshold: int) -> bool:
    for cat, count in record.counts.items():
        if cat == "litter":
            if count >= litter_threshold:
                return True
        elif count > 0:
            return True
    return False


def _confusion() -> dict[str, int]:
    return {"tp": 0, "fp": 0, "fn": 0, "tn": 0}


def _update_confusion(conf: dict[str, int], gt_has: bool, pred_has: bool) -> None:
    if gt_has and pred_has:
        conf["tp"] += 1
    elif gt_has and not pred_has:
        conf["fn"] += 1
    elif not gt_has and pred_has:
        conf["fp"] += 1
    else:
        conf["tn"] += 1


def _precision(conf: dict[str, int]) -> float:
    return _safe_div(conf["tp"], conf["tp"] + conf["fp"])


def _recall(conf: dict[str, int]) -> float:
    return _safe_div(conf["tp"], conf["tp"] + conf["fn"])


def _f1(conf: dict[str, int]) -> float:
    precision = _precision(conf)
    recall = _recall(conf)
    return _safe_div(2 * precision * recall, precision + recall)


def compute_metrics(
    manual: dict[str, LabelRecord],
    preds: dict[str, LabelRecord],
    *,
    litter_threshold: int,
) -> dict[str, float]:
    matched = [name for name in manual if name in preds]
    empty: dict[str, float] = {
        "n_images": 0,
        "binary_accuracy": 0.0,
        "count_mae": 0.0,
        "total_binary_accuracy": 0.0,
        "total_precision": 0.0,
        "total_recall": 0.0,
        "total_f1": 0.0,
        "total_count_mae": 0.0,
        "total_binary_accuracy_litter_threshold": 0.0,
        "total_precision_litter_threshold": 0.0,
        "total_recall_litter_threshold": 0.0,
        "total_f1_litter_threshold": 0.0,
        "manual_positive_rate": 0.0,
        "pred_positive_rate": 0.0,
        "manual_positive_rate_litter_threshold": 0.0,
        "pred_positive_rate_litter_threshold": 0.0,
    }
    for cat in CATEGORIES:
        empty[f"{cat}_binary_accuracy"] = 0.0
        empty[f"{cat}_precision"] = 0.0
        empty[f"{cat}_recall"] = 0.0
        empty[f"{cat}_f1"] = 0.0
        empty[f"{cat}_count_mae"] = 0.0
    empty["litter_binary_accuracy_litter_threshold"] = 0.0
    empty["litter_precision_litter_threshold"] = 0.0
    empty["litter_recall_litter_threshold"] = 0.0
    empty["litter_f1_litter_threshold"] = 0.0
    empty["litter_threshold"] = float(litter_threshold)
    if not matched:
        return empty

    total_abs = 0
    manual_pos = 0
    pred_pos = 0
    manual_pos_thr = 0
    pred_pos_thr = 0
    total_conf = _confusion()
    total_conf_thr = _confusion()
    per_cat_conf = {cat: _confusion() for cat in CATEGORIES}
    litter_conf_thr = _confusion()
    per_cat_abs = {cat: 0 for cat in CATEGORIES}

    for name in matched:
        gt = manual[name]
        pred = preds[name]
        total_abs += abs(gt.total - pred.total)
        _update_confusion(total_conf, gt.has_waste, pred.has_waste)
        manual_pos += int(gt.has_waste)
        pred_pos += int(pred.has_waste)

        gt_has_thr = _has_waste_with_threshold(gt, litter_threshold)
        pred_has_thr = _has_waste_with_threshold(pred, litter_threshold)
        _update_confusion(total_conf_thr, gt_has_thr, pred_has_thr)
        manual_pos_thr += int(gt_has_thr)
        pred_pos_thr += int(pred_has_thr)

        for cat in CATEGORIES:
            gt_count = gt.counts[cat]
            pred_count = pred.counts[cat]
            per_cat_abs[cat] += abs(gt_count - pred_count)
            _update_confusion(per_cat_conf[cat], gt_count >= 1, pred_count >= 1)

        _update_confusion(
            litter_conf_thr,
            gt.counts["litter"] >= litter_threshold,
            pred.counts["litter"] >= litter_threshold,
        )

    n = len(matched)
    metrics = {
        "n_images": float(n),
        "binary_accuracy": _safe_div(total_conf["tp"] + total_conf["tn"], n),
        "count_mae": _safe_div(total_abs, n),
        "total_binary_accuracy": _safe_div(total_conf["tp"] + total_conf["tn"], n),
        "total_tp": float(total_conf["tp"]),
        "total_fp": float(total_conf["fp"]),
        "total_fn": float(total_conf["fn"]),
        "total_tn": float(total_conf["tn"]),
        "total_precision": _precision(total_conf),
        "total_recall": _recall(total_conf),
        "total_f1": _f1(total_conf),
        "total_count_mae": _safe_div(total_abs, n),
        "total_binary_accuracy_litter_threshold": _safe_div(total_conf_thr["tp"] + total_conf_thr["tn"], n),
        "total_tp_litter_threshold": float(total_conf_thr["tp"]),
        "total_fp_litter_threshold": float(total_conf_thr["fp"]),
        "total_fn_litter_threshold": float(total_conf_thr["fn"]),
        "total_tn_litter_threshold": float(total_conf_thr["tn"]),
        "total_precision_litter_threshold": _precision(total_conf_thr),
        "total_recall_litter_threshold": _recall(total_conf_thr),
        "total_f1_litter_threshold": _f1(total_conf_thr),
        "manual_positive_rate": _safe_div(manual_pos, n),
        "pred_positive_rate": _safe_div(pred_pos, n),
        "manual_positive_rate_litter_threshold": _safe_div(manual_pos_thr, n),
        "pred_positive_rate_litter_threshold": _safe_div(pred_pos_thr, n),
        "litter_threshold": float(litter_threshold),
    }
    for cat in CATEGORIES:
        conf = per_cat_conf[cat]
        metrics[f"{cat}_binary_accuracy"] = _safe_div(conf["tp"] + conf["tn"], n)
        metrics[f"{cat}_tp"] = float(conf["tp"])
        metrics[f"{cat}_fp"] = float(conf["fp"])
        metrics[f"{cat}_fn"] = float(conf["fn"])
        metrics[f"{cat}_tn"] = float(conf["tn"])
        metrics[f"{cat}_precision"] = _precision(conf)
        metrics[f"{cat}_recall"] = _recall(conf)
        metrics[f"{cat}_f1"] = _f1(conf)
        metrics[f"{cat}_count_mae"] = _safe_div(per_cat_abs[cat], n)

    metrics["litter_binary_accuracy_litter_threshold"] = _safe_div(litter_conf_thr["tp"] + litter_conf_thr["tn"], n)
    metrics["litter_tp_litter_threshold"] = float(litter_conf_thr["tp"])
    metrics["litter_fp_litter_threshold"] = float(litter_conf_thr["fp"])
    metrics["litter_fn_litter_threshold"] = float(litter_conf_thr["fn"])
    metrics["litter_tn_litter_threshold"] = float(litter_conf_thr["tn"])
    metrics["litter_precision_litter_threshold"] = _precision(litter_conf_thr)
    metrics["litter_recall_litter_threshold"] = _recall(litter_conf_thr)
    metrics["litter_f1_litter_threshold"] = _f1(litter_conf_thr)
    return metrics
