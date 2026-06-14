from __future__ import annotations

import argparse
import base64
import csv
import json
import mimetypes
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from _bootstrap import bootstrap


CATEGORIES = ("cardboard", "garbage_bag", "litter", "bulk_waste", "other")
CSV_FIELDNAMES = [
    "filename",
    "task_id",
    "pano_id",
    "view",
    "year",
    "has_waste",
    "total_count",
    "primary_category",
    "waste_items",
    "cardboard",
    "garbage_bag",
    "litter",
    "bulk_waste",
    "other",
    "error",
]
TASK_ID_PATTERN = re.compile(r"^[A-Z]{3}[0-9A-Z-]+$")


def _load_env_file(path: Path | None) -> None:
    if path is None or not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _default_env_file(paths) -> Path | None:
    for candidate in (
        paths.package_root / ".env",
        paths.package_root / "configs/api_keys.env",
        paths.repo_root / "configs/api_keys.env",
        paths.repo_root / ".env",
    ):
        if candidate.exists():
            return candidate
    return None


def _env_value(*names: str) -> str | None:
    for name in names:
        value = os.getenv(name)
        if value:
            return value
    lowered = {name.lower() for name in names}
    for key, value in os.environ.items():
        if key.lower() in lowered and value:
            return value
    return None


def _read_prompt(prompt_dir: Path) -> tuple[str, str, dict[str, Any]]:
    system_prompt = (prompt_dir / "system_prompt.txt").read_text(encoding="utf-8").strip()
    user_prompt = (prompt_dir / "user_prompt.txt").read_text(encoding="utf-8").strip()
    schema = json.loads((prompt_dir / "schema.json").read_text(encoding="utf-8"))
    return system_prompt, user_prompt, schema


def _json_from_text(text: str) -> dict[str, Any]:
    try:
        return json.loads(text)
    except Exception:
        pass
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise ValueError(f"Model response did not contain JSON: {text[:200]}")
    return json.loads(match.group(0))


def _sanitize_google_schema(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _sanitize_google_schema(subvalue) for key, subvalue in value.items() if key != "additionalProperties"}
    if isinstance(value, list):
        return [_sanitize_google_schema(item) for item in value]
    return value


def _schema_body(schema: dict[str, Any]) -> dict[str, Any]:
    body = schema.get("schema", schema) if isinstance(schema, dict) else schema
    return _sanitize_google_schema(body)


def _normalize_category(label: str) -> str | None:
    cleaned = str(label or "").strip().lower().replace("-", " ").replace("_", " ")
    if "cardboard" in cleaned:
        return "cardboard"
    if "garbage" in cleaned:
        return "garbage_bag"
    if "litter" in cleaned:
        return "litter"
    if "bulk" in cleaned or "bulky" in cleaned:
        return "bulk_waste"
    if "other" in cleaned:
        return "other"
    return None


def _counts_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    counts = {cat: 0 for cat in CATEGORIES}
    detections = payload.get("detections") or []
    if isinstance(detections, list):
        for item in detections:
            if not isinstance(item, dict):
                continue
            cat = _normalize_category(str(item.get("category", "")))
            if cat:
                counts[cat] += 1
    total = int(sum(counts.values()))
    primary = max(counts, key=lambda key: counts[key]) if total else ""
    return {
        "has_waste": bool(payload.get("has_waste", total > 0)),
        "total_count": total,
        "primary_category": primary,
        "waste_items": json.dumps(detections if isinstance(detections, list) else [], ensure_ascii=False),
        **counts,
    }


def _is_hidden(path: Path, root: Path) -> bool:
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        parts = path.parts
    return any(part.startswith(".") for part in parts)


def _year_slug(value: str) -> str:
    text = str(value).strip()
    return text if text.startswith("year_") else f"year_{text}"


def _iter_images(image_dir: Path, pattern: str, view: str | None, years: list[str] | None) -> list[Path]:
    root = image_dir / view if view and (image_dir / view).is_dir() else image_dir
    regex = re.compile(pattern, re.IGNORECASE)
    year_slugs = {_year_slug(year) for year in years or []}
    images: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file() or _is_hidden(path, root) or not regex.match(path.name):
            continue
        parts = set(path.parts)
        if year_slugs and not parts.intersection(year_slugs):
            continue
        images.append(path)
    return sorted(images)


def _task_id(path: Path) -> str:
    for part in reversed(path.parts[:-1]):
        if TASK_ID_PATTERN.match(part):
            return part
    return ""


def _pano_stub(filename: str) -> str:
    stem = filename.rsplit(".", 1)[0]
    match = re.search(r"(pano_[^_]+_[^_]+)", stem)
    return match.group(1) if match else stem


def _view_year(path: Path) -> tuple[str, str]:
    view = ""
    year = ""
    for part in path.parts:
        if part in {"forward", "left90", "right90", "back"}:
            view = part
        if part.startswith("year_"):
            year = part
    return view, year


def _data_url(path: Path) -> str:
    mime, _ = mimetypes.guess_type(path.name)
    mime = mime or "image/jpeg"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _load_url_lookup(manifest: Path | None, manifest_root: Path, provider: str) -> Callable[[Path], str | None] | None:
    if manifest is None:
        return None
    if not manifest.exists():
        raise FileNotFoundError(f"Image URL manifest not found: {manifest}")
    fields = ("public_url", "url", "image_url", "gcs_uri", "gs_uri", "file_uri") if provider == "google" else ("public_url", "url", "image_url")
    by_name: dict[str, str] = {}
    by_rel: dict[str, str] = {}
    duplicate_names: set[str] = set()

    with manifest.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            url = next((str(row.get(field, "")).strip() for field in fields if str(row.get(field, "")).strip()), "")
            if not url:
                continue
            name = str(row.get("filename") or row.get("name") or "").strip()
            if name:
                if name in by_name:
                    duplicate_names.add(name)
                else:
                    by_name[name] = url
            rel = str(row.get("relative_path") or row.get("path") or row.get("relative") or "").strip()
            if rel:
                by_rel.setdefault(rel.replace("\\", "/"), url)

    root = manifest_root.expanduser().resolve()

    def lookup(path: Path) -> str | None:
        try:
            rel = path.expanduser().resolve().relative_to(root).as_posix()
        except ValueError:
            rel = ""
        if rel and rel in by_rel:
            return by_rel[rel]
        if path.name not in duplicate_names:
            return by_name.get(path.name)
        return None

    return lookup


def _classify_google(image_path: Path, url: str | None, prompt_dir: Path, model: str, temperature: float | None) -> dict[str, Any]:
    key = _env_value("GOOGLE_API_KEY", "GEMINI_API_KEY", "Gemini_API_KEY")
    if not key:
        raise RuntimeError("Missing GOOGLE_API_KEY or GEMINI_API_KEY/Gemini_API_KEY.")
    from google import genai
    from google.genai import types

    system_prompt, user_prompt, schema = _read_prompt(prompt_dir)
    mime, _ = mimetypes.guess_type(image_path.name)
    mime = mime or "image/jpeg"
    image_part = types.Part.from_uri(file_uri=url, mime_type=mime) if url else types.Part.from_bytes(data=image_path.read_bytes(), mime_type=mime)
    config: dict[str, Any] = {
        "system_instruction": system_prompt,
        "response_mime_type": "application/json",
        "response_schema": _schema_body(schema),
    }
    if temperature is not None:
        config["temperature"] = temperature
    client = genai.Client(api_key=key)
    response = client.models.generate_content(
        model=model,
        contents=[user_prompt, image_part],
        config=types.GenerateContentConfig(**config),
    )
    return _json_from_text(response.text or "")


def _classify_openai(image_path: Path, url: str | None, prompt_dir: Path, model: str, temperature: float | None) -> dict[str, Any]:
    key = _env_value("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("Missing OPENAI_API_KEY.")
    from openai import OpenAI

    system_prompt, user_prompt, _schema = _read_prompt(prompt_dir)
    image_url = url if url and url.lower().startswith(("http://", "https://", "data:")) else _data_url(image_path)
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": [{"type": "text", "text": user_prompt}, {"type": "image_url", "image_url": {"url": image_url}}]},
        ],
        "response_format": {"type": "json_object"},
    }
    if temperature is not None:
        kwargs["temperature"] = temperature
    response = OpenAI(api_key=key).chat.completions.create(**kwargs)
    return _json_from_text(response.choices[0].message.content or "")


def _ensure_csv(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with path.open("w", encoding="utf-8", newline="") as handle:
            csv.DictWriter(handle, fieldnames=CSV_FIELDNAMES).writeheader()


def _already_classified(path: Path) -> set[str]:
    if not path.exists():
        return set()
    with path.open("r", encoding="utf-8", newline="") as handle:
        return {row["filename"] for row in csv.DictReader(handle) if row.get("filename") and not row.get("error")}


def _prepare_batch(images: list[Path], lookup: Callable[[Path], str | None] | None, output_dir: Path, provider: str, model: str, prompt_dir: Path) -> Path:
    batch_dir = output_dir / "batch"
    batch_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%S")
    request_path = batch_dir / f"batch_{stamp}_requests.jsonl"
    info_path = batch_dir / f"batch_{stamp}_info.json"
    with request_path.open("w", encoding="utf-8") as handle:
        for idx, path in enumerate(images, start=1):
            handle.write(
                json.dumps(
                    {
                        "custom_id": f"{idx:06d}:{path.name}",
                        "filename": path.name,
                        "local_path": str(path),
                        "image_url": lookup(path) if lookup else "",
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    info_path.write_text(
        json.dumps(
            {
                "created_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                "provider": provider,
                "model": model,
                "prompt_dir": str(prompt_dir),
                "image_count": len(images),
                "request_file": str(request_path),
                "note": "Standalone package batch-preparation file. Remote batch submission is documented as production provenance; provided final detections are packaged under data/provided/detections/.",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return info_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Standalone final-prompt detection for local crops or GCS-hosted crop URLs.")
    parser.add_argument("--image-dir", type=Path, required=True, help="Crop directory to classify.")
    parser.add_argument("--provider", choices=["google", "openai"], default="google")
    parser.add_argument("--model", default=None)
    parser.add_argument("--prompt-dir", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--csv-out", type=Path, default=None)
    parser.add_argument("--jsonl-out", type=Path, default=None)
    parser.add_argument("--env-file", type=Path, default=None)
    parser.add_argument("--temperature", type=float, default=None)
    parser.add_argument("--view", choices=["forward", "left90", "right90", "back"], default=None)
    parser.add_argument("--year", action="append", default=None)
    parser.add_argument("--pattern", default=r".+\.jpg$")
    parser.add_argument("--image-url-manifest", type=Path, default=None)
    parser.add_argument("--image-url-manifest-root", type=Path, default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--reprocess", action="store_true")
    parser.add_argument("--batch", action="store_true", help="Prepare hosted-image batch request/provenance files without submitting remote jobs.")
    parser.add_argument("--batch-no-wait", action="store_true", help="Accepted for compatibility; standalone batch mode only prepares files.")
    parser.add_argument("--batch-chunk-size", type=int, default=500, help="Recorded for provenance in standalone batch-preparation mode.")
    args = parser.parse_args(argv)

    paths = bootstrap()
    prompt_dir = (args.prompt_dir or paths.prompt_dir).expanduser().resolve()
    env_file = args.env_file or _default_env_file(paths)
    _load_env_file(env_file.expanduser().resolve() if env_file else None)

    model = args.model or ("gemini-3-flash-preview" if args.provider == "google" else "gpt-5-mini")
    image_dir = args.image_dir.expanduser().resolve()
    images = _iter_images(image_dir, args.pattern, args.view, args.year)
    if args.limit is not None:
        images = images[: max(0, args.limit)]
    if not images:
        raise FileNotFoundError(f"No images matching {args.pattern!r} under {image_dir}")

    output_dir = (args.output_dir or (paths.package_root / "outputs/detections" / args.provider)).expanduser().resolve()
    csv_path = (args.csv_out or (output_dir / "streetview_waste_labels.csv")).expanduser().resolve()
    jsonl_path = (args.jsonl_out or (output_dir / "streetview_waste_labels.jsonl")).expanduser().resolve()
    manifest_root = (args.image_url_manifest_root or (image_dir / args.view if args.view and (image_dir / args.view).is_dir() else image_dir)).expanduser().resolve()
    lookup = _load_url_lookup(args.image_url_manifest.expanduser().resolve() if args.image_url_manifest else None, manifest_root, args.provider)

    if args.batch:
        info_path = _prepare_batch(images, lookup, output_dir, args.provider, model, prompt_dir)
        print(f"Prepared standalone batch request/provenance files for {len(images)} images.")
        print(f"Info: {info_path}")
        return 0

    _ensure_csv(csv_path)
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    done = set() if args.reprocess else _already_classified(csv_path)
    todo = [path for path in images if path.name not in done]
    print(f"Discovered images: {len(images)}")
    print(f"Already classified: {len(done)}")
    print(f"Processing now: {len(todo)}")

    with csv_path.open("a", encoding="utf-8", newline="") as csv_handle, jsonl_path.open("a", encoding="utf-8") as jsonl_handle:
        writer = csv.DictWriter(csv_handle, fieldnames=CSV_FIELDNAMES)
        for idx, image_path in enumerate(todo, start=1):
            url = lookup(image_path) if lookup else None
            try:
                if args.provider == "google":
                    payload = _classify_google(image_path, url, prompt_dir, model, args.temperature)
                else:
                    payload = _classify_openai(image_path, url, prompt_dir, model, args.temperature)
                parsed = _counts_from_payload(payload)
                error = ""
            except Exception as exc:
                payload = {}
                parsed = {"has_waste": False, "total_count": 0, "primary_category": "", "waste_items": "[]", **{cat: 0 for cat in CATEGORIES}}
                error = f"{type(exc).__name__}: {exc}"
            task_id = _task_id(image_path)
            pano_id = f"{task_id}_{_pano_stub(image_path.name)}" if task_id else _pano_stub(image_path.name)
            view, year = _view_year(image_path)
            row = {
                "filename": image_path.name,
                "task_id": task_id,
                "pano_id": pano_id,
                "view": view,
                "year": year,
                **parsed,
                "has_waste": str(bool(parsed["has_waste"])).lower(),
                "error": error,
            }
            writer.writerow(row)
            jsonl_handle.write(json.dumps({**row, "raw_response": payload}, ensure_ascii=False) + "\n")
            status = f"[{idx}/{len(todo)}] {image_path.name}: total={row['total_count']}"
            if error:
                status += f" error={error}"
            print(status)
            time.sleep(0.2)

    print(f"CSV: {csv_path}")
    print(f"JSONL: {jsonl_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
