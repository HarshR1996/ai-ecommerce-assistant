# Feature Specification Document
## V1 — AI E-Commerce Assistant for Meesho

**Version:** 1.0  
**Last updated:** April 2026

---

## Feature 1: Product listing CSV generator

### Overview
Automatically fills empty Meesho Excel templates with AI-generated product listing data. User provides minimal input (text description or product image), AI returns a complete, ready-to-upload listing file.

### User flow

```
1. User opens desktop app → selects "Generate Listing"
2. User uploads empty Meesho Excel template
3. User provides product info:
   Option A: Types a text description
   Option B: Uploads product photo(s)
   Option C: Both text + photos
4. Clicks "Generate"
5. API processes (async, ~5-15 seconds)
6. User sees filled listing preview
7. User edits seller-required fields (price, MRP, SKU, inventory)
8. User downloads completed Excel file
9. User uploads to Meesho Seller Hub
```

### Input specifications

| Input | Format | Size limit | Required? |
|-------|--------|-----------|-----------|
| Meesho template | .xls / .xlsx | 10 MB | Yes |
| Product description | Text string | 2000 chars | At least one of text/image |
| Product image(s) | JPG/PNG/WebP | 10 MB each, max 5 | At least one of text/image |

### Output specifications

| Output | Format | Details |
|--------|--------|---------|
| Filled template | Same .xls/.xlsx as input | All AI-fillable columns populated |
| Generation metadata | JSON (in API response) | Tokens used, cost, confidence scores |

### AI-filled columns (what the AI writes)

| Column | Generation strategy | Quality target |
|--------|-------------------|---------------|
| Product Title | SEO-optimized, 50-120 chars, includes product type + material + key feature | >95% pass Meesho QC |
| Product Description | Benefit-focused, under 1000 chars, simple language | >90% usable without edits |
| Key Features | 4-6 features separated by \|\|, each a short sentence | >90% accurate |
| Search Keywords | 8-12 keywords with \|\| separator, includes Hindi transliterations | >85% relevant |
| Brand | Detected from image/text, defaults to "Generic" | 100% (never hallucinate) |
| Color | Detected from image analysis or text | >95% accurate |
| Material | Estimated from image/text with confidence level | >80% accurate |
| Pattern | Detected (solid/printed/floral/etc.) | >85% accurate |
| Pack Of | Extracted from description, default 1 | >95% accurate |
| Country of Origin | Default "India" unless stated otherwise | >99% accurate |
| HSN Code | Auto-detected from product category | >90% correct |
| GST Rate | Derived from HSN code | 100% (rule-based) |

### Seller-required columns (left blank)

- Meesho Price, MRP, SKU ID, Product ID, Inventory, Image URLs

### Edge cases

| Scenario | Handling |
|----------|---------|
| Template has unknown columns | Skip unknown columns, fill only recognized ones |
| Description too vague ("nice shirt") | Generate basic listing, flag low confidence in response |
| Image too blurry for analysis | Return error asking for better quality image |
| Multiple products in one request | Generate one listing row per product (up to 9) |
| Template from wrong platform | Return error: "This doesn't appear to be a Meesho template" |
| Brand name visible in image | Detect and use, but warn seller to verify brand approval |

### Vertex AI configuration

```python
model = "gemini-2.5-flash"   # accessed via Vertex AI backend
temperature = 0.2
max_output_tokens = 1500  # text-only input
max_output_tokens = 2500  # image input (higher for safety)
method = "prompt-based JSON"  # NOT schema method
# client = genai.Client(vertexai=True, project=..., location=...)
```

---

## Feature 2: Product image generator

### Overview
Transforms raw product photos into professional, Meesho-compliant listing images. Generates multiple shots (white background, alternate angle, close-up, lifestyle) from AI prompts informed by product analysis.

### User flow

```
1. User opens desktop app → selects "Generate Images"
2. User uploads 1-5 raw product photos
3. Optionally selects: number of images (2 or 4), shot types wanted
4. Clicks "Generate"
5. API processes (async, ~30-60 seconds for 4 images)
6. User previews generated images
7. User can regenerate any image they don't like
8. User downloads images (individual or ZIP)
9. User uploads to Meesho via Images Bulk Upload panel
```

### Input specifications

| Input | Format | Size limit | Required? |
|-------|--------|-----------|-----------|
| Raw product photo(s) | JPG/PNG/WebP | 10 MB each | Yes (min 1) |
| Number of images to generate | Integer (2 or 4) | — | Optional (default: 4) |
| Shot type preferences | Array of strings | — | Optional (default: all types) |
| Product description | Text | 500 chars | Optional (improves prompt quality) |

### Output specifications

| Output | Format | Details |
|--------|--------|---------|
| Generated images | JPG, 1024x1024, <2MB each | Meesho-compliant |
| Image package | ZIP file | All generated images bundled |
| Compliance report | JSON | Per-image validation results |

### Image types generated

| Slot | Shot type | Background | Use |
|------|-----------|-----------|-----|
| Image 1 | White background main | Pure white | Primary listing image |
| Image 2 | Alternate angle | Pure white | Shows different perspective |
| Image 3 | Close-up detail | Fills frame | Fabric/texture/feature detail |
| Image 4 | Lifestyle context | Styled setting | Product in use (premium) |

### Processing pipeline

```
Stage 1: Analysis (Gemini Flash)
  → Detect product type, colors, material, category
  → Check input image quality & compliance
  → Generate descriptive attributes for prompt construction

Stage 2: Prompt construction (code logic)
  → Build 2-4 image generation prompts based on analysis
  → Use category-specific prompt templates
  → Include Meesho compliance instructions in prompts

Stage 3: Generation (Gemini Flash Image)
  → Generate each image (parallel if rate limits allow)
  → ~11 seconds per image

Stage 4: Validation (code logic)
  → Resize to 1024x1024 if not exact
  → Convert to JPG
  → Color analysis: verify white background (main shots)
  → OCR: detect any text/watermarks
  → Compression: ensure <2MB
  → Framing: verify product fills 70-85%

Stage 5: Output
  → Package validated images
  → Return download URL (expires in 24 hours)
```

### Cost per request

| Configuration | Images | AI cost | Time |
|--------------|--------|---------|------|
| Budget (2 images) | Main + angle | ₹6.61 | ~25s |
| Standard (4 images) | Main + angle + detail + lifestyle | ₹13.13 | ~50s |

### Edge cases

| Scenario | Handling |
|----------|---------|
| Input image too low resolution (<500px) | Return warning, attempt generation with upscaling |
| Generated image has text artifacts | OCR detects, auto-regenerate that image (max 2 retries) |
| Background not white enough | Color analysis flags, auto-regenerate with stronger white-bg prompt |
| Rate limit hit during batch | Queue remaining images, process sequentially |
| User requests regeneration | Re-run generation for specific image slot with slight prompt variation |
| Fashion product without model | Generate flat-lay style on white background |

### Vertex AI configuration

```python
model = "gemini-2.5-flash-image"  # available on Vertex AI; deprecates Oct 2, 2026
# Uses standard google-genai generate_content API (NOT Vertex AI Imagen API).
# Accepts reference images as input (image-to-image) - required for exact product output.
# Migration target: Gemini 3.x image successor, evaluated by Aug 2026.
config = {"response_modalities": ["IMAGE", "TEXT"], "temperature": 0.4}
```

---

## Feature interaction: Combined listing + images

Users can run both features together for a complete product setup:

```
1. Upload Meesho template + raw product photos + optional description
2. System runs both pipelines in parallel:
   Pipeline A: Template parsing → listing generation → fill template
   Pipeline B: Image analysis → image generation → validation
3. User gets: filled Excel template + set of compliant images
4. Total time: ~60 seconds | Total cost: ~₹13.18 per product
```

This combined workflow is our primary differentiator — no competitor offers this.
