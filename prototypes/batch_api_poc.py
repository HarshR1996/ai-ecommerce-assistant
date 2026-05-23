"""
Phase 3 - Task 6: Batch API POC

Tests Vertex AI Gemini Batch API for Budget mode (50% cheaper than standard).
Submits a JSONL file to GCS, submits a batch prediction job, polls until done,
downloads and parses results.

Key unknowns this POC validates:
  1. Does gemini-2.5-flash-image support Batch API?
  2. What is the correct JSONL format for image generation requests?
  3. Realistic turnaround time for small batch jobs?
  4. Does output contain inline base64 image data or GCS URIs?

Modes:
    listing  — text generation batch (gemini-2.5-flash)
    image    — image generation batch (gemini-2.5-flash-image)
    both     — listing first, then image (default)

Usage:
    python prototypes/batch_api_poc.py
    python prototypes/batch_api_poc.py --mode listing
    python prototypes/batch_api_poc.py --bucket my-other-bucket --mode image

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

MODEL_LISTING = "gemini-2.5-flash"
MODEL_IMAGE = "gemini-2.5-flash-image"

POLL_INTERVAL_SEC = 30
POLL_TIMEOUT_SEC = 30 * 60  # 30 minutes max for POC

MIME_MAP = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}

# ---------------------------------------------------------------------------
# 3 simple listing requests for the batch test
# ---------------------------------------------------------------------------
LISTING_REQUESTS = [
    {
        "id": "silver_watch",
        "prompt": (
            "Generate a Meesho product listing JSON for a silver analog wristwatch "
            "with genuine leather strap, chronograph function, and water resistance. "
            "Output ONLY valid JSON with keys: product_name, description (max 200 chars), "
            "key_features (list of 3 strings), target_audience."
        ),
    },
    {
        "id": "blue_tshirt",
        "prompt": (
            "Generate a Meesho product listing JSON for a blue round-neck cotton t-shirt for men, "
            "available in sizes S to XXL. "
            "Output ONLY valid JSON with keys: product_name, description (max 200 chars), "
            "key_features (list of 3 strings), target_audience."
        ),
    },
    {
        "id": "red_mug",
        "prompt": (
            "Generate a Meesho product listing JSON for a red ceramic coffee mug with handle, "
            "350ml capacity, microwave-safe. "
            "Output ONLY valid JSON with keys: product_name, description (max 200 chars), "
            "key_features (list of 3 strings), target_audience."
        ),
    },
]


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
        print(f"ERROR: GCP_BATCH_CREDENTIALS not set or file not found: {key_file!r}")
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
    return list(bucket.list_blobs(prefix=prefix.replace(f"gs://{bucket_name}/", "")))


def _download_blob_text(blob) -> str:
    return blob.download_as_text()


# ---------------------------------------------------------------------------
# Job helpers
# ---------------------------------------------------------------------------

def _submit_job(input_uri: str, output_prefix: str, model: str, display_name: str) -> BatchPredictionJob:
    print(f"  Model  : {model}")
    print(f"  Input  : {input_uri}")
    print(f"  Output : {output_prefix}")

    job = BatchPredictionJob.submit(
        source_model=model,
        input_dataset=input_uri,
        output_uri_prefix=output_prefix,
    )
    print(f"  Job    : {job.name}")
    return job


def _poll_job(job: BatchPredictionJob) -> bool:
    print(f"\n  Polling every {POLL_INTERVAL_SEC}s (timeout: {POLL_TIMEOUT_SEC // 60} min)...")
    start = time.time()

    while True:
        elapsed = int(time.time() - start)
        if elapsed > POLL_TIMEOUT_SEC:
            print(f"  TIMEOUT after {POLL_TIMEOUT_SEC // 60} minutes. Job is still running.")
            print(f"  Job name: {job.name}")
            return False

        job.refresh()
        state = job.state.name if hasattr(job.state, "name") else str(job.state)
        ts = datetime.now().strftime("%H:%M:%S")
        print(f"  [{ts}] {state}  (elapsed: {elapsed}s)")

        if "SUCCEEDED" in state:
            return True
        if any(x in state for x in ("FAILED", "CANCELLED", "ERROR")):
            err = getattr(job, "error", None)
            print(f"  Job ended with state: {state}")
            if err:
                print(f"  Error: {err}")
            return False

        time.sleep(POLL_INTERVAL_SEC)


# ---------------------------------------------------------------------------
# Listing batch
# ---------------------------------------------------------------------------

def _build_listing_rows() -> list[dict]:
    rows = []
    for req in LISTING_REQUESTS:
        rows.append({
            "request": {
                "contents": [{"role": "user", "parts": [{"text": req["prompt"]}]}],
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": 1024},
            }
        })
    return rows


def _parse_listing_results(raw_results: list[dict]) -> list[dict]:
    parsed = []
    for i, result in enumerate(raw_results):
        req_id = LISTING_REQUESTS[i]["id"] if i < len(LISTING_REQUESTS) else f"item_{i}"
        try:
            text = result["response"]["candidates"][0]["content"]["parts"][0]["text"]
            # Strip markdown code fences if present
            clean = text.strip()
            if "```" in clean:
                segments = clean.split("```")
                # Take the segment after the opening fence
                for seg in segments[1:]:
                    seg = seg.strip()
                    if seg.startswith("json"):
                        seg = seg[4:].strip()
                    if seg:
                        clean = seg
                        break
            # Extract first complete JSON object from the text
            brace_start = clean.find("{")
            if brace_start != -1:
                clean = clean[brace_start:]
            data = json.loads(clean.strip())
            parsed.append({"id": req_id, "status": "ok", "data": data})
            print(f"    [{req_id}] OK - product_name: {data.get('product_name', '?')!r}")
        except Exception as e:
            raw_preview = str(result)[:300]
            parsed.append({"id": req_id, "status": "error", "error": str(e), "raw": raw_preview})
            print(f"    [{req_id}] PARSE ERROR: {e}")
    return parsed


def run_listing_batch(gcs_client: gcs.Client, bucket_name: str) -> bool:
    print("\n" + "=" * 60)
    print("LISTING BATCH TEST  (gemini-2.5-flash)")
    print("=" * 60)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    input_blob = f"batch_poc/listing_{ts}/input.jsonl"
    output_prefix = f"gs://{bucket_name}/batch_poc/listing_{ts}/output/"

    rows = _build_listing_rows()
    input_uri = _upload_jsonl(gcs_client, bucket_name, input_blob, rows)

    try:
        job = _submit_job(input_uri, output_prefix, MODEL_LISTING, f"listing-poc-{ts}")
    except Exception as e:
        print(f"  ERROR submitting listing batch job: {e}")
        return False

    if not _poll_job(job):
        return False

    print("\n  Downloading results...")
    try:
        out_prefix = f"batch_poc/listing_{ts}/output/"
        blobs = _list_output_blobs(gcs_client, bucket_name, out_prefix)
        raw_results: list[dict] = []
        for blob in blobs:
            if blob.name.endswith(".jsonl"):
                for line in _download_blob_text(blob).splitlines():
                    if line.strip():
                        raw_results.append(json.loads(line))

        if not raw_results:
            print("  WARNING: No output JSONL files found in GCS output directory.")
            return False

        print(f"  Got {len(raw_results)} result(s)")
        parsed = _parse_listing_results(raw_results)

        out_path = REPO_ROOT / f"output/batch_test/listing_{ts}.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(parsed, indent=2, ensure_ascii=False))
        print(f"\n  Saved -> {out_path.relative_to(REPO_ROOT)}")
        return True

    except Exception as e:
        print(f"  ERROR downloading results: {e}")
        return False


# ---------------------------------------------------------------------------
# Image generation batch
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


def _build_image_rows(product_folder: Path) -> list[dict]:
    ref_images = _get_reference_images(product_folder)
    if not ref_images:
        print(f"  WARNING: No reference images in {product_folder}")
        return []

    prompts = [
        (
            "Generate a professional e-commerce product photograph of this EXACT item on a pure white "
            "background. Product centered, filling 80% of the frame. No shadows, no text, no watermarks. "
            "1024x1024 square format."
        ),
        (
            "Generate a professional e-commerce product photograph of this EXACT item from a different "
            "angle (side view or 3/4 view) on a pure white background. Same colors and design. "
            "Centered, no text, no watermarks. 1024x1024 square format."
        ),
    ]

    rows = []
    for prompt_text in prompts:
        parts = [{"inlineData": {"mimeType": mime, "data": data}} for mime, data in ref_images]
        parts.append({"text": prompt_text})
        rows.append({
            "request": {
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
            }
        })
    return rows


def _parse_image_results(raw_results: list[dict], out_dir: Path) -> list[dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    parsed = []

    for i, result in enumerate(raw_results):
        slot = i + 1
        try:
            parts = result["response"]["candidates"][0]["content"]["parts"]
            saved = False
            for part in parts:
                if "inlineData" in part:
                    img_bytes = base64.b64decode(part["inlineData"]["data"])
                    out_path = out_dir / f"slot_{slot}.jpg"
                    out_path.write_bytes(img_bytes)
                    size_kb = len(img_bytes) // 1024
                    print(f"    [slot_{slot}] OK - {size_kb} KB -> {out_path.name}")
                    parsed.append({"slot": slot, "status": "ok", "file": str(out_path), "size_kb": size_kb})
                    saved = True
                    break
            if not saved:
                texts = [p.get("text", "") for p in parts if "text" in p]
                preview = " ".join(texts)[:200]
                print(f"    [slot_{slot}] No image in response. Text: {preview!r}")
                parsed.append({"slot": slot, "status": "no_image", "text": preview})
        except KeyError as e:
            print(f"    [slot_{slot}] Unexpected response shape (key: {e}). Raw: {str(result)[:200]}")
            parsed.append({"slot": slot, "status": "error", "error": str(e)})
        except Exception as e:
            print(f"    [slot_{slot}] ERROR: {e}")
            parsed.append({"slot": slot, "status": "error", "error": str(e)})

    return parsed


def run_image_batch(gcs_client: gcs.Client, bucket_name: str) -> bool:
    print("\n" + "=" * 60)
    print("IMAGE GENERATION BATCH TEST  (gemini-2.5-flash-image)")
    print("=" * 60)
    print("  NOTE: This validates whether gemini-2.5-flash-image supports Batch API.")
    print("        If submission fails, that is itself a useful result.")

    product_folder = REPO_ROOT / "sample_data" / "product 1"
    if not product_folder.exists():
        print(f"  ERROR: {product_folder} not found. Cannot run image batch test.")
        return False

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    input_blob = f"batch_poc/image_{ts}/input.jsonl"
    output_prefix = f"gs://{bucket_name}/batch_poc/image_{ts}/output/"

    rows = _build_image_rows(product_folder)
    if not rows:
        return False

    ref_count = len(_get_reference_images(product_folder))
    print(f"  {len(rows)} request(s), {ref_count} reference image(s) per request")
    input_uri = _upload_jsonl(gcs_client, bucket_name, input_blob, rows)

    try:
        job = _submit_job(input_uri, output_prefix, MODEL_IMAGE, f"image-poc-{ts}")
    except Exception as e:
        print(f"\n  ERROR submitting image batch job: {e}")
        print("\n  FINDING: gemini-2.5-flash-image does not support Batch API submission.")
        print("  ACTION : Image generation must use standard (real-time) API only.")
        print("           Budget mode for images is NOT available via Batch API.")
        return False

    if not _poll_job(job):
        return False

    print("\n  Downloading results...")
    try:
        out_prefix = f"batch_poc/image_{ts}/output/"
        blobs = _list_output_blobs(gcs_client, bucket_name, out_prefix)
        raw_results: list[dict] = []
        for blob in blobs:
            if blob.name.endswith(".jsonl"):
                for line in _download_blob_text(blob).splitlines():
                    if line.strip():
                        raw_results.append(json.loads(line))

        if not raw_results:
            print("  WARNING: No output JSONL files found.")
            return False

        print(f"  Got {len(raw_results)} result(s)")
        out_dir = REPO_ROOT / f"output/batch_test/images_{ts}"
        parsed = _parse_image_results(raw_results, out_dir)

        summary_path = REPO_ROOT / f"output/batch_test/image_summary_{ts}.json"
        summary_path.write_text(json.dumps(parsed, indent=2))
        print(f"\n  Images saved -> output/batch_test/images_{ts}/")
        print(f"  Summary    -> output/batch_test/image_summary_{ts}.json")
        return True

    except Exception as e:
        print(f"  ERROR downloading results: {e}")
        return False


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Vertex AI Gemini Batch API POC — Phase 3 Task 6")
    parser.add_argument("--bucket", default=None, help="GCS bucket name (overrides GCS_BATCH_BUCKET in .env)")
    parser.add_argument("--mode", choices=["listing", "image", "both"], default="both",
                        help="Which batch test to run (default: both)")
    args = parser.parse_args()

    project, location, key_file = _load_env()
    bucket_name = args.bucket or os.environ.get("GCS_BATCH_BUCKET", "").strip()
    if not bucket_name:
        print("ERROR: --bucket required or set GCS_BATCH_BUCKET in .env")
        sys.exit(1)

    print("=" * 60)
    print("Vertex AI Gemini Batch API POC — Phase 3 Task 6")
    print("=" * 60)
    print(f"  Project  : {project}")
    print(f"  Location : {location}")
    print(f"  Bucket   : {bucket_name}")
    print(f"  Mode     : {args.mode}")

    credentials = _get_credentials(key_file)
    gcs_client = _init_clients(project, location, credentials)

    results: dict[str, bool] = {}

    if args.mode in ("listing", "both"):
        results["listing"] = run_listing_batch(gcs_client, bucket_name)

    if args.mode in ("image", "both"):
        results["image"] = run_image_batch(gcs_client, bucket_name)

    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    for mode, success in results.items():
        status = "PASS" if success else "FAIL"
        print(f"  {mode:<10}: {status}")

    sys.exit(0 if all(results.values()) else 1)


if __name__ == "__main__":
    main()
