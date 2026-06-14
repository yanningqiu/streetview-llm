from __future__ import annotations

import argparse
import csv
import mimetypes
import sys
from pathlib import Path
from typing import Iterable

from _bootstrap import bootstrap


def _iter_files(root: Path, pattern: str) -> Iterable[Path]:
    return sorted(
        path
        for path in root.rglob(pattern)
        if path.is_file() and not any(part.startswith(".") for part in path.relative_to(root).parts)
    )


def _guess_content_type(path: Path) -> str:
    mime, _ = mimetypes.guess_type(path.as_posix())
    return mime or "application/octet-stream"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Upload cropped street-view images to Google Cloud Storage and write an image URL manifest."
    )
    parser.add_argument("--bucket", required=True, help="Target GCS bucket name.")
    parser.add_argument("--source", type=Path, default=None, help="Local crop directory to upload.")
    parser.add_argument("--prefix", default="", help="Object prefix inside the bucket.")
    parser.add_argument("--pattern", default="[!.]*.jpg", help="Glob pattern; default skips dot-prefixed sidecar files.")
    parser.add_argument("--manifest", type=Path, default=None, help="Output CSV manifest path.")
    parser.add_argument("--no-public", action="store_true", help="Do not call blob.make_public().")
    parser.add_argument("--public-url-prefix", default=None, help="HTTPS prefix to use when --no-public is set.")
    args = parser.parse_args(argv)

    paths = bootstrap()
    try:
        from google.cloud import storage
    except ImportError as exc:  # pragma: no cover
        raise SystemExit("google-cloud-storage is required for GCS upload. Install the environment in environment.yml.") from exc

    source = (args.source or (paths.package_root / "outputs/smoke_20/crops")).expanduser().resolve()
    if not source.is_dir():
        raise FileNotFoundError(f"Source crop directory not found: {source}")
    files = list(_iter_files(source, args.pattern))
    if not files:
        raise ValueError(f"No files matching pattern {args.pattern!r} under {source}")

    manifest = (args.manifest or (source / "gcs_manifest.csv")).expanduser().resolve()
    manifest.parent.mkdir(parents=True, exist_ok=True)

    client = storage.Client()
    bucket = client.bucket(args.bucket)
    if not bucket.exists():
        raise ValueError(f"GCS bucket not found: {args.bucket}")

    prefix = args.prefix.strip().strip("/")
    rows: list[dict[str, str]] = []
    for path in files:
        rel = path.relative_to(source).as_posix()
        blob_name = f"{prefix}/{rel}" if prefix else rel
        blob = bucket.blob(blob_name)
        blob.upload_from_filename(path, content_type=_guess_content_type(path))
        gcs_uri = f"gs://{args.bucket}/{blob_name}"
        if args.no_public:
            public_url = f"{args.public_url_prefix.rstrip('/')}/{blob_name}" if args.public_url_prefix else gcs_uri
        else:
            blob.make_public()
            public_url = blob.public_url
        rows.append(
            {
                "filename": path.name,
                "relative_path": rel,
                "gcs_uri": gcs_uri,
                "public_url": public_url,
            }
        )

    with manifest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["filename", "relative_path", "gcs_uri", "public_url"])
        writer.writeheader()
        writer.writerows(rows)

    print(f"Uploaded {len(rows)} files from {source} to gs://{args.bucket}/{prefix}")
    print(f"Manifest written to {manifest}")
    if args.no_public and not args.public_url_prefix:
        print("Warning: manifest public_url values are gs:// URIs because --no-public was used without --public-url-prefix.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
