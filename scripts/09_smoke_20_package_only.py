from __future__ import annotations

import sys
from pathlib import Path


def main() -> int:
    package_root = Path(__file__).resolve().parents[1]
    src = package_root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))

    from streetview_waste_repro.package_smoke import main as smoke_main

    return int(smoke_main())


if __name__ == "__main__":
    raise SystemExit(main())

