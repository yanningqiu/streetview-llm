from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class FileCheck:
    path: Path
    label: str
    required: bool = True


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def count_csv_rows(path: Path) -> int:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return max(0, sum(1 for _ in csv.reader(handle)) - 1)


def count_jsonl_rows(path: Path) -> int:
    with path.open("r", encoding="utf-8") as handle:
        return sum(1 for line in handle if line.strip())


def missing_files(checks: Iterable[FileCheck]) -> list[FileCheck]:
    return [check for check in checks if check.required and not check.path.exists()]


def iter_packaged_files(package_root: Path) -> list[Path]:
    excluded_names = {"checksums.sha256", "manifest.csv", ".DS_Store"}
    excluded_parts = {"__pycache__", "outputs"}
    excluded_relpaths = {
        Path("data/provided/spatial/bag/bag_verblijfsobject_centrum.geojson"),
    }
    cache_dir = package_root / "data/cache"
    files: list[Path] = []
    for path in package_root.rglob("*"):
        if not path.is_file():
            continue
        relpath = path.relative_to(package_root)
        if relpath in excluded_relpaths:
            continue
        if path.name in excluded_names or path.name.startswith("._"):
            continue
        if any(part in excluded_parts for part in path.parts):
            continue
        try:
            path.relative_to(cache_dir)
        except ValueError:
            pass
        else:
            continue
        files.append(path)
    return sorted(files)
