# Platform Image Requirements Specification
## V1 — Meesho First | AI E-Commerce Assistant

**Last updated:** April 2026

---

## 1. Meesho image specifications (V1 — primary)

### 1.1 Technical requirements

| Specification | Requirement |
|--------------|-------------|
| **Recommended dimensions** | 1024 x 1024 px (square) |
| **Minimum dimensions** | 500 x 500 px |
| **Aspect ratio** | 1:1 (square only) |
| **File format** | JPG preferred, PNG accepted |
| **Max file size** | Keep under 2-3 MB |
| **Color mode** | RGB |
| **Image slots** | Up to 7 images per listing |
| **Background** | White or clean/neutral (white strongly preferred) |
| **Product framing** | Product should fill 70-85% of frame, centered |

### 1.2 Content rules

**Allowed:**
- Clean white or neutral backgrounds
- Natural lighting with minimal shadows
- Multiple angles (front, back, side, close-up)
- Fabric/material close-ups for fashion
- Lifestyle shots as secondary images
- Model shots for apparel (following decency guidelines)

**Not allowed (causes rejection):**
- Watermarks of any kind
- Logos, brand stamps, or text overlays
- Borders or frames around the image
- Promotional text ("Best Price", "Sale", etc.)
- Other marketplace names or logos
- Stock photos from supplier websites (triggers duplicate detection)
- Blurry, pixelated, or low-resolution images
- Misleading images (product differs from what ships)
- Cluttered or distracting backgrounds
- Google Drive links (must use direct URLs via Images Bulk Upload panel)

### 1.3 Category-specific requirements

| Category | Image requirements |
|----------|-------------------|
| **Fashion** (sarees, kurtis, tops) | Multi-angle: front, back, side. Fabric close-up. Size chart mandatory. Model optional. |
| **Footwear** | Front, back, top, sole, side angles. Pair shots. Color variants need distinct images. |
| **Jewelry / Accessories** | Close-ups showing detail. On-model/mannequin for scale reference. |
| **Home & Kitchen** | Product alone (main), product in use (lifestyle), size reference. |
| **Electronics** | All angles, ports/connectors close-up, package contents, size reference. |
| **Beauty** | Product label visible, ingredients label, usage context, size reference. |
| **Kidswear** | Plain backgrounds, fabric close-ups, size chart mandatory. |

### 1.4 Common rejection reasons

1. Resolution below 1000x1000 px
2. Watermarks or text overlays detected
3. Background not white/clean
4. Image from supplier website (duplicate detection)
5. Blurry or poorly lit product
6. Image doesn't match product description
7. Product not centered or too small in frame
8. Non-permanent image link (Google Drive, etc.)

---

## 2. Image generation pipeline design

### 2.1 Pipeline flow

```
Raw photo upload → Image analysis (Gemini Flash) → Prompt construction → Image generation (Gemini Flash Image) → Validation → Output
```

### 2.2 Stage details

| Stage | Model | What it does | Cost |
|-------|-------|-------------|------|
| **Analysis** | gemini-2.5-flash | Detect product type, colors, material, background type, Meesho compliance | ₹0.09 |
| **Generation** | gemini-2.5-flash-image | Generate Meesho-compliant product images from prompts | ₹3.26/image |
| **Validation** | Code (no AI) | Check dimensions (1024x1024), format (JPG), background (white), no text (OCR), framing | Free |

### 2.3 Output per product

| Image | Type | Purpose |
|-------|------|---------|
| Image 1 | White background main shot | Primary listing image (mandatory) |
| Image 2 | Alternate angle | Shows product from different perspective |
| Image 3 | Close-up detail | Fabric texture, stitching, material detail |
| Image 4 | Lifestyle/context (optional) | Product in use or styled setting |

### 2.4 Validation checklist (automated)

- [ ] Dimensions: exactly 1024x1024 (resize/crop if needed)
- [ ] Format: convert to JPG
- [ ] Background: verify white/near-white using color analysis
- [ ] File size: compress to under 2 MB
- [ ] Framing: verify product occupies 70-85% of frame
- [ ] Text detection: run OCR to catch any text/watermarks
- [ ] Color mode: ensure RGB

### 2.5 Image generation prompt template

```
Professional e-commerce product photograph of [PRODUCT_DESCRIPTION].
[SHOT_TYPE: white background / lifestyle / close-up / alternate angle].
[BACKGROUND: pure white background / clean wooden desk / etc.].
Clean, well-lit, [LIGHTING: studio lighting / soft natural light].
The product fills [FILL: 80]% of the frame.
Square format, suitable for Indian e-commerce marketplace like Meesho.
No text, no watermarks, no logos.
```

---

## 3. Test results — generated image quality (from Phase 1)

| Generated image | Background | Centering | Realism | Meesho QC | Score |
|----------------|-----------|-----------|---------|-----------|-------|
| Blue kurti (white bg) | Clean white | Centered, ~80% fill | Real product photo quality | Pass | 9/10 |
| Water bottle (lifestyle) | Office desk | Product dominant | Very realistic | Good secondary | 9/10 |
| Fabric close-up (macro) | Fabric fills frame | N/A | Extremely realistic cotton weave | Great detail shot | 9/10 |
| Earbuds (45° angle) | Clean white | Centered | Near-photorealistic | Pass | 9/10 |

All images: 1024x1024 px, PNG format, ~1-2.2 MB, ~11 seconds generation time.

---

## 4. Platform adapter — image validator plugin

| Validation rule | Meesho (V1) | Amazon (V2) | Flipkart (V2) |
|----------------|-------------|-------------|----------------|
| Target dimensions | 1024 x 1024 | 2000 x 2000 | 2000 x 2000 |
| Minimum dimensions | 500 x 500 | 1000 x 1000 | 1000 x 1000 |
| Background | White/clean | Pure white RGB(255,255,255) | Pure white |
| Product fill | ~70-85% | 85%+ required | 85%+ required |
| Format | JPG preferred | JPEG, PNG, GIF, TIFF | JPEG, PNG, GIF, TIFF |
| Max images | 7 | 9 (1 main + 8 alt) | 7-9 |
| Watermarks | Not allowed | Not allowed | Not allowed |
| Apparel main image | Model optional | Human model required (US) | Model encouraged |

---

## 5. Known Meesho image competitors

| Competitor | What it does | Pricing | Our advantage |
|-----------|-------------|---------|---------------|
| **MeeshoGen** | AI image optimizer for Meesho. Trained on Meesho guidelines. | ₹1,699 one-time (Pro) | We offer listing + images combined. They do images only. |
| **Scalio** | AI fashion listing images for Meesho. Claims 35% more clicks. | Not public | Same — we do CSV filling too. They do images only. |
