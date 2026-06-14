from __future__ import annotations

import argparse
import json
import random
import shutil
from pathlib import Path

from _bootstrap import bootstrap


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Create a fixed validation-image sample manifest, optionally copying local crops when available."
    )
    parser.add_argument("--sample-size", type=int, default=24)
    parser.add_argument("--seed", type=int, default=20260603)
    parser.add_argument("--views", nargs="+", default=["left90", "right90"])
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--source-dir", type=Path, default=None, help="Optional local validation_new/crops/640px directory.")
    parser.add_argument("--copy-images", action="store_true", help="Copy images from --source-dir into the output directory.")
    args = parser.parse_args(argv)

    paths = bootstrap()
    output_dir = args.output_dir or (paths.package_root / "outputs/validation_image_sample")
    output_dir.mkdir(parents=True, exist_ok=True)

    labels_path = paths.provided_data / "validation/ai_detection/gemini_final/combined/streetview_waste_labels.jsonl"
    candidates: list[dict[str, str]] = []
    with labels_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            item = json.loads(line)
            view = str(item.get("view", ""))
            if view and view not in args.views:
                continue
            candidates.append(
                {
                    "filename": str(item.get("filename", "")),
                    "task_id": str(item.get("task_id", "")),
                    "pano_id": str(item.get("pano_id", "")),
                    "view": view,
                    "year": str(item.get("year", "")),
                }
            )
    if not candidates:
        raise RuntimeError(f"No validation candidates found in {labels_path}")

    rng = random.Random(int(args.seed))
    selected = candidates[:]
    rng.shuffle(selected)
    selected = selected[: max(1, int(args.sample_size))]

    copied = 0
    if args.copy_images:
        if args.source_dir is None:
            raise ValueError("--copy-images requires --source-dir")
        source_dir = args.source_dir.expanduser().resolve()
        for item in selected:
            matches = list(source_dir.rglob(item["filename"]))
            if not matches:
                item["copied_path"] = ""
                continue
            target = output_dir / "images" / item["view"] / item["year"] / matches[0].name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(matches[0], target)
            item["copied_path"] = str(target)
            copied += 1

    manifest = output_dir / "validation_image_sample_manifest.csv"
    import pandas as pd

    pd.DataFrame(selected).to_csv(manifest, index=False)
    print(f"Sample manifest: {manifest}")
    if args.copy_images:
        print(f"Copied images: {copied}/{len(selected)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
