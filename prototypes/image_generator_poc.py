"""
Phase 3 - Task 3: Image Generator POC

Generates 4 Meesho-compliant product images from 2-4 reference photos.
Uses chained generation for visual consistency:
  Pass 1: Visual analysis with gemini-2.5-flash (describes the product as JSON)
  Pass 2: Image generation with gemini-2.5-flash-image (4 slots)
    Slot 1: white_bg_main    - inputs: refs + description + white-bg prompt
    Slot 2: alternate_angle  - inputs: refs + Image_1 + description + angle prompt
    Slot 3: close_up         - inputs: refs + Image_1 + description + close-up prompt
    Slot 4: lifestyle        - inputs: refs + Image_1 + description + lifestyle prompt

Usage:
    python prototypes/image_generator_poc.py --product "sample_data/product 1"

Requires:
    .env with GOOGLE_CLOUD_PROJECT (and optionally VERTEX_AI_LOCATION)
    pip install python-dotenv google-genai Pillow
    Auth: gcloud auth application-default login  (local dev)
    Prod: service account with roles/aiplatform.user (picked up via ADC)
"""

import argparse
import io
import json
import os
import re
import sys
import time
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
    from google import genai
    from google.genai import types as genai_types
except ImportError:
    _missing.append("google-genai")
try:
    from PIL import Image
except ImportError:
    _missing.append("Pillow")

if _missing:
    print(f"ERROR: Missing packages: {', '.join(_missing)}")
    print(f"       pip install {' '.join(_missing)}")
    sys.exit(1)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parent.parent

MODEL_ANALYSIS = "gemini-2.5-flash"
MODEL_IMAGE_GEN = "gemini-2.5-flash-image"

TARGET_SIZE = 1024
JPG_QUALITY = 92
MAX_FILE_SIZE_MB = 2.0
CORNER_SAMPLE_PX = 20
WHITE_THRESHOLD = 235

MIME_MAP = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}

INFOGRAPHIC_CATEGORIES = {
    "watch", "watches", "wrist watch", "chronograph",
    "accessory", "accessories",
    "electronic", "electronics",
    "footwear", "shoe", "shoes", "sandal", "sandals", "boot", "boots", "sneaker", "sneakers",
    "fashion", "clothing", "apparel",
    "saree", "sarees", "kurti", "kurtis", "top", "tops",
    "shirt", "shirts", "t-shirt", "t-shirts", "jean", "jeans", "trouser", "trousers", "legging", "leggings",
}

SHOT_PROMPTS: dict[str, str] = {
    "white_bg_main": """Generate a professional e-commerce product photograph.
- Pure white background (#FFFFFF)
- Product centered, fills 75-85% of the frame
- Studio lighting with a soft natural shadow directly under the product
- Sharp focus on the product, no motion blur
- Square format, 1024x1024 pixels
- Photorealistic, high detail
- NO text, NO watermarks, NO logos overlays, NO borders, NO people
- Match the EXACT product appearance, colors, materials, and design shown in the reference images.""",
    "alternate_angle": """Generate the SAME product as shown in the reference images and the previously generated image.
- View the product from a 45-degree angle (3/4 view)
- Pure white background (#FFFFFF)
- Product centered, fills 75-85% of the frame
- Studio lighting with soft shadow
- Square format, 1024x1024 pixels
- The product must be IDENTICAL in colors, materials, design, and brand details to the reference.
- NO text, NO watermarks, NO logos overlays, NO people.""",
    "close_up": """Generate a close-up detail shot of the SAME product shown in the reference images and the previously generated image.
- Crop to focus on the most distinctive feature (for watches: the dial face; for textiles: the fabric weave; for jewelry: the stone setting)
- Pure white or very subtle neutral background
- Sharp macro focus on the detail
- Studio lighting
- Square format, 1024x1024 pixels
- The product appearance must EXACTLY match the reference images.
- NO text, NO watermarks, NO logos overlays.""",
    "lifestyle": """Generate a lifestyle product photograph of the SAME product shown in the reference images and the previously generated image.
- Place the product on a clean, contextually appropriate surface (for watches: a wooden desk or marble surface; for textiles: a neutral folded fabric; for jewelry: linen or velvet)
- Soft natural lighting
- Product remains dominant, fills 60-75% of the frame
- Shallow depth of field, the product is in sharp focus
- Square format, 1024x1024 pixels
- The product itself must be IDENTICAL in design, color, and details to the reference.
- NO text, NO watermarks, NO logos overlays, NO people in the shot.""",
    "infographic": """Generate a product infographic image for an e-commerce listing.
- Show the SAME product from the reference images, centered on a pure white background
- Add 4-5 clean visual callout labels around the product pointing to its key features
  (e.g. for a watch: 'Water Resistant', 'Genuine Leather Strap', 'Chronograph Function', 'Day-Date Display')
- Use a modern, clean design: thin leader lines from each label pointing to the relevant part of the product
- Callout text inside small rounded pill/badge shapes with a subtle color (light grey or brand-complementary)
- Font must be clear and legible (sans-serif style, dark text on light background)
- Labels should be distributed on the left and right sides of the product
- Callout text must match the product features described below — do not invent features
- Square format, 1024x1024 pixels
- Background: pure white (#FFFFFF)
- NO decorative borders, NO watermarks, NO price text, NO promotional slogans
- The product must EXACTLY match the reference images in color, design, and details""",
}

ANALYSIS_PROMPT = """Analyse the product shown in the reference images and return a detailed visual description as JSON.

The description will be used to regenerate this exact product in new e-commerce listing photos, so be PRECISE about every visible detail. Look at all reference images together — they show the same product from different angles.

Return JSON with these keys:
{
  "product_type": "specific category, e.g. 'analog chronograph wrist watch'",
  "primary_colors": ["main color 1", "main color 2"],
  "accent_colors": ["accent color 1", ...],
  "materials": ["material 1", "material 2", ...],
  "shape": "geometric description, e.g. 'round 42mm dial, rectangular case'",
  "distinctive_features": ["feature 1", "feature 2", ...],
  "brand_markings": "exact visible brand name/logo text, or 'none'",
  "model_markings": "exact visible model number/text, or 'none'",
  "design_style": "e.g. 'minimal sport', 'classic dressy', 'rugged outdoor'",
  "overall_description": "1-2 sentences capturing the product's appearance"
}

Return ONLY the JSON object. No prose before or after. No markdown code fences."""


def _needs_infographic(product_type: str) -> bool:
    pt = product_type.lower()
    return any(kw in pt for kw in INFOGRAPHIC_CATEGORIES)


# Module-level Vertex AI client (initialised in main())
_gemini_client: "genai.Client | None" = None


# ---------------------------------------------------------------------------
# Pass 1 — Visual analysis
# ---------------------------------------------------------------------------

def _analyze_for_image_gen(images: list[tuple[bytes, str]]) -> dict:
    contents: list = [
        genai_types.Part.from_bytes(data=img_bytes, mime_type=mime)
        for img_bytes, mime in images
    ]
    contents.append(genai_types.Part.from_text(text=ANALYSIS_PROMPT))

    raw = _call_text_with_retry(
        model=MODEL_ANALYSIS,
        contents=contents,
        config=genai_types.GenerateContentConfig(
            temperature=0.2,
            thinking_config=genai_types.ThinkingConfig(thinking_budget=2048),
        ),
    )
    return _extract_json(raw)


# ---------------------------------------------------------------------------
# Pass 2 — Chained image generation
# ---------------------------------------------------------------------------

def _build_generation_prompt(description: dict, shot_prompt: str) -> str:
    desc = (
        "PRODUCT TO RECREATE (must match exactly):\n"
        f"- Type: {description.get('product_type', 'unknown')}\n"
        f"- Primary colors: {', '.join(description.get('primary_colors', [])) or 'unspecified'}\n"
        f"- Accent colors: {', '.join(description.get('accent_colors', [])) or 'none'}\n"
        f"- Materials: {', '.join(description.get('materials', [])) or 'unspecified'}\n"
        f"- Shape: {description.get('shape', '')}\n"
        f"- Distinctive features: {', '.join(description.get('distinctive_features', [])) or 'none'}\n"
        f"- Brand markings: {description.get('brand_markings', 'none')}\n"
        f"- Model markings: {description.get('model_markings', 'none')}\n"
        f"- Style: {description.get('design_style', '')}\n"
        f"- Summary: {description.get('overall_description', '')}\n"
    )
    return f"{desc}\n{shot_prompt}"


def _generate_image(
    references: list[tuple[bytes, str]],
    prior_generated: bytes | None,
    description: dict,
    shot_prompt: str,
) -> bytes:
    contents: list = []
    for img_bytes, mime in references:
        contents.append(genai_types.Part.from_bytes(data=img_bytes, mime_type=mime))
    if prior_generated is not None:
        contents.append(
            genai_types.Part.from_bytes(data=prior_generated, mime_type="image/png")
        )
    contents.append(
        genai_types.Part.from_text(
            text=_build_generation_prompt(description, shot_prompt)
        )
    )

    response = _call_image_with_retry(
        model=MODEL_IMAGE_GEN,
        contents=contents,
        config=genai_types.GenerateContentConfig(
            response_modalities=["IMAGE", "TEXT"],
            temperature=0.4,
        ),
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
        "Image generation returned no image bytes. "
        "Check Vertex AI quota and that model 'gemini-2.5-flash-image' is enabled."
    )


# ---------------------------------------------------------------------------
# Gemini call helpers (retry-wrapped)
# ---------------------------------------------------------------------------

def _call_text_with_retry(*, model: str, contents, config, max_retries: int = 3) -> str:
    client = _gemini_client
    last_exc: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            response = client.models.generate_content(
                model=model, contents=contents, config=config,
            )
            return response.text.strip()
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries:
                wait = 5 * attempt
                print(f"    [retry {attempt}/{max_retries}] {type(exc).__name__}, waiting {wait}s...")
                time.sleep(wait)
    raise last_exc  # type: ignore[misc]


def _call_image_with_retry(*, model: str, contents, config, max_retries: int = 3):
    client = _gemini_client
    last_exc: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            return client.models.generate_content(
                model=model, contents=contents, config=config,
            )
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries:
                wait = 5 * attempt
                print(f"    [retry {attempt}/{max_retries}] {type(exc).__name__}, waiting {wait}s...")
                time.sleep(wait)
    raise last_exc  # type: ignore[misc]


# ---------------------------------------------------------------------------
# JSON extraction
# ---------------------------------------------------------------------------

def _extract_json(text: str) -> dict:
    text = re.sub(r"```(?:json)?\s*", "", text).strip().rstrip("`").strip()
    start = text.find("{")
    end = text.rfind("}") + 1
    if start == -1 or end == 0:
        raise ValueError(f"No JSON found in analysis response:\n{text[:600]}")
    return json.loads(text[start:end])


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
# Pillow post-processing
# ---------------------------------------------------------------------------

def _post_process(img_bytes: bytes, target_size: int = TARGET_SIZE) -> bytes:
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
        size_mb = buf.tell() / (1024 * 1024)
        if size_mb <= MAX_FILE_SIZE_MB or quality <= 60:
            return buf.getvalue()
        quality -= 5


def _validate_image(jpg_bytes: bytes, *, expect_white_bg: bool) -> dict:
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
        corners = [
            (0, 0, "TL"),
            (TARGET_SIZE - s, 0, "TR"),
            (0, TARGET_SIZE - s, "BL"),
            (TARGET_SIZE - s, TARGET_SIZE - s, "BR"),
        ]
        for x, y, label in corners:
            crop = rgb.crop((x, y, x + s, y + s))
            pixels = list(crop.getdata())
            avg = tuple(sum(c) // len(pixels) for c in zip(*pixels))
            if min(avg) < WHITE_THRESHOLD:
                warnings.append(f"{label} corner not white: avg RGB {avg}")

    return {"pass": len(warnings) == 0, "warnings": warnings, "size_mb": size_mb}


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
        description="Meesho Image Generator POC - reference photos -> 4 listing images"
    )
    parser.add_argument(
        "--product", required=True, metavar="FOLDER",
        help="Folder with 2-4 reference photos of ONE product.",
    )
    parser.add_argument(
        "--output", default=None, metavar="DIR",
        help="Output directory (default: output/images/<product folder name>/).",
    )
    args = parser.parse_args()

    product_folder = Path(args.product)
    if not product_folder.is_dir():
        print(f"ERROR: Not a directory: {product_folder}")
        sys.exit(1)

    output_dir = (
        Path(args.output)
        if args.output
        else REPO_ROOT / "output" / "images" / product_folder.name
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n[1] Loading reference photos from '{product_folder}'...")
    references = _load_images_from_folder(product_folder)
    total_kb = sum(len(b) for b, _ in references) // 1024
    print(f"    {len(references)} photo(s), {total_kb} KB")
    if len(references) < 2:
        print(f"    WARNING: only {len(references)} reference photo found. Recommended minimum is 2.")

    print(f"\n[2] Pass 1: Visual analysis ({MODEL_ANALYSIS})...")
    t0 = time.time()
    description = _analyze_for_image_gen(references)
    print(f"    Done in {time.time() - t0:.1f}s")
    print(f"    Product type : {description.get('product_type', 'unknown')}")
    print(f"    Colors       : {', '.join(description.get('primary_colors', []))}")
    print(f"    Materials    : {', '.join(description.get('materials', []))}")
    print(f"    Shape        : {description.get('shape', '')}")
    print(f"    Brand        : {description.get('brand_markings', 'none')}")
    print(f"    Model        : {description.get('model_markings', 'none')}")
    print(f"    Style        : {description.get('design_style', '')}")

    slot_3 = "infographic" if _needs_infographic(description.get("product_type", "")) else "close_up"
    shot_types = ["white_bg_main", "alternate_angle", slot_3, "lifestyle"]
    print(f"\n[3] Pass 2: Image generation ({MODEL_IMAGE_GEN}) - chained for consistency...")
    print(f"    Slot 3 type  : {slot_3} ({'infographic categories matched' if slot_3 == 'infographic' else 'close_up (no infographic for this category)'})")
    image_1_bytes: bytes | None = None
    summary: list[tuple[str, Path, float, list[str]]] = []

    for slot_idx, shot_type in enumerate(shot_types, start=1):
        print(f"\n    [Slot {slot_idx}/{len(shot_types)}] {shot_type}...")
        t_slot = time.time()
        raw_bytes = _generate_image(
            references=references,
            prior_generated=image_1_bytes,
            description=description,
            shot_prompt=SHOT_PROMPTS[shot_type],
        )
        jpg_bytes = _post_process(raw_bytes)
        elapsed = time.time() - t_slot

        if slot_idx == 1:
            image_1_bytes = raw_bytes

        expect_white = shot_type in ("white_bg_main", "alternate_angle", "infographic")
        validation = _validate_image(jpg_bytes, expect_white_bg=expect_white)
        out_path = output_dir / f"slot_{slot_idx}_{shot_type}.jpg"
        out_path.write_bytes(jpg_bytes)

        tag = "OK  " if validation["pass"] else "WARN"
        print(f"    [{tag}] {out_path.name} ({validation['size_mb']:.2f} MB, {elapsed:.1f}s)")
        for w in validation["warnings"]:
            print(f"           - {w}")
        summary.append((shot_type, out_path, validation["size_mb"], validation["warnings"]))

    print(f"\n[4] Summary")
    print(f"    Output directory: {output_dir}")
    for shot, _path, size_mb, warns in summary:
        flag = "OK" if not warns else f"{len(warns)} warning(s)"
        print(f"    - {shot:<18} {size_mb:>5.2f} MB  {flag}")

    estimated_cost = 0.001 + (len(shot_types) * 0.039)
    print(f"\n    Estimated API cost: ~${estimated_cost:.3f} (~Rs.{estimated_cost * 83:.2f})")
    print(f"    Done.\n")


if __name__ == "__main__":
    main()
