"""
Listing service — productionized two-pass Meesho listing pipeline.

Pass 1 (analysis):  Gemini extracts verifiable facts from product photos.
Pass 2 (listing):   Gemini fills all 67 Excel columns using Pass 1 as ground truth.

Post-processing (batch-level, runs after all products complete):
  - Normalize casing (brand, title, description)
  - Ensure unique SKU / Style IDs across the batch
  - Assign Meesho Group IDs (model-number first, Gemini fallback)
  - Apply category defaults for fields not visible in images
"""
import asyncio
import difflib
import json
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID

from google import genai
from google.genai import types as genai_types
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.api_cost_log import ApiCostLog
from app.models.enums import ApiCallMode
from app.models.task import Task
from app.models.task_product import TaskProduct
from app.services.quality_gate import QualityIssue, check_listing, to_dict as quality_to_dict
from app.services.template_reader import TemplateInfo
from prompts.loader import render as _render_prompt

GEMINI_MODEL = "gemini-2.5-flash"

# Vertex AI pricing (USD / million tokens) — update when Google changes rates
_PRICE_INPUT = 0.15
_PRICE_OUTPUT = 0.60
_PRICE_THINKING = 3.50  # reasoning/thinking tokens, billed separately

_TITLE_CASE_FIELDS = {
    "Product Name", "Brand Name", "Generic Name", "Color", "Dial Color",
    "Strap Colour", "Dial Design", "Dial Shape", "Display Type",
    "Mechanism", "Occasion", "Power Source",
}
_DROPDOWN_BYPASS = {"Group ID"}
_FORMULA_COLUMNS = frozenset({"G", "T", "U", "V"})
_SKIP_COLUMNS = _FORMULA_COLUMNS | frozenset({"A", "B", "C"})

# Category-level safe defaults for fields that can't be read from images
_CATEGORY_DEFAULTS: dict[str, dict] = {
    "Chronograph Watches": {
        "Net Weight (gms)": 120,
        "Product Length": 4,
        "Product Width": 4,
        "Product Dimension Unit": "cm",
    },
}


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class TokenUsage:
    call_type: str
    tokens_input: int
    tokens_output: int
    tokens_thinking: int
    duration_ms: int

    @property
    def cost_usd(self) -> float:
        return (
            (self.tokens_input / 1_000_000) * _PRICE_INPUT
            + (self.tokens_output / 1_000_000) * _PRICE_OUTPUT
            + (self.tokens_thinking / 1_000_000) * _PRICE_THINKING
        )


@dataclass
class ProductResult:
    product_id: str
    listing_data: dict
    analysis_result: dict
    category_ok: bool
    usages: list[TokenUsage] = field(default_factory=list)
    dropdown_corrections: list[str] = field(default_factory=list)
    quality_issues: list[QualityIssue] = field(default_factory=list)

    @property
    def total_tokens_input(self) -> int:
        return sum(u.tokens_input for u in self.usages)

    @property
    def total_tokens_output(self) -> int:
        return sum(u.tokens_output + u.tokens_thinking for u in self.usages)

    @property
    def total_cost_usd(self) -> float:
        return sum(u.cost_usd for u in self.usages)


# ---------------------------------------------------------------------------
# ListingService
# ---------------------------------------------------------------------------

class ListingService:
    def __init__(self, client: genai.Client, session: AsyncSession) -> None:
        self._client = client
        self._session = session

    # -------------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------------

    async def generate_for_product(
        self,
        task: Task,
        product: TaskProduct,
        template: TemplateInfo,
    ) -> ProductResult:
        """Run the two-pass pipeline for a single product."""
        images = _load_images(product, settings.storage_path)

        category_ok, usage_cat = await self._check_category(images, template.category)

        analysis, usage_analysis = await self._analyze_product(images, template.category)

        user_fields = dict(product.listing_data or {})
        listing_raw, usage_listing = await self._generate_listing(
            images, analysis, product, task, template, user_fields,
        )

        merged = {**listing_raw, **user_fields}
        sanitized, corrections = _sanitize_dropdowns(merged, template.dropdown_options)

        issues = check_listing(sanitized)
        usages = [usage_cat, usage_analysis, usage_listing]
        await self._log_usages(task.id, usages)

        return ProductResult(
            product_id=str(product.id),
            listing_data=sanitized,
            analysis_result=analysis,
            category_ok=category_ok,
            usages=usages,
            dropdown_corrections=corrections,
            quality_issues=issues,
        )

    async def post_process_batch(
        self,
        task: Task,
        products: list[TaskProduct],
        results: list[ProductResult],
        template: TemplateInfo,
    ) -> None:
        """
        Batch-level post-processing. Mutates results[i].listing_data in place.
        Must be called after all per-product generate_for_product() calls.
        """
        ready = _build_ready_list(products, results)
        _normalize_casing(ready)
        _ensure_unique_ids(ready)
        await self._assign_group_ids(ready, template.category)
        _apply_category_defaults(ready, template.category)
        for result, p in zip(results, ready):
            result.listing_data = p["fields"]

    # -------------------------------------------------------------------------
    # Gemini calls
    # -------------------------------------------------------------------------

    async def _call_gemini(
        self,
        images: list[tuple[bytes, str]],
        prompt: str,
        *,
        call_type: str,
        thinking_budget: int = 0,
        max_retries: int = 3,
    ) -> tuple[str, TokenUsage]:
        contents = [
            genai_types.Part.from_bytes(data=b, mime_type=mime)
            for b, mime in images
        ]
        contents.append(genai_types.Part.from_text(text=prompt))

        cfg: dict = {"temperature": 0.2}
        if thinking_budget > 0:
            cfg["thinking_config"] = genai_types.ThinkingConfig(thinking_budget=thinking_budget)
        config = genai_types.GenerateContentConfig(**cfg)

        last_exc: Exception | None = None
        for attempt in range(1, max_retries + 1):
            t0 = time.monotonic()
            try:
                response = await asyncio.to_thread(
                    self._client.models.generate_content,
                    model=GEMINI_MODEL,
                    contents=contents,
                    config=config,
                )
                duration_ms = int((time.monotonic() - t0) * 1000)
                meta = response.usage_metadata
                usage = TokenUsage(
                    call_type=call_type,
                    tokens_input=getattr(meta, "prompt_token_count", 0) or 0,
                    tokens_output=getattr(meta, "candidates_token_count", 0) or 0,
                    tokens_thinking=getattr(meta, "thoughts_token_count", 0) or 0,
                    duration_ms=duration_ms,
                )
                return response.text.strip(), usage
            except Exception as exc:
                last_exc = exc
                if attempt < max_retries:
                    await asyncio.sleep(5 * attempt)
        raise last_exc

    async def _check_category(
        self, images: list[tuple[bytes, str]], category: str
    ) -> tuple[bool, TokenUsage]:
        prompt = _render_prompt("category_check", "category_check", category=category)
        reply, usage = await self._call_gemini(images, prompt, call_type="category_check")
        ok = "YES" in reply.upper() or "NO" not in reply.upper()
        return ok, usage

    async def _analyze_product(
        self, images: list[tuple[bytes, str]], category: str
    ) -> tuple[dict, TokenUsage]:
        prompt = _render_prompt("product_analysis", "analysis", category=category)
        raw, usage = await self._call_gemini(
            images, prompt, call_type="analysis", thinking_budget=4096
        )
        return _extract_json(raw), usage

    async def _generate_listing(
        self,
        images: list[tuple[bytes, str]],
        analysis: dict,
        product: TaskProduct,
        task: Task,
        template: TemplateInfo,
        user_fields: dict,
    ) -> tuple[dict, TokenUsage]:
        user_provided = set(user_fields.keys()) | {"Group ID"}
        system_skip = {
            template.column_map[c]
            for c in _SKIP_COLUMNS
            if c in template.column_map
        }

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

        facts_lines = _build_facts_lines(analysis)
        facts_block = (
            "CONFIRMED PRODUCT FACTS (extracted from images — treat as ground truth):\n"
            + "\n".join(facts_lines)
            + "\nDo NOT contradict these facts. Map them directly to the corresponding fields.\n"
        ) if facts_lines else ""

        user_context = ""
        if user_fields:
            lines = "\n".join(f"  - {k}: {v}" for k, v in user_fields.items())
            user_context = (
                f"\nUSER-PROVIDED VALUES (already set — do NOT include in JSON output):\n{lines}\n"
            )

        name_hint = product.input_description or "Product"
        price = user_fields.get("Meesho Price", 0)
        mrp = user_fields.get("MRP", 0)

        prompt = _render_prompt(
            "listing_generation", "listing",
            category=template.category,
            image_count=len(images),
            facts_block=facts_block,
            product_name=name_hint,
            price=price,
            mrp=mrp,
            user_context=user_context,
            fields_block="\n".join(field_lines),
        )
        raw, usage = await self._call_gemini(
            images, prompt, call_type="listing", thinking_budget=1024
        )
        return _extract_json(raw), usage

    async def _assign_group_ids(self, ready: list[dict], category: str) -> None:
        if len(ready) == 1:
            ready[0]["fields"]["Group ID"] = "GRP-1"
            return

        model_numbers = [p.get("analysis", {}).get("model_number") for p in ready]
        if all(model_numbers):
            model_to_group: dict[str, str] = {}
            counter = 1
            for p, model in zip(ready, model_numbers):
                if model not in model_to_group:
                    model_to_group[model] = f"GRP-{counter}"
                    counter += 1
                p["fields"]["Group ID"] = model_to_group[model]
            return

        # Fallback: Gemini visual grouping (used when model numbers aren't readable)
        summaries = []
        for i, p in enumerate(ready, start=1):
            a = p.get("analysis", {})
            f = p["fields"]
            summaries.append(
                f"Product {i}:\n"
                f"  Model Number: {a.get('model_number', 'unknown')}\n"
                f"  Brand: {f.get('Brand Name', '')}\n"
                f"  Dial Color: {a.get('dial_color', f.get('Color', ''))}\n"
                f"  Case Material: {a.get('case_material', '')}\n"
                f"  Strap: {a.get('strap_color', '')} {a.get('strap_material', '')}\n"
                f"  Display: {a.get('display_type', '')} | Mechanism: {a.get('mechanism', '')}\n"
                f"  Distinguishing: {a.get('distinguishing_features', [])}\n"
                f"  Visible text: {a.get('all_visible_text', [])}"
            )

        prompt = _render_prompt(
            "listing_generation", "group_id",
            count=len(ready),
            summaries="\n\n".join(summaries),
            example=json.dumps([f"GRP-{i}" for i in range(1, len(ready) + 1)]),
        )
        try:
            raw, _ = await self._call_gemini([], prompt, call_type="group_id", thinking_budget=8000)
            raw = re.sub(r"```(?:json)?\s*", "", raw).strip().rstrip("`")
            start, end = raw.find("["), raw.rfind("]") + 1
            if start == -1 or end == 0:
                raise ValueError("No JSON array in response")
            group_ids: list[str] = json.loads(raw[start:end])
            if len(group_ids) != len(ready):
                raise ValueError(f"Expected {len(ready)} IDs, got {len(group_ids)}")
            for p, gid in zip(ready, group_ids):
                p["fields"]["Group ID"] = gid
        except Exception:
            for i, p in enumerate(ready, start=1):
                p["fields"].setdefault("Group ID", f"GRP-{i}")

    async def _log_usages(self, task_id: UUID, usages: list[TokenUsage]) -> None:
        for u in usages:
            self._session.add(ApiCostLog(
                task_id=task_id,
                model=GEMINI_MODEL,
                call_type=u.call_type,
                mode=ApiCallMode.STANDARD,
                tokens_input=u.tokens_input,
                tokens_output=u.tokens_output + u.tokens_thinking,
                cost_usd=u.cost_usd,
                duration_ms=u.duration_ms,
                success=True,
            ))
        await self._session.commit()


# =============================================================================
# Module-level helpers (pure, no DB, no Gemini)
# =============================================================================

def _load_images(product: TaskProduct, storage_path: str) -> list[tuple[bytes, str]]:
    paths = product.input_image_paths
    if not paths:
        raise ValueError(f"Product {product.id} has no input_image_paths")

    path_list: list[str] = paths if isinstance(paths, list) else paths.get("paths", [])
    mime_map = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}

    result = []
    for path_str in path_list:
        p = Path(storage_path) / path_str
        if not p.exists():
            raise FileNotFoundError(f"Image not found: {p}")
        mime = mime_map.get(p.suffix.lower(), "image/jpeg")
        result.append((p.read_bytes(), mime))

    if not result:
        raise ValueError(f"No valid images found for product {product.id}")
    return result


def _build_ready_list(
    products: list[TaskProduct],
    results: list[ProductResult],
) -> list[dict]:
    return [
        {
            "label": str(p.product_index),
            "fields": dict(r.listing_data),
            "analysis": dict(r.analysis_result),
            "default_fields": set(),
        }
        for p, r in zip(products, results)
    ]


def _normalize_casing(ready: list[dict]) -> None:
    brand_values = [p["fields"].get("Brand Name") for p in ready if p["fields"].get("Brand Name")]
    canonical = Counter(brand_values).most_common(1)[0][0] if brand_values else ""

    for p in ready:
        fields = p["fields"]
        if canonical:
            fields["Brand Name"] = canonical

        for f in _TITLE_CASE_FIELDS:
            val = fields.get(f)
            if val and isinstance(val, str):
                fields[f] = _title_case(val)

        if canonical:
            pattern = re.compile(re.escape(canonical), re.IGNORECASE)
            name = fields.get("Product Name", "")
            if name:
                fields["Product Name"] = pattern.sub(canonical, name)

        desc = fields.get("Product Description")
        if desc and isinstance(desc, str):
            fields["Product Description"] = _sentence_case(desc)


def _ensure_unique_ids(ready: list[dict]) -> None:
    skus = [p["fields"].get("SKU ID", "") for p in ready]
    if len(set(s for s in skus if s)) == len(ready) and all(skus):
        for p in ready:
            p["fields"]["Product ID / Style ID"] = p["fields"].get("SKU ID", "")
        return

    first_sku = next((s for s in skus if s), "")
    if first_sku:
        base = re.sub(r"[-_]?\d+$", "", first_sku).rstrip("-").rstrip("_")
    else:
        brand = ready[0]["fields"].get("Brand Name", "PROD") if ready else "PROD"
        brand_part = re.sub(r"[^A-Za-z0-9]", "", brand)[:4].upper()
        base = f"{brand_part}-SKU"

    for i, p in enumerate(ready, start=1):
        sku = f"{base}-{i:03d}"
        p["fields"]["SKU ID"] = sku
        p["fields"]["Product ID / Style ID"] = sku


def _apply_category_defaults(ready: list[dict], category: str) -> None:
    defaults = _CATEGORY_DEFAULTS.get(category, {})
    if not defaults:
        return

    analysis_key_map = {
        "Net Weight (gms)": "net_weight_grams",
        "Product Length": "product_length_cm",
        "Product Width": "product_width_cm",
        "Product Dimension Unit": None,
    }

    for p in ready:
        fields = p["fields"]
        analysis = p.get("analysis", {})
        dims_defaulted = False

        for field_name, default_val in defaults.items():
            current = fields.get(field_name)
            if current is not None and str(current).strip():
                continue
            analysis_key = analysis_key_map.get(field_name)
            if analysis_key and analysis.get(analysis_key) is not None:
                continue
            fields[field_name] = default_val
            p["default_fields"].add(field_name)
            if field_name in ("Product Length", "Product Width"):
                dims_defaulted = True

        if dims_defaulted and not fields.get("Product Dimension Unit"):
            fields["Product Dimension Unit"] = defaults.get("Product Dimension Unit", "cm")
            p["default_fields"].add("Product Dimension Unit")


def _sanitize_dropdowns(
    field_values: dict,
    dropdown_options: dict[str, list[str]],
) -> tuple[dict, list[str]]:
    result = dict(field_values)
    log: list[str] = []

    for field_name, options in dropdown_options.items():
        if field_name in _DROPDOWN_BYPASS:
            continue
        val = result.get(field_name)
        if val is None or val == "":
            continue

        str_val = str(val)
        str_options = [str(o) for o in options]
        if str_val in str_options:
            continue

        matches = difflib.get_close_matches(
            str_val.lower(), [o.lower() for o in str_options], n=1, cutoff=0.6,
        )
        if matches:
            idx = [o.lower() for o in str_options].index(matches[0])
            log.append(f"CORRECTED '{field_name}': {val!r} -> {str_options[idx]!r}")
            result[field_name] = str_options[idx]
        else:
            log.append(f"BLANKED '{field_name}': {val!r} (no dropdown match)")
            result[field_name] = None

    return result, log


def _extract_json(text: str) -> dict:
    text = re.sub(r"```(?:json)?\s*", "", text).strip().rstrip("`").strip()
    start = text.find("{")
    end = text.rfind("}") + 1
    if start == -1 or end == 0:
        raise ValueError(f"No JSON object in Gemini response:\n{text[:400]}")
    return json.loads(text[start:end])


def _build_facts_lines(analysis: dict) -> list[str]:
    fact_map = [
        ("model_number",      "Model Number"),
        ("brand",             "Brand"),
        ("dial_color",        "Dial Color"),
        ("dial_design",       "Dial Design"),
        ("case_shape",        "Case Shape"),
        ("case_material",     "Case Material"),
        ("strap_color",       "Strap Color"),
        ("strap_material",    "Strap Material"),
        ("display_type",      "Display Type"),
        ("mechanism",         "Mechanism"),
        ("water_resistance",  "Water Resistance"),
        ("net_weight_grams",  "Net Weight (gms)"),
        ("product_length_cm", "Product Length (cm)"),
        ("product_width_cm",  "Product Width (cm)"),
    ]
    lines = []
    for key, label in fact_map:
        val = analysis.get(key)
        if val is not None:
            lines.append(f"  - {label}: {val}")
    visible = analysis.get("all_visible_text", [])
    if visible:
        lines.append(f"  - All text visible in images: {', '.join(visible)}")
    confidence = analysis.get("confidence", "")
    if confidence:
        lines.append(f"  - Analysis note: {confidence}")
    return lines


def _title_case(text: str) -> str:
    MINOR = {"a", "an", "the", "and", "but", "or", "for", "nor",
              "on", "at", "to", "by", "in", "of", "up", "with", "vs"}

    def _cap(token: str) -> str:
        if token.isupper() and len(token) > 1:
            return token
        if "-" in token:
            return "-".join(_cap(p) for p in token.split("-"))
        return token[0].upper() + token[1:].lower() if token else token

    words = text.split()
    return " ".join(
        w.lower() if i > 0 and w.lower() in MINOR else _cap(w)
        for i, w in enumerate(words)
    )


def _sentence_case(text: str) -> str:
    if not text:
        return text
    sentences = re.split(r"(?<=[.!?])\s+", text)
    return " ".join(s[0].upper() + s[1:] if s else s for s in sentences)


# Public re-exports for tests
__all__ = [
    "ListingService",
    "ProductResult",
    "TokenUsage",
    "quality_to_dict",
    "_sanitize_dropdowns",
    "_extract_json",
]
