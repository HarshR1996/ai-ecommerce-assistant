"""
Batch service — Gemini Batch API (budget mode).

50% cheaper than standard API; results arrive asynchronously (minutes to hours).

Job types handled by the batch worker:
  listing     — single-pass listing generation for all products in a task
  image_pass1 — slot 1 (white_bg_main anchor) for every product
  image_pass2 — slots 2-4 for every product, conditioned on slot 1 results

Image flow: submit_image_pass1 → (batch job) → process_image_pass1
            → submit_image_pass2 → (batch job) → process_image_pass2

Both passes share the same visual analysis (run standard-API, parallel, before
pass1 submission) so that image generation prompts include the product description
built from analysis — preserving the quality guarantee of the standard pipeline.
"""
import asyncio
import base64
import json
import logging
import re
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import vertexai
from google.cloud import storage as gcs
from google.genai import types as genai_types
from sqlalchemy.ext.asyncio import AsyncSession
from vertexai.preview.batch_prediction import BatchPredictionJob

from app.core.config import settings
from app.models.enums import GenerationMethod
from app.models.generated_image import GeneratedImage
from app.models.task import Task
from app.models.task_product import TaskProduct
from app.services.image_service import (
    TARGET_SIZE, _COST_PER_IMAGE, _MIME_MAP,
    _build_generation_prompt, _needs_infographic, _post_process, _validate_image,
)
from app.services.listing_service import (
    _SKIP_COLUMNS,
    _apply_category_defaults,
    _ensure_unique_ids,
    _extract_json,
    _normalize_casing,
    _sanitize_dropdowns,
)
from app.services.quality_gate import check_listing, to_dict as quality_to_dict
from app.services.template_reader import TemplateInfo
from app.services.template_writer import write_template
from prompts.loader import render as _render_prompt

logger = logging.getLogger(__name__)

MODEL_LISTING = "gemini-2.5-flash"
MODEL_IMAGE = "gemini-2.5-flash-image"

_gcs_singleton: gcs.Client | None = None
_vertexai_ready = False


def _get_gcs_client() -> gcs.Client:
    global _gcs_singleton
    if _gcs_singleton is None:
        _gcs_singleton = gcs.Client(project=settings.google_cloud_project)
    return _gcs_singleton


def _ensure_vertexai() -> None:
    global _vertexai_ready
    if not _vertexai_ready:
        vertexai.init(
            project=settings.google_cloud_project,
            location=settings.vertex_ai_location,
        )
        _vertexai_ready = True


# ---------------------------------------------------------------------------
# BatchService
# ---------------------------------------------------------------------------

class BatchService:
    def __init__(self, client, session: AsyncSession) -> None:
        self._client = client   # genai.Client — used for pre-batch analysis
        self._session = session
        if not settings.gcs_batch_bucket:
            raise RuntimeError(
                "GCS_BATCH_BUCKET is not configured — set it in .env "
                "(required for batch/budget mode)"
            )
        self._gcs = _get_gcs_client()
        _ensure_vertexai()

    # -------------------------------------------------------------------------
    # Listing batch
    # -------------------------------------------------------------------------

    async def submit_listing_batch(self, task: Task, template: TemplateInfo) -> str:
        """Build listing JSONL, upload to GCS, submit batch job. Returns job name."""
        products = sorted(task.products, key=lambda p: p.product_index)
        rows = await asyncio.to_thread(
            _build_listing_jsonl, products, template, settings.storage_path
        )
        if not rows:
            raise ValueError(f"No products to batch for task {task.id}")
        input_uri = await self._upload_jsonl(rows, f"batch/{task.id}/listing/input.jsonl")
        output_prefix = f"gs://{settings.gcs_batch_bucket}/batch/{task.id}/listing/output/"
        return await asyncio.to_thread(_sync_submit_job, input_uri, output_prefix, MODEL_LISTING)

    async def process_listing_results(self, task: Task, template: TemplateInfo) -> None:
        """Download listing batch output, post-process, write template, persist to DB."""
        output_uri_prefix = (
            f"gs://{settings.gcs_batch_bucket}/batch/{task.id}/listing/output/"
        )
        raw_results = await asyncio.to_thread(self._sync_download_jsonl, output_uri_prefix)
        products = sorted(task.products, key=lambda p: p.product_index)

        ready: list[dict] = []
        for i, product in enumerate(products):
            result = raw_results[i] if i < len(raw_results) else {}
            listing_data: dict = {}
            if result:
                try:
                    text = result["response"]["candidates"][0]["content"]["parts"][0]["text"]
                    listing_data = _extract_json(text.strip())
                except Exception as exc:
                    logger.warning("Listing parse failed for product %s: %s", product.id, exc)

            user_fields = dict(product.listing_data or {})
            merged = {**listing_data, **user_fields}
            sanitized, _ = _sanitize_dropdowns(merged, template.dropdown_options)
            ready.append({"fields": sanitized, "analysis": {}, "default_fields": set()})

        _normalize_casing(ready)
        _ensure_unique_ids(ready)
        _apply_category_defaults(ready, template.category)
        for idx, p in enumerate(ready, start=1):
            p["fields"].setdefault("Group ID", f"GRP-{idx}")

        output_rel = f"tasks/{task.id}/output.xlsx"
        input_template_path = Path(settings.storage_path) / task.input_template_path
        output_path = Path(settings.storage_path) / output_rel
        await asyncio.to_thread(
            write_template,
            input_template_path,
            output_path,
            [p["fields"] for p in ready],
            template.name_to_col,
        )

        from app.db.repositories.task_repo import TaskProductRepository, TaskRepository
        task_repo = TaskRepository(self._session)
        product_repo = TaskProductRepository(self._session)

        for product, p_ready in zip(products, ready):
            issues = check_listing(p_ready["fields"])
            await product_repo.set_completed(
                str(product.id),
                listing_data=p_ready["fields"],
                listing_validation=quality_to_dict(issues),
            )
            await task_repo.increment_completed_products(str(task.id))

        await task_repo.set_completed(str(task.id), output_template_path=output_rel)

    # -------------------------------------------------------------------------
    # Image batch — Pass 1 (slot 1 anchor image per product)
    # -------------------------------------------------------------------------

    async def submit_image_pass1(self, task: Task) -> str:
        """Run standard-API analysis for all products, then submit slot-1 batch job."""
        products = sorted(task.products, key=lambda p: p.product_index)

        # Analysis is cheap (~$0.03/product) and needed for generation prompt quality.
        # Run in parallel (standard API) before submitting the batch job.
        await self._ensure_analysis(task.id, products)

        from app.db.repositories.task_repo import TaskProductRepository
        products_fresh = await TaskProductRepository(self._session).get_products(task.id)
        products_fresh.sort(key=lambda p: p.product_index)

        rows = await asyncio.to_thread(
            _build_image_pass1_jsonl, products_fresh, settings.storage_path
        )
        if not rows:
            raise ValueError(f"No products for image pass1 task {task.id}")
        input_uri = await self._upload_jsonl(
            rows, f"batch/{task.id}/image_pass1/input.jsonl"
        )
        output_prefix = (
            f"gs://{settings.gcs_batch_bucket}/batch/{task.id}/image_pass1/output/"
        )
        return await asyncio.to_thread(_sync_submit_job, input_uri, output_prefix, MODEL_IMAGE)

    async def process_image_pass1(self, task: Task) -> None:
        """Save slot 1 images from batch output; write generated_images rows."""
        output_uri_prefix = (
            f"gs://{settings.gcs_batch_bucket}/batch/{task.id}/image_pass1/output/"
        )
        raw_results = await asyncio.to_thread(self._sync_download_jsonl, output_uri_prefix)
        products = sorted(task.products, key=lambda p: p.product_index)

        for i, product in enumerate(products):
            result = raw_results[i] if i < len(raw_results) else {}
            if not result:
                continue
            try:
                raw_bytes = _extract_image_bytes(result)
                jpg_bytes = _post_process(raw_bytes)
                compliance = _validate_image(jpg_bytes, expect_white_bg=True)
                out_rel = (
                    f"tasks/{task.id}/images/{product.id}/slot_1_white_bg_main.jpg"
                )
                out_path = Path(settings.storage_path) / out_rel
                out_path.parent.mkdir(parents=True, exist_ok=True)
                await asyncio.to_thread(out_path.write_bytes, jpg_bytes)
                self._session.add(GeneratedImage(
                    task_id=task.id,
                    product_id=product.id,
                    slot=1,
                    shot_type="white_bg_main",
                    generation_method=GenerationMethod.AI_GENERATED,
                    file_path=out_rel,
                    file_size_bytes=len(jpg_bytes),
                    width=TARGET_SIZE,
                    height=TARGET_SIZE,
                    compliance=compliance,
                    retries_used=0,
                    needs_review=not compliance["pass"],
                    cost_usd=Decimal(str(_COST_PER_IMAGE)),
                ))
            except Exception as exc:
                logger.exception(
                    "Pass1 result failed for product %s: %s", product.id, exc
                )
        await self._session.commit()

    # -------------------------------------------------------------------------
    # Image batch — Pass 2 (slots 2, 3, 4, each anchored to slot 1)
    # -------------------------------------------------------------------------

    async def submit_image_pass2(self, task: Task) -> str:
        """Build pass2 JSONL (3 requests per product) and submit batch job."""
        from app.db.repositories.task_repo import TaskProductRepository
        products = await TaskProductRepository(self._session).get_products(task.id)
        products.sort(key=lambda p: p.product_index)

        rows = await asyncio.to_thread(
            _build_image_pass2_jsonl, products, str(task.id), settings.storage_path
        )
        if not rows:
            raise ValueError(f"No pass2 rows for task {task.id}")
        input_uri = await self._upload_jsonl(
            rows, f"batch/{task.id}/image_pass2/input.jsonl"
        )
        output_prefix = (
            f"gs://{settings.gcs_batch_bucket}/batch/{task.id}/image_pass2/output/"
        )
        return await asyncio.to_thread(_sync_submit_job, input_uri, output_prefix, MODEL_IMAGE)

    async def process_image_pass2(self, task: Task) -> None:
        """Save slots 2-4 images from batch output; write generated_images rows."""
        output_uri_prefix = (
            f"gs://{settings.gcs_batch_bucket}/batch/{task.id}/image_pass2/output/"
        )
        raw_results = await asyncio.to_thread(self._sync_download_jsonl, output_uri_prefix)

        from app.db.repositories.task_repo import TaskProductRepository
        products = await TaskProductRepository(self._session).get_products(task.id)
        products.sort(key=lambda p: p.product_index)

        # Pass2 JSONL layout: for each product, 3 consecutive rows (slots 2, 3, 4)
        for result_idx, result in enumerate(raw_results):
            product_idx = result_idx // 3
            slot_offset = result_idx % 3  # 0 = slot 2, 1 = slot 3, 2 = slot 4
            product = products[product_idx] if product_idx < len(products) else None
            if product is None:
                continue

            analysis = product.analysis_result or {}
            product_type = analysis.get("product_type", "")
            slot_3_type = "infographic" if _needs_infographic(product_type) else "close_up"
            shot_types_pass2 = ["alternate_angle", slot_3_type, "lifestyle"]
            shot_type = shot_types_pass2[slot_offset]
            slot_num = slot_offset + 2
            expect_white = shot_type in ("white_bg_main", "alternate_angle", "infographic")

            if not result:
                continue
            try:
                raw_bytes = _extract_image_bytes(result)
                jpg_bytes = _post_process(raw_bytes)
                compliance = _validate_image(jpg_bytes, expect_white_bg=expect_white)
                out_rel = (
                    f"tasks/{task.id}/images/{product.id}/slot_{slot_num}_{shot_type}.jpg"
                )
                out_path = Path(settings.storage_path) / out_rel
                out_path.parent.mkdir(parents=True, exist_ok=True)
                await asyncio.to_thread(out_path.write_bytes, jpg_bytes)
                self._session.add(GeneratedImage(
                    task_id=task.id,
                    product_id=product.id,
                    slot=slot_num,
                    shot_type=shot_type,
                    generation_method=GenerationMethod.AI_GENERATED,
                    file_path=out_rel,
                    file_size_bytes=len(jpg_bytes),
                    width=TARGET_SIZE,
                    height=TARGET_SIZE,
                    compliance=compliance,
                    retries_used=0,
                    needs_review=not compliance["pass"],
                    cost_usd=Decimal(str(_COST_PER_IMAGE)),
                ))
            except Exception as exc:
                logger.exception(
                    "Pass2 result failed for product %s slot %d: %s",
                    product.id, slot_num, exc,
                )
        await self._session.commit()

    # -------------------------------------------------------------------------
    # Status check
    # -------------------------------------------------------------------------

    async def check_status(self, job_name: str) -> dict:
        """Returns {"status": "running"|"completed"|"failed", "error": str}."""
        return await asyncio.to_thread(_sync_check_status, job_name)

    # -------------------------------------------------------------------------
    # Analysis helpers
    # -------------------------------------------------------------------------

    async def _ensure_analysis(
        self, task_id: UUID, products: list[TaskProduct]
    ) -> None:
        """Run image analysis (standard API) for products that don't have it yet."""
        pending = [p for p in products if not p.analysis_result]
        if not pending:
            return
        await asyncio.gather(
            *[self._analyze_product(task_id, p) for p in pending],
            return_exceptions=True,
        )

    async def _analyze_product(self, task_id: UUID, product: TaskProduct) -> None:
        prompt = _render_prompt("image_analysis", "analysis")
        images = _load_images_bytes(product, settings.storage_path)
        contents = [
            genai_types.Part.from_bytes(data=b, mime_type=mime)
            for b, mime in images
        ]
        contents.append(genai_types.Part.from_text(text=prompt))
        config = genai_types.GenerateContentConfig(
            temperature=0.2,
            thinking_config=genai_types.ThinkingConfig(thinking_budget=2048),
        )
        analysis: dict = {}
        for attempt in range(1, 4):
            try:
                response = await asyncio.to_thread(
                    self._client.models.generate_content,
                    model=MODEL_LISTING,
                    contents=contents,
                    config=config,
                )
                analysis = _extract_json(response.text.strip())
                break
            except Exception as exc:
                if attempt < 3:
                    await asyncio.sleep(5 * attempt)
                else:
                    logger.warning("Analysis failed for product %s: %s", product.id, exc)

        from sqlalchemy import update
        from app.models.task_product import TaskProduct as TP
        await self._session.execute(
            update(TP).where(TP.id == product.id).values(analysis_result=analysis)
        )
        await self._session.commit()

    # -------------------------------------------------------------------------
    # GCS helpers
    # -------------------------------------------------------------------------

    async def _upload_jsonl(self, rows: list[dict], gcs_path: str) -> str:
        def sync() -> str:
            content = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows)
            bucket = self._gcs.bucket(settings.gcs_batch_bucket)
            blob = bucket.blob(gcs_path)
            blob.upload_from_string(content, content_type="application/jsonl")
            return f"gs://{settings.gcs_batch_bucket}/{gcs_path}"
        return await asyncio.to_thread(sync)

    def _sync_download_jsonl(self, output_uri_prefix: str) -> list[dict]:
        """Download all .jsonl blobs under the output prefix, return parsed rows."""
        no_scheme = output_uri_prefix.replace("gs://", "")
        bucket_name, _, prefix = no_scheme.partition("/")
        bucket = self._gcs.bucket(bucket_name)
        results: list[dict] = []
        for blob in bucket.list_blobs(prefix=prefix):
            if blob.name.endswith(".jsonl"):
                for line in blob.download_as_text().splitlines():
                    if line.strip():
                        results.append(json.loads(line))
        return results


# =============================================================================
# Module-level pure helpers (sync, no I/O dependencies on self)
# =============================================================================

def _sync_submit_job(input_uri: str, output_prefix: str, model: str) -> str:
    job = BatchPredictionJob.submit(
        source_model=model,
        input_dataset=input_uri,
        output_uri_prefix=output_prefix,
    )
    return job.name


def _sync_check_status(job_name: str) -> dict:
    job = BatchPredictionJob(job_name)
    job.refresh()
    state = job.state.name if hasattr(job.state, "name") else str(job.state)
    if "SUCCEEDED" in state:
        return {"status": "completed"}
    if any(x in state for x in ("FAILED", "CANCELLED")):
        return {"status": "failed", "error": str(getattr(job, "error", state))}
    return {"status": "running"}


def _load_images_bytes(
    product: TaskProduct, storage_path: str
) -> list[tuple[bytes, str]]:
    paths = product.input_image_paths
    if not paths:
        raise ValueError(f"Product {product.id} has no input_image_paths")
    path_list: list[str] = paths if isinstance(paths, list) else paths.get("paths", [])
    result = []
    for path_str in path_list:
        p = Path(storage_path) / path_str
        if not p.exists():
            raise FileNotFoundError(f"Image not found: {p}")
        mime = _MIME_MAP.get(p.suffix.lower(), "image/jpeg")
        result.append((p.read_bytes(), mime))
    return result


def _images_to_parts(images: list[tuple[bytes, str]]) -> list[dict]:
    return [
        {
            "inlineData": {
                "mimeType": mime,
                "data": base64.b64encode(b).decode(),
            }
        }
        for b, mime in images
    ]


def _build_listing_jsonl(
    products: list[TaskProduct],
    template: TemplateInfo,
    storage_path: str,
) -> list[dict]:
    """One JSONL row per product — single-pass listing generation (no separate analysis)."""
    system_skip = {
        template.column_map[c]
        for c in _SKIP_COLUMNS
        if c in template.column_map
    }
    rows: list[dict] = []

    for product in products:
        images = _load_images_bytes(product, storage_path)
        user_fields = dict(product.listing_data or {})
        user_provided = set(user_fields.keys()) | {"Group ID"}

        field_lines = []
        for col_letter, field_name in template.column_map.items():
            if field_name in system_skip or field_name in user_provided:
                continue
            if field_name in template.dropdown_options:
                opts = template.dropdown_options[field_name]
                sample = " | ".join(opts[:40])
                suffix = " | ..." if len(opts) > 40 else ""
                field_lines.append(f'  "{field_name}": DROPDOWN [{sample}{suffix}]')
            else:
                field_lines.append(f'  "{field_name}": free text / number')

        user_context = ""
        if user_fields:
            lines = "\n".join(f"  - {k}: {v}" for k, v in user_fields.items())
            user_context = (
                f"\nUSER-PROVIDED VALUES (already set — do NOT include in JSON output):\n"
                f"{lines}\n"
            )

        name_hint = product.input_description or "Product"
        price = user_fields.get("Meesho Price", 0)
        mrp = user_fields.get("MRP", 0)
        prompt_text = _render_prompt(
            "listing_generation", "listing",
            category=template.category,
            image_count=len(images),
            facts_block="",
            product_name=name_hint,
            price=price,
            mrp=mrp,
            user_context=user_context,
            fields_block="\n".join(field_lines),
        )
        parts = _images_to_parts(images) + [{"text": prompt_text}]
        rows.append({
            "request": {
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"temperature": 0.2},
            }
        })
    return rows


def _build_image_pass1_jsonl(
    products: list[TaskProduct],
    storage_path: str,
) -> list[dict]:
    """One JSONL row per product — slot 1 (white_bg_main anchor image)."""
    shot_prompt = _render_prompt("shot_prompts", "white_bg_main")
    rows: list[dict] = []
    for product in products:
        analysis = product.analysis_result or {}
        images = _load_images_bytes(product, storage_path)
        prompt_text = _build_generation_prompt(analysis, shot_prompt)
        parts = _images_to_parts(images) + [{"text": prompt_text}]
        rows.append({
            "request": {
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
            }
        })
    return rows


def _build_image_pass2_jsonl(
    products: list[TaskProduct],
    task_id: str,
    storage_path: str,
) -> list[dict]:
    """Three JSONL rows per product (slots 2, 3, 4), each anchored to slot 1."""
    rows: list[dict] = []
    for product in products:
        analysis = product.analysis_result or {}
        product_type = analysis.get("product_type", "")
        slot_3_type = "infographic" if _needs_infographic(product_type) else "close_up"
        shot_types_pass2 = ["alternate_angle", slot_3_type, "lifestyle"]

        images = _load_images_bytes(product, storage_path)

        slot1_path = (
            Path(storage_path) / f"tasks/{task_id}/images/{product.id}/slot_1_white_bg_main.jpg"
        )
        slot1_bytes = slot1_path.read_bytes() if slot1_path.exists() else None

        for shot_type in shot_types_pass2:
            shot_prompt = _render_prompt("shot_prompts", shot_type)
            prompt_text = _build_generation_prompt(analysis, shot_prompt)
            parts = _images_to_parts(images)
            if slot1_bytes:
                parts.append({
                    "inlineData": {
                        "mimeType": "image/jpeg",
                        "data": base64.b64encode(slot1_bytes).decode(),
                    }
                })
            parts.append({"text": prompt_text})
            rows.append({
                "request": {
                    "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]},
                }
            })
    return rows


def _extract_image_bytes(result: dict) -> bytes:
    """Extract base64-decoded image bytes from a Vertex AI batch response row."""
    try:
        parts = result["response"]["candidates"][0]["content"]["parts"]
        for part in parts:
            if "inlineData" in part:
                return base64.b64decode(part["inlineData"]["data"])
    except (KeyError, IndexError, TypeError):
        pass
    raise ValueError("No image data found in batch result")
