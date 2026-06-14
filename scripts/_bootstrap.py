from __future__ import annotations

from pathlib import Path


def bootstrap():
    import sys

    package_root = Path(__file__).resolve().parents[1]
    src = package_root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))
    from streetview_waste_repro import default_paths, ensure_repo_imports

    paths = default_paths(package_root)
    ensure_repo_imports(paths)
    return paths
