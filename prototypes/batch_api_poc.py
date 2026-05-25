"""
Phase 3 - Task 6: Batch API POC — Image Generation

Validates whether gemini-2.5-flash-image supports Vertex AI Batch API (Budget mode).
Budget mode = 50% cheaper, async (results in ~hours instead of seconds).

What this POC tests:
  1. Can gemini-2.5-flash-image be submitted as a Batch API job?
  2. Does the output contain inline image data or GCS URIs?
  3. How long does a 4-image batch job take end-to-end?

Usage:
    python prototypes/batch_api_poc.py
    python prototypes/batch_api_poc.py --bucket my-other-bucket

Requires:
    .env with GCP_BATCH_PROJECT, GCP_BATCH_CREDENTIALS, GCS_BATCH_BUCKET
    pip install python-dotenv google-cloud-aiplatform google-cloud-storage
"""

import argparse
import base64
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# Dependency check
# ---------------------------------------------------------------------------
_missing: list[str] = []
try:
    from dotenv import load_dotenv
except ImportError:
    _missing.append("python-dotenv")
try:
    from google.cloud import storage as gcs
    from google.oauth2 import service_account
except ImportError:
    _missing.append("google-cloud-storage")
try:
    import vertexai
    from vertexai.preview.batch_prediction import BatchPredictionJob
except ImportError:
    _missing.append("google-cloud-aiplatform")

if _missing:
    print(f"ERROR: Missing packages: {', '.join(_missing)}")
    print(f"  pip install {' '.join(_missing)}")
    sys.exit(1)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parent.parent

MODEL_IMAGE = "gemini-2.5-flash-image"

POLL_INTERVAL_SEC = 30
POLL_TIMEOUT_SEC = 30 * 60  # 30 minutes

MIME_MAP = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}

IMAGE_PROMPT = (
    "Generate a professional e-commerce product photograph of this EXACT item. "
    "Requirements: pure white background (#FFFFFF), product centered and filling 80% of frame, "
    "no shadows, no text, no watermarks, no borders. "
    "Match the exact product colors, design, and details from the reference images. "
    "Square 1024x1024 format."
)


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

def _load_env() -> tuple[str, str, str]:
    load_dotenv(REPO_ROOT / ".env")
    project = os.environ.get("GCP_BATCH_PROJECT", "").strip()
    location = os.environ.get("VERTEX_AI_LOCATION", "us-central1").strip()
    key_file = os.environ.get("GCP_BATCH_CREDENTIALS", "").strip()

    if not project:
        print("ERROR: GCP_BATCH_PROJECT not set in .env")
        sys.exit(1)
    if not key_file or not Path(key_file).exists():
        print(f"ERROR: GCP_BATCH_CREDENTIALS not found: {key_file!r}")
        sys.exit(1)

    return project, location, key_file


def _get_credentials(key_file: str):
    return service_account.Credentials.from_service_account_file(
        key_file,
        scopes=["https://www.googleapis.com/auth/cloud-platform"],
    )


def _init_clients(project: str, location: str, credentials) -> gcs.Client:
    gcs_client = gcs.Client(project=project, credentials=credentials)
    vertexai.init(project=project, location=location, credentials=credentials)
    return gcs_client


# ---------------------------------------------------------------------------
# GCS helpers
# ---------------------------------------------------------------------------

def _upload_jsonl(gcs_client: gcs.Client, bucket_name: str, blob_name: str, rows: list[dict]) -> str:
    content = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows)
    bucket = gcs_client.bucket(bucket_name)
    blob = bucket.blob(blob_name)
    blob.upload_from_string(content, content_type="application/jsonl")
    uri = f"gs://{bucket_name}/{blob_name}"
    print(f"  Uploaded {len(rows)} request(s) -> {uri}")
    return uri


def _list_output_blobs(gcs_client: gcs.Client, bucket_name: str, prefix: str) -> list:
    bucket = gcs_client.bucket(bucket_name)
    clean_prefix = prefix.replace(f"gs://{bucket_name}/", "")
    return list(bucket.list_blobs(prefix=clean_prefix))


# ---------------------------------------------------------------------------
# Build JSONL requests from sample_data products
# ---------------------------------------------------------------------------

def _get_reference_images(product_folder: Path) -> list[tuple[str, str]]:
    images: list[tuple[str, str]] = []
    for ext, mime in MIME_MAP.items():
        for p in sorted(product_folder.glob(f"*{ext}")):
            data = base64.b64encode(p.read_bytes()).decode()
            images.append((mime, data))
            if len(images) >= 4:
                return images
    return images


def _build_image_rows(sample_dir: Path) -> tuple[list[dict], list[str]]:
    rows: list[dict] = []
    product_names: list[str] = []

    product_folders = sorted([
        d for d in sample_dir.iterdir()
        if d.is_dir() and d.name.startswith("product")
    ])

    if not product_folders:
        print(f"  ERROR: No product folders found in {sample_dir}")
        return [], []

    for folder in product_folders:
        ref_images = _get_reference_images(folder)
        if not ref_images:
            print(f"  WARNING: No images in {folder.name}, skipping.")
            continue

        parts = [{"inlineData": {"mimeType": mime, "data": data}} for mime, data in ref_images]
        parts.append({"text": IMAGE_PROMPT})

        rows.append({
            "request": {
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
            }
        })
        product_names.append(folder.name)
        print(f"  {folder.name}: {len(ref_images)} reference image(s)")

    return rows, product_names


# ---------------------------------------------------------------------------
# Job submission and polling
# ---------------------------------------------------------------------------

def _submit_job(input_uri: str, output_prefix: str, display_name: str) -> BatchPredictionJob:
    print(f"  Model  : {MODEL_IMAGE}")
    print(f"  Input  : {input_uri}")
    print(f"  Output : {output_prefix}")

    job = BatchPredictionJob.submit(
        source_model=MODEL_IMAGE,
        input_dataset=input_uri,
        output_uri_prefix=output_prefix,
    )
    print(f"  Job ID : {job.name}")
    return job


def _poll_job(job: BatchPredictionJob) -> bool:
    print(f"\n  Polling every {POLL_INTERVAL_SEC}s (timeout: {POLL_TIMEOUT_SEC // 60} min)...")
    start = time.time()

    while True:
        elapsed = int(time.time() - start)
        if elapsed > POLL_TIMEOUT_SEC:
            print(f"  TIMEOUT after {POLL_TIMEOUT_SEC // 60} minutes.")
            print(f"  Job is still running: {job.name}")
            return False

        job.refresh()
        state = job.state.name if hasattr(job.state, "name") else str(job.state)
        ts = datetime.now().strftime("%H:%M:%S")
        print(f"  [{ts}] {state}  (elapsed: {elapsed}s)")

        if "SUCCEEDED" in state:
            return True
        if any(x in state for x in ("FAILED", "CANCELLED", "ERROR")):
            err = getattr(job, "error", None)
            print(f"  Job ended: {state}")
            if err:
                print(f"  Error detail: {err}")
            return False

        time.sleep(POLL_INTERVAL_SEC)


# ---------------------------------------------------------------------------
# Parse and save results
# ---------------------------------------------------------------------------

def _save_results(gcs_client: gcs.Client, bucket_name: str, out_prefix: str,
                  product_names: list[str], ts: str) -> bool:
    blobs = _list_output_blobs(gcs_client, bucket_name, out_prefix)
    raw_results: list[dict] = []

    for blob in blobs:
        if blob.name.endswith(".jsonl"):
            for line in blob.download_as_text().splitlines():
                if line.strip():
                    raw_results.append(json.loads(line))

    if not raw_results:
        print("  WARNING: No output JSONL files found in GCS.")
        return False

    print(f"  Got {len(raw_results)} result(s)")

    out_dir = REPO_ROOT / f"output/batch_test/images_{ts}"
    out_dir.mkdir(parents=True, exist_ok=True)

    summary = []
    for i, result in enumerate(raw_results):
        name = product_names[i] if i < len(product_names) else f"product_{i+1}"
        try:
            parts = result["response"]["candidates"][0]["content"]["parts"]
            finish = result["response"]["candidates"][0].get("finishReason", "UNKNOWN")
            saved = False
            for part in parts:
                if "inlineData" in part:
                    img_bytes = base64.b64decode(part["inlineData"]["data"])
                    out_path = out_dir / f"{name.replace(' ', '_')}.jpg"
                    out_path.write_bytes(img_bytes)
                    size_kb = len(img_bytes) // 1024
                    print(f"  [{name}] OK - {size_kb} KB -> {out_path.name}")
                    summary.append({"product": name, "status": "ok", "file": str(out_path), "size_kb": size_kb})
                    saved = True
                    break
            if not saved:
                texts = [p.get("text", "") for p in parts if "text" in p]
                text_preview = " ".join(texts)[:200]
                print(f"  [{name}] No image data in response (finish={finish}). Text: {text_preview!r}")
                summary.append({"product": name, "status": "no_image", "finish": finish, "text": text_preview})
        except Exception as e:
            print(f"  [{name}] ERROR parsing result: {e}")
            summary.append({"product": name, "status": "error", "error": str(e)})

    summary_path = REPO_ROOT / f"output/batch_test/image_summary_{ts}.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\n  Images -> output/batch_test/images_{ts}/")
    print(f"  Summary -> output/batch_test/image_summary_{ts}.json")

    ok_count = sum(1 for r in summary if r["status"] == "ok")
    print(f"\n  Result: {ok_count}/{len(raw_results)} images saved successfully")
    return ok_count > 0


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Batch API POC — Image Generation (Phase 3 Task 6)")
    parser.add_argument("--bucket", default=None, help="GCS bucket (overrides GCS_BATCH_BUCKET in .env)")
    args = parser.parse_args()

    project, location, key_file = _load_env()
    bucket_name = args.bucket or os.environ.get("GCS_BATCH_BUCKET", "").strip()
    if not bucket_name:
        print("ERROR: --bucket required or set GCS_BATCH_BUCKET in .env")
        sys.exit(1)

    print("=" * 60)
    print("Batch API POC - Image Generation (gemini-2.5-flash-image)")
    print("=" * 60)
    print(f"  Project  : {project}")
    print(f"  Location : {location}")
    print(f"  Bucket   : {bucket_name}")

    credentials = _get_credentials(key_file)
    gcs_client = _init_clients(project, location, credentials)

    sample_dir = REPO_ROOT / "sample_data"
    print(f"\n  Building requests from {sample_dir} ...")
    rows, product_names = _build_image_rows(sample_dir)

    if not rows:
        print("ERROR: No image requests could be built.")
        sys.exit(1)

    print(f"  Total requests: {len(rows)}")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    input_blob = f"batch_poc/image_{ts}/input.jsonl"
    output_prefix = f"gs://{bucket_name}/batch_poc/image_{ts}/output/"

    input_uri = _upload_jsonl(gcs_client, bucket_name, input_blob, rows)

    print("\n  Submitting batch job...")
    try:
        job = _submit_job(input_uri, output_prefix, f"image-poc-{ts}")
    except Exception as e:
        print(f"\n  ERROR submitting job: {e}")
        print("\n  FINDING: gemini-2.5-flash-image may not support Batch API.")
        print("  This means Budget mode for image generation is NOT available.")
        print("  Image generation must use the standard real-time API only.")
        sys.exit(1)

    success = _poll_job(job)
    if not success:
        print("  Job did not complete successfully.")
        sys.exit(1)

    print("\n  Downloading results...")
    out_prefix = f"batch_poc/image_{ts}/output/"
    ok = _save_results(gcs_client, bucket_name, out_prefix, product_names, ts)

    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"  Batch API supported : YES")
    print(f"  Images saved        : {'YES' if ok else 'NO - check output above'}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
