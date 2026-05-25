# Phase 3 — Task 4: Infographic / Category-Aware Slot 3
## AI-Powered E-Commerce Assistant for Meesho

**Date:** May 2026  
**Status:** COMPLETE — category detection and slot routing working  
**Script:** `prototypes/image_generator_poc.py` (slot 3 logic)  
**Commit:** `078cf4b`

---

## Objective

Validate that the image generator can automatically detect when a product belongs to a category that benefits from an infographic image (watches, electronics, fashion, footwear) and route slot 3 to the correct shot type — `infographic` instead of `close_up`.

---

## What Was Implemented

### Category Detection

A set-based keyword check in `_needs_infographic(product_type)`:

```python
INFOGRAPHIC_CATEGORIES = {
    "watch", "watches", "wrist watch", "chronograph",
    "accessory", "accessories",
    "electronic", "electronics",
    "footwear", "shoe", "shoes", "sandal", "sandals", "boot", "boots", "sneaker", "sneakers",
    "fashion", "clothing", "apparel",
    "saree", "sarees", "kurti", "kurtis", "top", "tops",
    "shirt", "shirts", "t-shirt", "t-shirts", "jean", "jeans",
    "trouser", "trousers", "legging", "leggings",
}
```

The `product_type` field comes from the Pass 1 visual analysis JSON. If any keyword from `INFOGRAPHIC_CATEGORIES` appears in `product_type.lower()`, slot 3 is set to `infographic`.

### Slot 3 Routing

```
Slot 3 type = "infographic"  if product_type matches INFOGRAPHIC_CATEGORIES
Slot 3 type = "close_up"     otherwise
```

The rest of the generation pipeline (chaining, validation, post-processing) treats the two shot types identically — the only difference is the prompt text loaded from `prompts/v1/shot_prompts.yaml`.

### Infographic Shot Prompt

The infographic shot type instructs the model to:
- Show the product against a white background
- Overlay clean text callouts for key specifications (dimensions, materials, features)
- Use minimal, professional typography — no decorative elements
- Keep all text in English
- Maintain 1024×1024 square format

---

## Test Results

| Product Type | Category Match | Slot 3 Assigned | Result |
|-------------|---------------|-----------------|--------|
| "Wrist Watch" | YES (watch) | `infographic` | Image generated with feature callouts |
| "Chronograph Watch" | YES (chronograph) | `infographic` | Image generated with feature callouts |
| "Ceramic Mug" | NO | `close_up` | Close-up image generated |

---

## White Background Validation

Both `infographic` and `close_up` slot types are validated for white background (expect_white_bg=True). This is correct — infographics must have a clean white background as per Meesho image guidelines.

---

## Known Limitations

| Limitation | Notes |
|------------|-------|
| Text in infographic is AI-generated, not template-based | Text quality depends on model output. In Phase 4, consider a hybrid approach: AI generates the base image, Pillow overlays structured text from the listing JSON. This would give perfect control over typography, font, and layout. |
| Infographic categories list is hardcoded | Expand this list in Phase 4 based on which Meesho categories actually benefit from infographics. |
| Size chart not implemented | Phase 2 design included a code-generated size chart (zero AI cost) for fashion/footwear. This was descoped from the POC — Phase 4 priority. |

---

## Phase 4 Upgrade Path

The Phase 2 architecture planned a hybrid infographic approach:
1. **AI generates** the background product image (current implementation)
2. **Pillow overlays** structured text callouts from the listing JSON (not yet built)

This hybrid approach gives:
- Consistent typography and layout across all products
- Zero additional AI cost for the text overlays
- Full control over which spec fields appear in the infographic

The Pillow overlay layer is a Phase 4 task. For POC validation, AI-only infographic generation is sufficient.
