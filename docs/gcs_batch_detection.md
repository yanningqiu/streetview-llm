# GCS-Backed Detection Provenance

The manuscript-scale Gemini detections were produced with a production batch workflow: local crops were uploaded to Google Cloud Storage (GCS), crop URLs were passed to Gemini remote batch jobs with the final prompt, and the final CSV/JSONL outputs were retained.

The standalone reproducibility package does not redistribute raw crops, GCS bucket contents, or remote batch job handles. It does provide:

- `scripts/04_upload_gcs.py` to upload local crops and write a URL manifest;
- `scripts/05_detect.py` to run final-prompt detection on local crops or hosted crop URLs;
- `scripts/05_detect.py --batch` to prepare request/provenance JSONL files for hosted-image batch submission;
- final full-city Gemini detections under `data/provided/detections/full_city/gemini_final/`.

Remote batch submission and polling depend on the user's Google project/API setup. For a self-contained attachment, the provided full-city detections are the reproducible input for the downstream 100 m grid analysis.

## 1. Prerequisites

You need:

- local 640 px crops, for example under `outputs/streetview_download/crops/` or a local full-city crop archive;
- Google Cloud authentication for GCS upload;
- Gemini API access for detection;
- the final prompt in `prompts/final/`.

Authenticate Google Cloud outside the package:

```bash
gcloud auth application-default login
gcloud config set project <project-id>
gcloud storage buckets create gs://<unique-bucket-name> --location=EU
```

Keep API keys in a local dotenv file and do not upload it:

```text
GOOGLE_API_KEY=...
GEMINI_API_KEY=...
Gemini_API_KEY=...
AMS_API_KEY=...
OPENAI_API_KEY=...
```

## 2. Upload Crops To GCS

For a single view:

```bash
python scripts/04_upload_gcs.py \
  --bucket <unique-bucket-name> \
  --source outputs/streetview_download/crops/right90 \
  --prefix ams_amsterdam_centrum/crops/640px/right90 \
  --pattern '[!.]*.jpg' \
  --manifest outputs/gcs/right90_gcs_manifest.csv
```

The manifest contains:

```text
filename,relative_path,gcs_uri,public_url
```

By default, the uploader calls `blob.make_public()` and writes HTTPS `public_url` values. If you manage signed URLs or bucket-level access yourself, use `--no-public --public-url-prefix <https-prefix>`.

## 3. Run Detection With Hosted URLs

Sequential Gemini detection can read hosted crop URLs from the manifest:

```bash
python scripts/05_detect.py \
  --provider google \
  --model gemini-3-flash-preview \
  --env-file ../configs/api_keys.env \
  --prompt-dir prompts/final \
  --image-dir outputs/streetview_download/crops \
  --view right90 \
  --image-url-manifest outputs/gcs/right90_gcs_manifest.csv \
  --image-url-manifest-root outputs/streetview_download/crops/right90 \
  --output-dir outputs/detections/gemini_final/right90
```

If a manifest URL is available, Google detection uses `types.Part.from_uri`; otherwise it sends local image bytes.

## 4. Prepare Batch Request Files

The standalone package can prepare hosted-image request/provenance files:

```bash
python scripts/05_detect.py \
  --provider google \
  --model gemini-3-flash-preview \
  --env-file ../configs/api_keys.env \
  --prompt-dir prompts/final \
  --image-dir outputs/streetview_download/crops \
  --view right90 \
  --image-url-manifest outputs/gcs/right90_gcs_manifest.csv \
  --image-url-manifest-root outputs/streetview_download/crops/right90 \
  --batch \
  --batch-chunk-size 500
```

This writes:

```text
outputs/detections/google/batch/batch_<timestamp>_requests.jsonl
outputs/detections/google/batch/batch_<timestamp>_info.json
```

These files are submission-ready provenance/request files. The standalone package intentionally does not submit or poll remote batch jobs.

## 5. Packaged Production Outputs

The retained full-city Gemini detections are organized by view and year:

```text
data/provided/detections/full_city/gemini_final/left90/year_2016/streetview_waste_labels.csv
data/provided/detections/full_city/gemini_final/left90/year_2016/streetview_waste_labels.jsonl
...
data/provided/detections/full_city/gemini_final/right90/year_2023/streetview_waste_labels.csv
data/provided/detections/full_city/gemini_final/right90/year_2023/streetview_waste_labels.jsonl
```

These files are the inputs used by the packaged downstream 100 m grid reproducibility workflow.

## 6. Common Failure Modes

- `Image URL manifest not found`: check the `--image-url-manifest` path from `reproducibility_package/`.
- Manifest URLs do not match crops: set `--image-url-manifest-root` to the same directory used as `--source` during upload.
- Duplicate filenames in the manifest: use a manifest root that makes `relative_path` unique.
- GCS objects are private: use public HTTPS URLs, signed URLs, or a `--public-url-prefix` that Gemini can access.
- macOS `._*` files appear on external drives: keep `--pattern '[!.]*.jpg'` for GCS upload.
