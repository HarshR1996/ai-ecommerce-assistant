"""
Phase 3 — Task 2: CSV Generator POC

Generates a populated Meesho Excel template from product images.
Uses a two-pass pipeline per product:
  Pass 1 — Structured image analysis (extracts model number, specs, visible text)
  Pass 2 — Listing generation (uses Pass 1 facts as ground truth)

Supports single or multi-product batch (one row per product in the same file).

Usage:
    # Single product via image files
    python prototypes/csv_generator_poc.py \\
        --image "sample_data/product 1/1.png" \\
        --price 999 --mrp 3999 --field "Inventory=200"

    # Multi-product batch via folders (one folder = one product row)
    python prototypes/csv_generator_poc.py \\
        --product "sample_data/product 1" \\
        --product "sample_data/product 2" \\
        --product "sample_data/product 3" \\
        --product "sample_data/product 4" \\
        --price 999 --mrp 3999 --field "Inventory=200"

Requires:
    .env with GOOGLE_CLOUD_PROJECT (and optionally VERTEX_AI_LOCATION)
    pip install python-dotenv google-genai openpyxl
    Auth: gcloud auth application-default login  (local dev)
    Prod: service account with roles/aiplatform.user is picked up automatically via ADC
"""

import argparse
import difflib
import json
import os
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

# ---------------------------------------------------------------------------
# Dependency check
# ---------------------------------------------------------------------------
_missing = []
try:
    from dotenv import load_dotenv
except ImportError:
    _missing.append("python-dotenv")
try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:
    _missing.append("google-genai")
try:
    from openpyxl import load_workbook
    from openpyxl.utils import column_index_from_string
except ImportError:
    _missing.append("openpyxl")

if _missing:
    print(f"ERROR: Missing packages: {', '.join(_missing)}")
    print(f"       pip install {' '.join(_missing)}")
    sys.exit(1)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = (
    REPO_ROOT
    / "sample_data"
    / "Chronograph-Watches-12392-EXTERNAL-MeeshoTemplate2PricesGSTIN.xlsx"
)

SYSTEM_SHEETS = {"Instructions", "Example Sheet", "Validation Sheet", "Return Reasons"}
FORMULA_COLUMNS = {"G", "T", "U", "V"}
SKIP_COLUMNS = FORMULA_COLUMNS | {"A", "B", "C"}

HEADER_ROW = 3
FIRST_DATA_ROW = 5
GEMINI_MODEL = "gemini-2.5-flash"

MIME_MAP = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}

# Fields normalised to Title Case after AI generation
TITLE_CASE_FIELDS = {
    "Product Name", "Brand Name", "Generic Name", "Color", "Dial Color",
    "Strap Colour", "Dial Design", "Dial Shape", "Display Type",
    "Mechanism", "Occasion", "Power Source",
}

# Fields that have list validations in the template but must be written as free text
DROPDOWN_BYPASS = {"Group ID"}

# Fields that must not be empty in the final output
REQUIRED_FIELDS = {
    "Product Name", "Meesho Price", "MRP", "GST %", "SKU ID",
    "Brand Name", "Country of Origin", "Net Quantity (N)", "Inventory",
}

# Category-specific defaults for fields that cannot be read from most product images
CATEGORY_DEFAULTS: dict[str, dict[str, int | str]] = {
    "Chronograph Watches": {
        "Net Weight (gms)": 120,
        "Product Length": 4,
        "Product Width": 4,
        "Product Dimension Unit": "cm",
    },
}


# Module-level Vertex AI client — initialised once in main()
_gemini_client: genai.Client | None = None


# ---------------------------------------------------------------------------
# Template helpers
# ---------------------------------------------------------------------------

def _find_data_sheet(wb):
    for name in wb.sheetnames:
        if name not in SYSTEM_SHEETS:
            return wb[name]
    raise RuntimeError(f"No data sheet found. Sheets: {wb.sheetnames}")


def _extract_field_name(raw: str) -> str:
    for line in raw.split("\n"):
        s = line.strip()
        if s:
            return s
    return raw.strip()


def _read_column_map(ws) -> dict[str, str]:
    return {
        cell.column_letter: _extract_field_name(str(cell.value))
        for cell in ws[HEADER_ROW]
        if cell.value is not None
    }


def _read_dropdown_options(wb, ws_data) -> dict[str, list[str]]:
    ws_val = wb["Validation Sheet"]
    col_map = _read_column_map(ws_data)

    list_cols: set[str] = set()
    for dv in ws_data.data_validations.dataValidation:
        if dv.type == "list":
            for col in set(re.findall(r"([A-Z]+)\d+", str(dv.sqref))):
                list_cols.add(col)

    options: dict[str, list[str]] = {}
    for col_letter in list_cols:
        field_name = col_map.get(col_letter, col_letter)
        col_idx = column_index_from_string(col_letter)
        vals = [
            str(cell.value).strip()
            for row in ws_val.iter_rows(min_row=3, min_col=col_idx, max_col=col_idx)
            for cell in row
            if cell.value is not None and str(cell.value).strip()
        ]
        if vals:
            options[field_name] = vals

    return options


def _extract_template_category(wb) -> str:
    ws = _find_data_sheet(wb)
    name = ws.title
    for suffix in (" Fill this", "-Fill this", " fill this"):
        if suffix.lower() in name.lower():
            name = name[: name.lower().index(suffix.lower())]
            break
    return name.replace("-", " ").strip()


# ---------------------------------------------------------------------------
# Value cleaning
# ---------------------------------------------------------------------------

def _clean_value(val):
    """Convert whole-number floats to ints. Never write decimals."""
    if isinstance(val, float) and val.is_integer():
        return int(val)
    if isinstance(val, str):
        stripped = val.strip()
        try:
            f = float(stripped)
            if f.is_integer():
                return int(f)
        except ValueError:
            pass
    return val


def _title_case(text: str) -> str:
    """Title Case preserving all-caps brands, handling apostrophes and hyphens."""
    MINOR = {"a", "an", "the", "and", "but", "or", "for", "nor",
              "on", "at", "to", "by", "in", "of", "up", "with", "vs"}

    def _cap_token(token: str) -> str:
        if token.isupper() and len(token) > 1:
            return token  # preserve all-caps abbreviations/brands
        if "-" in token:
            return "-".join(_cap_token(p) for p in token.split("-"))
        return token[0].upper() + token[1:].lower() if token else token

    words = text.split()
    return " ".join(
        word.lower() if i > 0 and word.lower() in MINOR else _cap_token(word)
        for i, word in enumerate(words)
    )


def _sentence_case(text: str) -> str:
    if not text:
        return text
    sentences = re.split(r"(?<=[.!?])\s+", text)
    return " ".join(s[0].upper() + s[1:] if s else s for s in sentences)


# ---------------------------------------------------------------------------
# Dropdown sanitization
# ---------------------------------------------------------------------------

def _sanitize_dropdowns(
    field_values: dict,
    dropdown_options: dict[str, list[str]],
) -> tuple[dict, list[str]]:
    result = dict(field_values)
    log = []

    for field, options in dropdown_options.items():
        if field in DROPDOWN_BYPASS:
            continue
        val = result.get(field)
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
            corrected = str_options[[o.lower() for o in str_options].index(matches[0])]
            log.append(f"CORRECTED  '{field}': {val!r} -> {corrected!r}")
            result[field] = corrected
        else:
            log.append(f"BLANKED    '{field}': {val!r} has no match in dropdown")
            result[field] = None

    return result, log


# ---------------------------------------------------------------------------
# Pass 1 — Structured product analysis
# ---------------------------------------------------------------------------

def _build_analysis_prompt(template_category: str) -> str:
    return f"""You are a product analyst for Indian e-commerce. Your task is to extract ONLY
observable, verifiable facts from the product image(s). This is a {template_category}.

Read every image carefully including watch face, case back, strap, packaging, and any labels.

Return a JSON object with exactly these keys. Set a value to null if it is NOT
clearly visible or readable in the images — do NOT guess or estimate.

{{
  "model_number": "<exact model number printed on product/packaging, or null>",
  "brand": "<brand name exactly as printed, or null>",
  "dial_color": "<primary dial/face color, or null>",
  "dial_design": "<description of dial layout e.g. Multi Sub-dial Chronograph, or null>",
  "case_shape": "<Round | Square | Oval | Rectangular | other, or null>",
  "case_material": "<e.g. Stainless Steel, Alloy, Plastic, or null>",
  "strap_color": "<strap/bracelet color, or null>",
  "strap_material": "<e.g. Leather, Stainless Steel, Silicone, or null>",
  "display_type": "<Analog | Digital | Analog-Digital, or null>",
  "mechanism": "<Quartz | Automatic | Manual | Solar, or null>",
  "water_resistance": "<e.g. 3ATM, 5ATM, 50M — only if printed; null otherwise>",
  "net_weight_grams": "<integer grams if printed on packaging; null otherwise>",
  "product_length_cm": "<decimal cm if printed on packaging; null otherwise>",
  "product_width_cm": "<decimal cm if printed on packaging; null otherwise>",
  "distinguishing_features": ["<feature 1>", "<feature 2>"],
  "all_visible_text": ["<every word/number readable in ANY image>"],
  "confidence": "<one sentence: what you read vs what you estimated>"
}}

CRITICAL RULES:
- model_number is the HIGHEST priority — read it character by character from the product
- all_visible_text must include EVERYTHING legible: brand, model, numbers, labels, markings
- null means not visible. Never put a guessed value where null belongs.
- Return ONLY the JSON object. No markdown, no explanation."""


def _analyze_product(
    images: list[tuple[bytes, str]],
    template_category: str,
) -> dict:
    """Pass 1: extract structured facts from product images with high thinking budget."""
    client = _gemini_client
    contents = [
        genai_types.Part.from_bytes(data=img_bytes, mime_type=mime)
        for img_bytes, mime in images
    ]
    contents.append(genai_types.Part.from_text(text=_build_analysis_prompt(template_category)))

    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=contents,
        config=genai_types.GenerateContentConfig(
            temperature=0,
            thinking_config=genai_types.ThinkingConfig(thinking_budget=4096),
        ),
    )

    raw = response.text.strip()
    raw = re.sub(r"```(?:json)?\s*", "", raw).strip().rstrip("`")
    start, end = raw.find("{"), raw.rfind("}") + 1
    if start == -1 or end == 0:
        return {}
    try:
        return json.loads(raw[start:end])
    except json.JSONDecodeError:
        return {}


# ---------------------------------------------------------------------------
# Pass 2 — Listing generation (uses Pass 1 analysis as ground truth)
# ---------------------------------------------------------------------------

def _build_listing_prompt(
    col_map: dict[str, str],
    dropdown_options: dict[str, list[str]],
    product_name: str,
    price: int | float,
    mrp: int | float,
    template_category: str,
    analysis: dict,
    image_count: int = 1,
    user_fields: dict[str, str] | None = None,
) -> str:
    user_fields = user_fields or {}
    system_skip = {col_map[c] for c in SKIP_COLUMNS if c in col_map}
    user_provided = set(user_fields.keys()) | {"Group ID"}

    field_lines = []
    for col_letter, field_name in col_map.items():
        if field_name in system_skip or field_name in user_provided:
            continue
        if field_name in dropdown_options:
            opts = dropdown_options[field_name]
            sample = " | ".join(opts[:40])
            suffix = " | ..." if len(opts) > 40 else ""
            field_lines.append(f'  "{field_name}": DROPDOWN [{sample}{suffix}]')
        else:
            field_lines.append(f'  "{field_name}": free text / number')

    fields_block = "\n".join(field_lines)

    user_context = ""
    if user_fields:
        lines = "\n".join(f"  - {k}: {v}" for k, v in user_fields.items())
        user_context = (
            f"\nUSER-PROVIDED VALUES (already set — do NOT include in JSON output):\n{lines}\n"
        )

    # Build confirmed facts block from Pass 1 analysis
    facts_lines = []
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
    for key, label in fact_map:
        val = analysis.get(key)
        if val is not None:
            facts_lines.append(f"  - {label}: {val}")

    visible_text = analysis.get("all_visible_text", [])
    if visible_text:
        facts_lines.append(f"  - All text visible in images: {', '.join(visible_text)}")

    confidence = analysis.get("confidence", "")
    if confidence:
        facts_lines.append(f"  - Analysis note: {confidence}")

    facts_block = (
        "CONFIRMED PRODUCT FACTS (extracted from images — treat as ground truth):\n"
        + "\n".join(facts_lines)
        + "\nDo NOT contradict these facts. Map them directly to the corresponding fields.\n"
        if facts_lines else ""
    )

    return f"""You are a Meesho product listing specialist for Indian e-commerce.
Category: "{template_category}"

{image_count} reference image(s) provided. Analyze ALL images as views of the same product.

{facts_block}
PRODUCT CONTEXT:
- Name hint: {product_name}
- Meesho Price: Rs {price}
- MRP: Rs {mrp}
{user_context}
OUTPUT: Return ONLY a valid JSON object. No markdown, no fences, no explanation.
Must start with {{ and end with }}.

RULES:
1. DROPDOWN fields — use ONLY an exact value from the provided list (case-sensitive).
2. All numbers — whole numbers only, never decimals (write 999 not 999.0).
3. Product Name — max 60 chars, keyword-rich (brand + key feature + material).
4. Product Description — 3-5 sentences for an Indian buyer, sentence case.
5. Inventory — 100 unless user-overridden.
6. Country of Origin — "India" unless clearly imported.
7. Net Weight (gms) — use CONFIRMED FACTS value if available, else 120 for watches.
8. Product Length — use CONFIRMED FACTS value if available, else 4 (in cm).
9. Product Width — use CONFIRMED FACTS value if available, else 4 (in cm).
10. Product Dimension Unit — "cm".
11. Net Quantity (N) — "1".
12. Manufacturer/Packer Name — brand name or "Generic Brand".
13. Manufacturer/Packer Address — "123 Business Park, Mumbai, Maharashtra".
14. Manufacturer/Packer Pincode — "400001" (6-digit string).
15. Brand Name — use CONFIRMED FACTS brand exactly.
16. Image 1-4 fields — "" (uploaded separately).
17. All pincodes — 6-digit number as a string.

FIELDS TO FILL:
{fields_block}

Return the JSON now:"""


# ---------------------------------------------------------------------------
# Category check prompt
# ---------------------------------------------------------------------------

def _build_category_check_prompt(template_category: str) -> str:
    return (
        f'Does the product shown in these images belong to the category "{template_category}"?\n'
        "Reply with exactly one word: YES or NO."
    )


# ---------------------------------------------------------------------------
# Gemini call (shared)
# ---------------------------------------------------------------------------

def _call_gemini(
    images: list[tuple[bytes, str]],
    prompt: str,
    thinking_budget: int = 0,
    max_retries: int = 3,
) -> str:
    import time

    client = _gemini_client
    contents = [
        genai_types.Part.from_bytes(data=img_bytes, mime_type=mime)
        for img_bytes, mime in images
    ]
    contents.append(genai_types.Part.from_text(text=prompt))

    cfg: dict = {"temperature": 0.2}
    if thinking_budget > 0:
        cfg["thinking_config"] = genai_types.ThinkingConfig(thinking_budget=thinking_budget)

    last_exc: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=contents,
                config=genai_types.GenerateContentConfig(**cfg),
            )
            return response.text.strip()
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries:
                wait = 5 * attempt
                print(f"    [retry {attempt}/{max_retries}] network error, waiting {wait}s...")
                time.sleep(wait)
    raise last_exc


# ---------------------------------------------------------------------------
# JSON extraction
# ---------------------------------------------------------------------------

def _extract_json(text: str) -> dict:
    text = re.sub(r"```(?:json)?\s*", "", text).strip().rstrip("`").strip()
    start = text.find("{")
    end = text.rfind("}") + 1
    if start == -1 or end == 0:
        raise ValueError(f"No JSON found:\n{text[:600]}")
    return json.loads(text[start:end])


# ---------------------------------------------------------------------------
# User field parsing
# ---------------------------------------------------------------------------

def _parse_user_fields(field_args: list[str] | None) -> dict[str, str]:
    if not field_args:
        return {}
    result = {}
    for entry in field_args:
        if "=" not in entry:
            print(f"  WARNING: Ignoring malformed --field: {entry!r}  (expected Key=Value)")
            continue
        key, _, val = entry.partition("=")
        result[key.strip()] = val.strip()
    return result


# ---------------------------------------------------------------------------
# Image loading
# ---------------------------------------------------------------------------

def _load_images_from_folder(folder: Path) -> list[tuple[bytes, str]]:
    images = [
        (f.read_bytes(), MIME_MAP[f.suffix.lower()])
        for f in sorted(folder.iterdir())
        if f.suffix.lower() in MIME_MAP
    ]
    if not images:
        raise FileNotFoundError(f"No supported images found in: {folder}")
    return images


# ---------------------------------------------------------------------------
# Post-processing: casing normalization
# ---------------------------------------------------------------------------

def _normalize_casing(products: list[dict]) -> None:
    brand_values = [
        p["fields"].get("Brand Name", "")
        for p in products if p["fields"].get("Brand Name")
    ]
    if brand_values:
        canonical_brand = Counter(brand_values).most_common(1)[0][0]
        for p in products:
            if p["fields"].get("Brand Name"):
                p["fields"]["Brand Name"] = canonical_brand

    for p in products:
        fields = p["fields"]
        canonical = fields.get("Brand Name", "")

        for field in TITLE_CASE_FIELDS:
            val = fields.get(field)
            if val and isinstance(val, str) and field not in p.get("user_fields", {}):
                fields[field] = _title_case(val)

        name = fields.get("Product Name", "")
        if name and canonical:
            pattern = re.compile(re.escape(canonical), re.IGNORECASE)
            fields["Product Name"] = pattern.sub(canonical, name)

        desc = fields.get("Product Description", "")
        if desc and isinstance(desc, str) and "Product Description" not in p.get("user_fields", {}):
            fields["Product Description"] = _sentence_case(desc)


# ---------------------------------------------------------------------------
# Post-processing: unique SKU / Style IDs
# ---------------------------------------------------------------------------

def _ensure_unique_ids(products: list[dict]) -> None:
    skus = [p["fields"].get("SKU ID", "") for p in products]

    if len(set(s for s in skus if s)) == len(products) and all(skus):
        for p in products:
            p["fields"]["Product ID / Style ID"] = p["fields"].get("SKU ID", "")
        return

    first_sku = next((s for s in skus if s), "")
    if first_sku:
        base = re.sub(r"[-_]?\d+$", "", first_sku).rstrip("-").rstrip("_")
    else:
        brand = products[0]["fields"].get("Brand Name", "PROD")
        brand_part = re.sub(r"[^A-Za-z0-9]", "", brand)[:4].upper()
        base = f"{brand_part}-CHR"

    for i, p in enumerate(products, start=1):
        unique_sku = f"{base}-{i:03d}"
        p["fields"]["SKU ID"] = unique_sku
        p["fields"]["Product ID / Style ID"] = unique_sku


# ---------------------------------------------------------------------------
# Post-processing: smart Group ID assignment (model-number first)
# ---------------------------------------------------------------------------

def _assign_group_ids_smart(products: list[dict]) -> None:
    """
    Assign Group IDs using a model-number-first strategy:
    - If all products have a readable model_number from Pass 1 analysis:
        same model number → same group, different → different group (no Gemini call)
    - Otherwise fall back to Gemini with rich analysis facts (not just names/colors)
    """
    if len(products) == 1:
        products[0]["fields"]["Group ID"] = "GRP-1"
        return

    model_numbers = [p.get("analysis", {}).get("model_number") for p in products]
    all_have_model = all(m for m in model_numbers)

    if all_have_model:
        # Group deterministically by model number — no Gemini call needed
        model_to_group: dict[str, str] = {}
        counter = 1
        for p, model in zip(products, model_numbers):
            if model not in model_to_group:
                model_to_group[model] = f"GRP-{counter}"
                counter += 1
            p["fields"]["Group ID"] = model_to_group[model]
        return

    # Fallback: Gemini grouping with rich analysis facts
    summaries = []
    for i, p in enumerate(products, start=1):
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
            f"  Distinguishing features: {a.get('distinguishing_features', [])}\n"
            f"  Visible text: {a.get('all_visible_text', [])}"
        )

    prompt = (
        f"You are analysing {len(products)} products to group VARIATIONS together.\n\n"
        "DEFINITION: Two products are VARIATIONS only if they are the SAME model "
        "(same design, dial layout, mechanism) but differ ONLY in colour or strap material.\n"
        "If their model numbers, dial designs, case shapes, or mechanisms differ — "
        "they are DIFFERENT PRODUCTS and must get DIFFERENT group IDs.\n\n"
        "When in doubt, assign DIFFERENT group IDs (err on the side of separation).\n\n"
        "Products:\n" + "\n\n".join(summaries) + "\n\n"
        f"Return ONLY a JSON array of exactly {len(products)} group ID strings.\n"
        "Use GRP-1, GRP-2, ... in order of first appearance.\n"
        f"Example (all different): {json.dumps([f'GRP-{i}' for i in range(1, len(products)+1)])}\n"
        "Return the JSON array now:"
    )

    client = _gemini_client
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=[genai_types.Part.from_text(text=prompt)],
        config=genai_types.GenerateContentConfig(
            temperature=0,
            thinking_config=genai_types.ThinkingConfig(thinking_budget=8000),
        ),
    )

    raw = re.sub(r"```(?:json)?\s*", "", response.text.strip()).strip().rstrip("`")
    start, end = raw.find("["), raw.rfind("]") + 1
    if start == -1 or end == 0:
        raise ValueError(f"No JSON array in group-ID response: {raw[:300]}")

    group_ids: list[str] = json.loads(raw[start:end])
    if len(group_ids) != len(products):
        raise ValueError(f"Group ID count mismatch: expected {len(products)}, got {len(group_ids)}")

    for p, gid in zip(products, group_ids):
        p["fields"]["Group ID"] = gid


# ---------------------------------------------------------------------------
# Post-processing: category defaults for unmeasurable fields
# ---------------------------------------------------------------------------

def _apply_category_defaults(products: list[dict], template_category: str) -> None:
    """
    Fill empty fields with category-specific safe defaults.
    Only applies when:
      - The field is empty/null after AI generation
      - The Pass 1 analysis confirmed the value was not visible (null in analysis)
    Tracks which fields were defaulted in product["default_fields"].
    """
    defaults = CATEGORY_DEFAULTS.get(template_category, {})
    if not defaults:
        return

    # Map default field names to analysis keys for checking
    analysis_key_map = {
        "Net Weight (gms)":       "net_weight_grams",
        "Product Length":         "product_length_cm",
        "Product Width":          "product_width_cm",
        "Product Dimension Unit": None,  # always apply if other dims are defaulted
    }

    for p in products:
        fields = p["fields"]
        analysis = p.get("analysis", {})
        default_fields: set[str] = p.setdefault("default_fields", set())
        dims_defaulted = False

        for field, default_val in defaults.items():
            current = fields.get(field)
            is_empty = current is None or current == "" or str(current).strip() == ""
            if not is_empty:
                continue

            # Check if analysis found a real value — if so, don't default
            analysis_key = analysis_key_map.get(field)
            if analysis_key and analysis.get(analysis_key) is not None:
                continue  # analysis has the real value; listing prompt should have used it

            fields[field] = default_val
            default_fields.add(field)
            if field in ("Product Length", "Product Width"):
                dims_defaulted = True

        # If dimensions were defaulted, also ensure the unit is set
        if dims_defaulted and fields.get("Product Dimension Unit") in (None, ""):
            fields["Product Dimension Unit"] = defaults.get("Product Dimension Unit", "cm")
            default_fields.add("Product Dimension Unit")


# ---------------------------------------------------------------------------
# Post-processing: quality validation
# ---------------------------------------------------------------------------

def _validate_quality(products: list[dict]) -> list[str]:
    """
    Check all products for common issues. Returns a list of warning strings.
    Does not block output — warns only.
    """
    warnings = []
    all_skus = [p["fields"].get("SKU ID", "") for p in products]

    for i, p in enumerate(products, start=1):
        label = p["label"]
        fields = p["fields"]

        # Required fields must not be empty
        for field in REQUIRED_FIELDS:
            val = fields.get(field)
            if val is None or str(val).strip() == "":
                warnings.append(f"  [{label}] MISSING required field: '{field}'")

        # Product Name length
        name = fields.get("Product Name", "")
        if len(str(name)) > 60:
            warnings.append(
                f"  [{label}] Product Name too long ({len(str(name))} chars, max 60): {str(name)[:50]}..."
            )

        # Numeric fields should be numbers
        for num_field in ("Meesho Price", "MRP", "Inventory", "Net Weight (gms)"):
            val = fields.get(num_field)
            if val is not None and val != "":
                try:
                    float(str(val))
                except (ValueError, TypeError):
                    warnings.append(f"  [{label}] '{num_field}' is not a number: {val!r}")

    # Duplicate SKU check
    seen: dict[str, str] = {}
    for p in products:
        sku = p["fields"].get("SKU ID", "")
        if sku and sku in seen:
            warnings.append(
                f"  Duplicate SKU '{sku}': appears in both '{seen[sku]}' and '{p['label']}'"
            )
        elif sku:
            seen[sku] = p["label"]

    return warnings


# ---------------------------------------------------------------------------
# Write all products to template
# ---------------------------------------------------------------------------

def _write_all_products(
    products: list[dict],
    dropdown_options: dict[str, list[str]],
    output_path: Path,
) -> list[dict]:
    shutil.copy(TEMPLATE_PATH, output_path)
    wb = load_workbook(output_path, data_only=False)
    ws = _find_data_sheet(wb)
    col_map = _read_column_map(ws)
    name_to_col = {v: k for k, v in col_map.items()}

    summaries = []

    for idx, product in enumerate(products):
        row_num = FIRST_DATA_ROW + idx
        sanitized, dropdown_log = _sanitize_dropdowns(product["fields"], dropdown_options)

        written = 0
        for field_name, value in sanitized.items():
            col_letter = name_to_col.get(field_name)
            if col_letter is None or col_letter in FORMULA_COLUMNS:
                continue
            clean = _clean_value(value)
            ws[f"{col_letter}{row_num}"] = clean if clean not in ("", None) else None
            written += 1

        summaries.append({
            "product": product["label"],
            "row": row_num,
            "written": written,
            "dropdown_log": dropdown_log,
            "group_id": product["fields"].get("Group ID", ""),
        })

    wb.save(output_path)
    wb.close()
    return summaries


# ---------------------------------------------------------------------------
# Preview printer
# ---------------------------------------------------------------------------

def _print_product_preview(product: dict, row_num: int) -> None:
    label = product["label"]
    fields = product["fields"]
    user_fields = product.get("user_fields", {})
    analysis = product.get("analysis", {})
    default_fields = product.get("default_fields", set())

    # Which field names came directly from analysis
    analysis_field_map = {
        "Brand Name":         "brand",
        "Color":              "dial_color",
        "Dial Color":         "dial_color",
        "Strap Colour":       "strap_color",
        "Dial Shape":         "case_shape",
        "Display Type":       "display_type",
        "Mechanism":          "mechanism",
        "Water Resistance":   "water_resistance",
        "Net Weight (gms)":   "net_weight_grams",
        "Product Length":     "product_length_cm",
        "Product Width":      "product_width_cm",
    }

    model_no = analysis.get("model_number", "-")
    group_id = fields.get("Group ID", "-")
    sku = fields.get("SKU ID", "-")

    print(f"\n  [{label}]  row {row_num}  |  Model: {model_no}  |  Group: {group_id}  |  SKU: {sku}")

    key_fields = [
        "Product Name", "Brand Name", "Color", "Meesho Price", "MRP",
        "GST %", "Country of Origin", "Net Weight (gms)",
        "Product Length", "Product Width", "Inventory",
    ]
    for field in key_fields:
        val = _clean_value(fields.get(field, "-"))
        if isinstance(val, str) and len(val) > 58:
            val = val[:55] + "..."

        if field in user_fields:
            tag = "[USER    ]"
        elif field in default_fields:
            tag = "[DEFAULT ]"
        elif analysis_field_map.get(field) and analysis.get(analysis_field_map[field]) is not None:
            tag = "[ANALYSIS]"
        else:
            tag = "[AI      ]"

        print(f"    {tag} {field:<28} {val}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    global _gemini_client
    load_dotenv(REPO_ROOT / ".env")
    project = os.getenv("GOOGLE_CLOUD_PROJECT")
    if not project:
        print("ERROR: GOOGLE_CLOUD_PROJECT not set. Copy .env.example -> .env and fill in your GCP project ID.")
        sys.exit(1)
    location = os.getenv("VERTEX_AI_LOCATION", "us-central1")
    _gemini_client = genai.Client(vertexai=True, project=project, location=location)

    parser = argparse.ArgumentParser(
        description="Meesho CSV Generator POC — product images -> populated Excel"
    )
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument(
        "--image", action="append", metavar="PATH",
        help="Image file for a single product. Repeat for multiple reference images.",
    )
    grp.add_argument(
        "--product", action="append", metavar="FOLDER",
        help="Folder of reference images for one product. Repeat for batch.",
    )
    parser.add_argument("--name", default="Product", help="Name hint (applies to all products)")
    parser.add_argument("--price", type=float, default=999.0, help="Selling price in Rs")
    parser.add_argument("--mrp", type=float, default=1499.0, help="MRP in Rs")
    parser.add_argument(
        "--field", action="append", metavar="NAME=VALUE",
        help="Field override applied to every product. E.g. --field 'Inventory=200'",
    )
    parser.add_argument("--output", default=None, help="Output .xlsx path")
    args = parser.parse_args()

    user_fields = _parse_user_fields(args.field)
    user_fields.setdefault("Meesho Price", str(_clean_value(args.price)))
    user_fields.setdefault("MRP", str(_clean_value(args.mrp)))

    if args.image:
        image_paths = [Path(p) for p in args.image]
        for p in image_paths:
            if not p.exists():
                print(f"ERROR: Image not found: {p}")
                sys.exit(1)
        product_specs = [{"label": image_paths[0].stem, "paths": image_paths}]
    else:
        product_specs = []
        for folder_str in args.product:
            folder = Path(folder_str)
            if not folder.is_dir():
                print(f"ERROR: Not a directory: {folder}")
                sys.exit(1)
            product_specs.append({"label": folder.name, "folder": folder})

    stem = product_specs[0]["label"].replace(" ", "_")
    output_path = (
        Path(args.output)
        if args.output
        else REPO_ROOT / "output" / f"{stem}_batch.xlsx"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # ── Step 1: Load template ────────────────────────────────────────────────
    print(f"\n[1] Loading template...")
    wb = load_workbook(TEMPLATE_PATH, data_only=False)
    ws_data = _find_data_sheet(wb)
    col_map = _read_column_map(ws_data)
    dropdown_options = _read_dropdown_options(wb, ws_data)
    template_category = _extract_template_category(wb)
    wb.close()
    print(f"    Category : {template_category}")
    print(f"    Columns  : {len(col_map)}  |  Dropdowns: {len(dropdown_options)}")
    print(f"    Products : {len(product_specs)}")
    if user_fields:
        print(f"    Overrides: {list(user_fields.keys())}")

    # ── Steps 2-N: Per-product pipeline ─────────────────────────────────────
    ready_products: list[dict] = []

    for pidx, spec in enumerate(product_specs, start=1):
        label = spec["label"]
        print(f"\n[{pidx + 1}] '{label}'")

        if "paths" in spec:
            images = [
                (p.read_bytes(), MIME_MAP.get(p.suffix.lower(), "image/jpeg"))
                for p in spec["paths"]
            ]
        else:
            try:
                images = _load_images_from_folder(spec["folder"])
            except FileNotFoundError as e:
                print(f"    ERROR: {e} — skipping.")
                continue

        total_kb = sum(len(b) for b, _ in images) // 1024
        print(f"    {len(images)} image(s), {total_kb} KB")

        # Category check
        print(f"    Checking category against '{template_category}'...")
        cat_reply = _call_gemini(
            images, _build_category_check_prompt(template_category)
        ).upper()

        if "NO" in cat_reply and "YES" not in cat_reply:
            print(
                f"    ERROR: Category mismatch — product does not appear to be "
                f"'{template_category}' (got: {cat_reply!r}).\n"
                f"           Use the correct Meesho template for this product category."
            )
            continue

        # Pass 1: structured image analysis
        print(f"    Pass 1: Analysing product (thinking_budget=4096)...")
        analysis = _analyze_product(images, template_category)
        model_no = analysis.get("model_number") or "not readable"
        brand = analysis.get("brand") or "unknown"
        print(f"    Model: {model_no}  |  Brand: {brand}")

        # Pass 2: listing generation using analysis as ground truth
        print(f"    Pass 2: Generating listing (thinking_budget=1024)...")
        prompt = _build_listing_prompt(
            col_map, dropdown_options, args.name,
            _clean_value(args.price), _clean_value(args.mrp),
            template_category, analysis,
            image_count=len(images), user_fields=user_fields,
        )
        raw = _call_gemini(images, prompt, thinking_budget=1024)

        try:
            ai_values = _extract_json(raw)
        except (json.JSONDecodeError, ValueError) as exc:
            print(f"    ERROR: Could not parse Gemini JSON: {exc}")
            print(f"    Raw (first 400): {raw[:400]}")
            continue

        field_values = {**ai_values, **user_fields}
        print(f"    {len(ai_values)} AI fields + {len(user_fields)} user overrides")

        ready_products.append({
            "label": label,
            "fields": field_values,
            "user_fields": user_fields,
            "analysis": analysis,
            "default_fields": set(),
        })

    if not ready_products:
        print("\nNo products passed validation — nothing to write.")
        sys.exit(1)

    # ── Post-processing ──────────────────────────────────────────────────────
    n = len(product_specs)
    print(f"\n[{n + 2}] Post-processing {len(ready_products)} product(s)...")

    print("    Normalising casing...")
    _normalize_casing(ready_products)

    print("    Ensuring unique SKU / Style IDs...")
    _ensure_unique_ids(ready_products)

    print("    Assigning Group IDs (model-number first)...")
    try:
        _assign_group_ids_smart(ready_products)
        model_nos = [p.get("analysis", {}).get("model_number") for p in ready_products]
        method = "model numbers" if all(model_nos) else "Gemini visual analysis"
        print(f"    Group IDs assigned via {method}")
    except Exception as e:
        print(f"    WARNING: Group ID assignment failed ({e}). Defaulting each to unique group.")
        for i, p in enumerate(ready_products, start=1):
            p["fields"].setdefault("Group ID", f"GRP-{i}")

    print("    Applying category defaults for empty fields...")
    _apply_category_defaults(ready_products, template_category)

    print("    Running quality validation...")
    warnings = _validate_quality(ready_products)

    # ── Write Excel ──────────────────────────────────────────────────────────
    print(f"\n[{n + 3}] Writing Excel...")
    summaries = _write_all_products(ready_products, dropdown_options, output_path)

    # ── Preview ──────────────────────────────────────────────────────────────
    print("\n--- Listing Preview ---")
    for summary, product in zip(summaries, ready_products):
        _print_product_preview(product, summary["row"])
        if summary["dropdown_log"]:
            for entry in summary["dropdown_log"]:
                print(f"      Dropdown: {entry.strip()}")

    if warnings:
        print("\n--- Quality Warnings ---")
        for w in warnings:
            print(w)
    else:
        print("\n--- Quality Check: all required fields present ---")

    sep = "-" * 64
    print(f"\n{sep}")
    print(f"  Output : {output_path}")
    print(f"  Rows   : {len(ready_products)} product(s)  "
          f"(rows {FIRST_DATA_ROW}-{FIRST_DATA_ROW + len(ready_products) - 1})")
    for s in summaries:
        print(f"    Row {s['row']}  {s['product']:<22}  "
              f"Group: {s['group_id']:<8}  {s['written']} cols written")
    print(f"{sep}\n")


if __name__ == "__main__":
    main()
