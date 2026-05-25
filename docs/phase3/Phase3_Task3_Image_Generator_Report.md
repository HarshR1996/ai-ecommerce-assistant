# Phase 3 — Task 3: Image Generator POC
## AI-Powered E-Commerce Assistant for Meesho

**Date:** May 2026  
**Status:** COMPLETE — chained generation working; known accuracy issues deferred to Phase 4  
**Script:** `prototypes/image_generator_poc.py`  
**Commit:** `25493d8`  
**Model:** `gemini-2.5-flash-image` on Vertex AI

---

## Objective

Validate that `gemini-2.5-flash-image` can generate 4 Meesho-compliant product images from 2–4 reference photos, maintaining visual consistency across all 4 images using a chained generation approach.

---

## Generation Pipeline

```
Reference photos (2-4 JPG/PNG)
        ↓
  Pass 1: Visual analysis (gemini-2.5-flash)
  — Temperature: 0.2, Thinking budget: 2048 tokens
  — Returns JSON: product_type, primary_colors, accent_colors,
    materials, shape, distinctive_features, brand_markings,
    model_markings, design_style, overall_description
        ↓
  Pass 2: Chained image generation (gemini-2.5-flash-image)
  — 4 sequential slots; each slot = (refs + prior Image 1 + description + shot prompt)
  — Temperature: 0.4
  — Slot 1 output becomes the consistency anchor for slots 2-4
        ↓
  Post-processing (Pillow)
  — Resize to 1024×1024 (LANCZOS)
  — Convert non-RGB modes to RGB with white background
  — Compress to JPEG ≤2 MB, quality 92 → down to 60 if needed
```

---

## 4-Slot Structure

| Slot | Shot Type | White BG Required | Description |
|------|-----------|-------------------|-------------|
| 1 | `white_bg_main` | YES | Front-facing, white background, product fills 80% frame |
| 2 | `alternate_angle` | YES | Side/back view, same white background |
| 3 | `close_up` OR `infographic` | YES | Close-up of key features; infographic for watch/fashion/footwear/electronics |
| 4 | `lifestyle` | NO | Product in natural use context |

Slot 3 type is chosen automatically based on product category: if the product type matches any keyword in `INFOGRAPHIC_CATEGORIES`, slot 3 becomes an infographic instead of a close-up.

---

## Chaining Logic

The chaining approach was validated as the correct strategy (confirmed by Phase 2 architecture decision):

- **Why chain?** Generating 4 independent images produces 4 different "versions" of the product — lighting, proportions, and minor details drift between images. Chaining forces consistency.
- **How it works:** Image 1 is generated first. Images 2, 3, 4 each receive the original reference photos + Image 1 + the shot-specific prompt. Image 1 acts as a visual anchor.
- **Trade-off:** Sequential generation (cannot parallelize slot 1 → slots 2–4). This is acceptable for Fast mode; in Budget/Batch mode a two-pass strategy is used instead (see Task 6 report).

---

## Test Results

| Run | Product | Slots Generated | Time | Result |
|-----|---------|-----------------|------|--------|
| 1 | Watch (3 refs) | 4/4 | ~180s | All 1024×1024, slot 4 lifestyle good |
| 2 | Watch (2 refs) | 4/4 | ~175s | Slot 2 corner WARN (known issue) |

---

## Quality Evaluation Results (from Task 8)

Scored by `prototypes/quality_eval.py` against Meesho image requirements:

| Check | Slot | Result | Detail |
|-------|------|--------|--------|
| Dimensions 1024×1024 | All | PASS | — |
| File size ≤ 2 MB | All | PASS | All ~0.3–0.5 MB |
| White background (slot 1) | Slot 1 | PASS | All 4 corners ≥235 avg |
| White background (slot 2) | Slot 2 | WARN | 1 corner slightly dark |
| White background (slot 3 infographic) | Slot 3 | PASS | — |
| Image has content (not blank) | All | PASS | stddev > 10 |

**Overall image score: 98%**  
**Exit code: 0** (WARN does not trigger failure)

---

## Known Issues (Deferred to Phase 4)

| Issue | Severity | Notes |
|-------|----------|-------|
| Slot 2 (alternate_angle) occasionally has slightly dark corners | LOW | Corner detection threshold (235) may be too strict. Could be shadow from object, not background. Consider loosening to 220 or adding per-slot tolerance. |
| Close-up validator false positive | LOW | `_validate_image` checks all 4 corners for white even on close-up shots — close-up crops often have non-white corners by design. Fix: only apply corner check to white_bg_main, alternate_angle, infographic. |
| General image accuracy vs exact product | MEDIUM | `gemini-2.5-flash-image` produces good approximate results but not pixel-perfect product replication. Acceptable for V1; monitor with quality scores per product. |

These issues are captured in `memory/project_task3_known_issues.md`.

---

## Key Decisions Made

1. **Vertex AI only** — `gemini-2.5-flash-image` is available on Vertex AI but not Google AI Studio. ADC auth (no API key in code).
2. **No Imagen 4** — evaluated and rejected: text-to-image only, cannot accept reference images. Cannot generate exact product likeness. `gemini-2.5-flash-image` is the only viable option for image-to-image generation today.
3. **Deprecation alert** — `gemini-2.5-flash-image` deprecates October 2, 2026. V1 launches September 2026. Must evaluate Gemini 3.x image successor and migrate by August 2026.
4. **2–4 reference photos** — fewer than 2 produces poor visual results; more than 4 exceeds token budget without quality gain. Enforced in pipeline.

---

## Cost Estimate (Standard Mode)

| Step | Cost |
|------|------|
| Pass 1 (analysis) | ~₹0.001 |
| Pass 2 slot 1 | ~₹3.24 ($0.039) |
| Pass 2 slot 2 | ~₹3.24 |
| Pass 2 slot 3 | ~₹3.24 |
| Pass 2 slot 4 | ~₹3.24 |
| **Total per product (4 images)** | **~₹13.03** |

In Budget mode (Batch API), image generation costs 50% less → ~₹6.52 per product for images.
