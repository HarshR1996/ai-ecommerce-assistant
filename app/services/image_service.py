"""
Image service — productionized image generation pipeline.

Pass 1 (analysis):   gemini-2.5-flash extracts a structured visual description as JSON.
Pass 2 (generation): gemini-2.5-flash-image generates 4 listing images, chained for
                     visual consistency.

Slot layout:
  1: white_bg_main    — pure white background, product centered (anchor image)
  2: alternate_angle  — 45° view, conditioned on Slot 1
  3: close_up / infographic — conditioned on Slot 1 (infographic for fashion/accessories)
  4: lifestyle        — contextual shot, conditioned on Slot 1

Close-up validator false positive fix (Phase 3 deferred issue):
  close_up shots legitimately may not have pure-white corners — the macro crop fills the
  frame. expect_white_bg=False for that shot type eliminates spurious WARN flags.
"""
import asyncio
import io
import json
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from google import genai
from google.genai import types as genai_types
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.api_cost_log import ApiCostLog
from app.models.enums import ApiCallMode, GenerationMethod
from app.models.generated_image import GeneratedImage
from app.models.task import Task
from app.models.task_product import TaskProduct
from app.services.listing_service import TokenUsage
from prompts.loader import render as _render_prompt

MODEL_ANALYSIS = "gemini-2.5-flash"
MODEL_IMAGE_GEN = "gemini-2.5-flash-image"

_PRICE_INPUT = 0.15
_PRICE_OUTPUT = 0.60
_PRICE_THINKING = 3.50       # billed separately for thinking tokens
_COST_PER_IMAGE = 0.039      # gemini-2.5-flash-image flat rate per generated image

TARGET_SIZE = 1024
JPG_QUALITY = 92
MAX_FILE_SIZE_MB = 2.0
CORNER_SAMPLE_PX = 20
WHITE_THRESHOLD = 235

_INFOGRAPHIC_KEYWORDS = {
    "watch", "watches", "wrist watch", "chronograph",
    "accessory", "accessories",
    "electronic", "electronics",
    "footwear", "shoe", "shoes", "sandal", "sandals",
    "boot", "boots", "sneaker", "sneakers",
    "fashion", "clothing", "apparel",
    "saree", "sarees", "kurti", "kurtis", "top", "tops",
    "shirt", "shirts", "t-shirt", "t-shirts",
    "jean", "jeans", "trouser", "trousers", "legging", "leggings",
}

_MIME_MAP = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


# ---------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------

@dataclass
class SlotResult:
    slot: int
    shot_type: str
    file_path: str          # relative to storage_path
    file_size_bytes: int
    compliance: dict        # {"pass": bool, "warnings": [...], "size_mb": float}
    cost_usd: float
    needs_review: bool


@dataclass
class ImageResult:
    product_id: str
    slots: list[SlotResult] = field(default_factory=list)
    analysis: dict = field(default_factory=dict)
    analysis_usage: TokenUsage | None = None

    @property
    def total_cost_usd(self) -> float:
        slot_cost = sum(s.cost_usd for s in self.slots)
        analysis_cost = self.analysis_usage.cost_usd if self.analysis_usage else 0.0
        return analysis_cost + slot_cost


# ---------------------------------------------------------------------------
# ImageService
# ---------------------------------------------------------------------------

class ImageService:
    def __init__(self, client: genai.Client, session: AsyncSession) -> None:
        self._client = client
        self._session = session

    # -------------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------------

    async def generate(self, task: Task, product: TaskProduct) -> ImageResult:
        """Full 4-slot generation pipeline for one product."""
        images = _load_product_images(product, settings.storage_path)

        analysis, analysis_usage = await self._analyze_for_generation(images)

        product_type = analysis.get("product_type", "")
        slot_3 = "infographic" if _needs_infographic(product_type) else "close_up"
        shot_types = ["white_bg_main", "alternate_angle", slot_3, "lifestyle"]

        slots: list[SlotResult] = []
        image_1_bytes: bytes | None = None

        for slot_idx, shot_type in enumerate(shot_types, start=1):
            raw_bytes = await asyncio.to_thread(
                self._generate_slot,
                images, image_1_bytes, analysis, shot_type,
            )
            if slot_idx == 1:
                image_1_bytes = raw_bytes

            jpg_bytes = _post_process(raw_bytes)
            expect_white = shot_type in ("white_bg_main", "alternate_angle", "infographic")
            compliance = _validate_image(jpg_bytes, expect_white_bg=expect_white)

            out_rel = f"tasks/{task.id}/images/{product.id}/slot_{slot_idx}_{shot_type}.jpg"
            out_path = Path(settings.storage_path) / out_rel
            out_path.parent.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(out_path.write_bytes, jpg_bytes)

            slot_result = SlotResult(
                slot=slot_idx,
                shot_type=shot_type,
                file_path=out_rel,
                file_size_bytes=len(jpg_bytes),
                compliance=compliance,
                cost_usd=_COST_PER_IMAGE,
                needs_review=not compliance["pass"],
            )
            slots.append(slot_result)
            await self._persist_slot(task.id, product.id, slot_result)

        await self._log_analysis_usage(task.id, analysis_usage)

        return ImageResult(
            product_id=str(product.id),
            slots=slots,
            analysis=analysis,
            analysis_usage=analysis_usage,
        )

    async def analyze(self, task: Task, product: TaskProduct) -> tuple[dict, TokenUsage]:
        """Analysis-only pass — used by the IMAGE_ANALYSIS task type."""
        images = _load_product_images(product, settings.storage_path)
        analysis, usage = await self._analyze_for_generation(images)
        await self._log_analysis_usage(task.id, usage)
        return analysis, usage

    # -------------------------------------------------------------------------
    # Gemini calls
    # -------------------------------------------------------------------------

    async def _analyze_for_generation(
        self, images: list[tuple[bytes, str]]
    ) -> tuple[dict, TokenUsage]:
        prompt = _render_prompt("image_analysis", "analysis")
        contents = [
            genai_types.Part.from_bytes(data=b, mime_type=mime)
            for b, mime in images
        ]
        contents.append(genai_types.Part.from_text(text=prompt))
        config = genai_types.GenerateContentConfig(
            temperature=0.2,
            thinking_config=genai_types.ThinkingConfig(thinking_budget=2048),
        )

        last_exc: Exception | None = None
        for attempt in range(1, 4):
            t0 = time.monotonic()
            try:
                response = await asyncio.to_thread(
                    self._client.models.generate_content,
                    model=MODEL_ANALYSIS,
                    contents=contents,
                    config=config,
                )
                duration_ms = int((time.monotonic() - t0) * 1000)
                meta = response.usage_metadata
                usage = TokenUsage(
                    call_type="image_analysis",
                    tokens_input=getattr(meta, "prompt_token_count", 0) or 0,
                    tokens_output=getattr(meta, "candidates_token_count", 0) or 0,
                    tokens_thinking=getattr(meta, "thoughts_token_count", 0) or 0,
                    duration_ms=duration_ms,
                )
                return _extract_json(response.text.strip()), usage
            except Exception as exc:
                last_exc = exc
                if attempt < 3:
                    await asyncio.sleep(5 * attempt)
        raise last_exc  # type: ignore[misc]

    def _generate_slot(
        self,
        references: list[tuple[bytes, str]],
        prior_generated: bytes | None,
        description: dict,
        shot_type: str,
    ) -> bytes:
        """Sync — intended to run inside asyncio.to_thread().

        Slots 2–4 receive the raw PNG bytes from Slot 1 as the anchor image so
        that all generated images remain visually consistent with each other.
        """
        contents: list = []
        for img_bytes, mime in references:
            contents.append(genai_types.Part.from_bytes(data=img_bytes, mime_type=mime))
        if prior_generated is not None:
            contents.append(
                genai_types.Part.from_bytes(data=prior_generated, mime_type="image/png")
            )
        shot_prompt = _render_prompt("shot_prompts", shot_type)
        contents.append(
            genai_types.Part.from_text(text=_build_generation_prompt(description, shot_prompt))
        )
        config = genai_types.GenerateContentConfig(
            response_modalities=["IMAGE", "TEXT"],
            temperature=0.4,
        )

        last_exc: Exception | None = None
        for attempt in range(1, 4):
            try:
                response = self._client.models.generate_content(
                    model=MODEL_IMAGE_GEN,
                    contents=contents,
                    config=config,
                )
                for cand in response.candidates or []:
                    content = getattr(cand, "content", None)
                    if not content or not getattr(content, "parts", None):
                        continue
                    for part in content.parts:
                        inline = getattr(part, "inline_data", None)
                        if inline and getattr(inline, "data", None):
                            return inline.data
                raise RuntimeError(
                    f"No image bytes in response for shot_type={shot_type!r}. "
                    "Verify Vertex AI quota and that 'gemini-2.5-flash-image' is enabled."
                )
            except Exception as exc:
                last_exc = exc
                if attempt < 3:
                    time.sleep(5 * attempt)
        raise last_exc  # type: ignore[misc]

    # -------------------------------------------------------------------------
    # DB persistence
    # -------------------------------------------------------------------------

    async def _persist_slot(
        self, task_id: UUID, product_id: UUID, slot: SlotResult
    ) -> None:
        self._session.add(GeneratedImage(
            task_id=task_id,
            product_id=product_id,
            slot=slot.slot,
            shot_type=slot.shot_type,
            generation_method=GenerationMethod.AI_GENERATED,
            file_path=slot.file_path,
            file_size_bytes=slot.file_size_bytes,
            width=TARGET_SIZE,
            height=TARGET_SIZE,
            compliance=slot.compliance,
            retries_used=0,
            needs_review=slot.needs_review,
            cost_usd=Decimal(str(slot.cost_usd)),
        ))
        await self._session.commit()

    async def _log_analysis_usage(self, task_id: UUID, usage: TokenUsage) -> None:
        self._session.add(ApiCostLog(
            task_id=task_id,
            model=MODEL_ANALYSIS,
            call_type=usage.call_type,
            mode=ApiCallMode.STANDARD,
            tokens_input=usage.tokens_input,
            tokens_output=usage.tokens_output + usage.tokens_thinking,
            cost_usd=usage.cost_usd,
            duration_ms=usage.duration_ms,
            success=True,
        ))
        await self._session.commit()


# =============================================================================
# Module-level helpers (pure, no DB, no Gemini)
# =============================================================================

def _load_product_images(product: TaskProduct, storage_path: str) -> list[tuple[bytes, str]]:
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
    if not result:
        raise ValueError(f"No valid images for product {product.id}")
    return result


def _needs_infographic(product_type: str) -> bool:
    pt = product_type.lower()
    return any(kw in pt for kw in _INFOGRAPHIC_KEYWORDS)


def _build_generation_prompt(description: dict, shot_prompt: str) -> str:
    desc = (
        "PRODUCT TO RECREATE (must match exactly):\n"
        f"- Type: {description.get('product_type', 'unknown')}\n"
        f"- Primary colors: {', '.join(description.get('primary_colors', [])) or 'unspecified'}\n"
        f"- Accent colors: {', '.join(description.get('accent_colors', [])) or 'none'}\n"
        f"- Materials: {', '.join(description.get('materials', [])) or 'unspecified'}\n"
        f"- Shape: {description.get('shape', '')}\n"
        f"- Distinctive features: "
        f"{', '.join(description.get('distinctive_features', [])) or 'none'}\n"
        f"- Brand markings: {description.get('brand_markings', 'none')}\n"
        f"- Model markings: {description.get('model_markings', 'none')}\n"
        f"- Style: {description.get('design_style', '')}\n"
        f"- Summary: {description.get('overall_description', '')}\n"
    )
    return f"{desc}\n{shot_prompt}"


def _post_process(img_bytes: bytes, target_size: int = TARGET_SIZE) -> bytes:
    """Resize to target_size × target_size, convert to RGB JPEG, compress to ≤ MAX_FILE_SIZE_MB."""
    img = Image.open(io.BytesIO(img_bytes))
    if img.mode != "RGB":
        bg = Image.new("RGB", img.size, (255, 255, 255))
        if img.mode in ("RGBA", "LA"):
            bg.paste(img, mask=img.split()[-1])
        else:
            bg.paste(img.convert("RGB"))
        img = bg
    if img.size != (target_size, target_size):
        img = img.resize((target_size, target_size), Image.LANCZOS)
    quality = JPG_QUALITY
    while True:
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=True)
        if buf.tell() / (1024 * 1024) <= MAX_FILE_SIZE_MB or quality <= 60:
            return buf.getvalue()
        quality -= 5


def _validate_image(jpg_bytes: bytes, *, expect_white_bg: bool) -> dict:
    """
    Returns {"pass": bool, "warnings": list[str], "size_mb": float}.

    close_up shots pass expect_white_bg=False to avoid false positives — a macro
    crop filling the entire frame legitimately lacks white corners.
    """
    warnings: list[str] = []
    img = Image.open(io.BytesIO(jpg_bytes))

    if img.size != (TARGET_SIZE, TARGET_SIZE):
        warnings.append(f"Wrong size: {img.size}, expected ({TARGET_SIZE},{TARGET_SIZE})")

    size_mb = len(jpg_bytes) / (1024 * 1024)
    if size_mb > MAX_FILE_SIZE_MB:
        warnings.append(f"File too large: {size_mb:.2f} MB > {MAX_FILE_SIZE_MB} MB")

    if expect_white_bg:
        rgb = img.convert("RGB")
        s = CORNER_SAMPLE_PX
        for x, y, label in [
            (0, 0, "TL"),
            (TARGET_SIZE - s, 0, "TR"),
            (0, TARGET_SIZE - s, "BL"),
            (TARGET_SIZE - s, TARGET_SIZE - s, "BR"),
        ]:
            crop = rgb.crop((x, y, x + s, y + s))
            pixels = list(crop.getdata())
            avg = tuple(sum(c) // len(pixels) for c in zip(*pixels))
            if min(avg) < WHITE_THRESHOLD:
                warnings.append(f"{label} corner not white: avg RGB {avg}")

    return {"pass": len(warnings) == 0, "warnings": warnings, "size_mb": size_mb}


def _extract_json(text: str) -> dict:
    text = re.sub(r"```(?:json)?\s*", "", text).strip().rstrip("`").strip()
    start = text.find("{")
    end = text.rfind("}") + 1
    if start == -1 or end == 0:
        raise ValueError(f"No JSON in image analysis response:\n{text[:600]}")
    return json.loads(text[start:end])
