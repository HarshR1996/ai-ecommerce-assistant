# Platform CSV Specifications Document
## V1 — Meesho First | AI E-Commerce Assistant

**Last updated:** April 2026  
**Scope:** V1 targets Meesho exclusively. Amazon/Flipkart/Shopify documented briefly for future adapter development.

---

## 1. Meesho bulk listing template (V1 — primary focus)

### 1.1 Template basics

| Property | Value |
|----------|-------|
| **File format** | XLS / XLSX (Excel) |
| **Download location** | Seller Hub → Listings → Add Bulk Listing → Select Category → Download Template |
| **Template type** | Category-specific (different template per product vertical) |
| **Upload format** | Same XLS/XLSX file uploaded back |
| **Processing time** | ~72 hours (QC review before going live) |
| **Products per catalog** | 1-9 products of same category |
| **Color coding** | Red header = mandatory, Green header = recommended |

### 1.2 Template structure (sheets)

| Sheet | Purpose |
|-------|---------|
| Summary Sheet | Instructions and template usage guide |
| Index Sheet | Sub-category navigation (select sub-category to go to relevant sheet) |
| Category Data Sheet | Actual product data entry (the sheet we fill) |
| Example Sheet | Sample filled data for reference |

### 1.3 Column reference — all common Meesho fields

#### Required fields (red header)

| Column name | Data type | Validation rules | AI can fill? |
|-------------|-----------|-----------------|-------------|
| Product Title | Text | 50-120 chars. No ALL CAPS, no special symbols, no misleading claims. Include product type, material, key feature. | ✅ Yes — AI generated, SEO-optimized |
| Meesho Price | Number | Selling price. Must be ≤ MRP. No currency symbols. | ❌ No — seller provides |
| MRP | Number | Maximum Retail Price. Must be ≥ Meesho Price. Required by Indian law. | ❌ No — seller provides |
| GST Rate | Dropdown | 0%, 5%, 12%, 18%, or 28%. Must match HSN code. | ✅ Yes — derived from HSN code |
| HSN Code | Number/Dropdown | Harmonized System Nomenclature. Tax classification code. | ✅ Yes — auto-detect from category |
| Product Weight (grams) | Number | Weight of product pack in grams. | ⚠️ Partial — can estimate from product type |
| Country of Origin | Text | Manufacturing country. Default "India". | ✅ Yes — default "India" |
| Brand | Text | Must be approved if branded product. Use "Generic"/"Unbranded" otherwise. | ✅ Yes — from description/image, default "Generic" |
| Color | Text/Dropdown | Select from predefined list per category. | ✅ Yes — from image analysis or description |
| Material | Text/Dropdown | Select from predefined list per category. | ✅ Yes — from image or description |
| Pack Of | Number | Quantity in the pack. Default 1. | ✅ Yes — from description, default 1 |
| Main Image URL | URL | Working image link (not Google Drive). Must meet image guidelines. | ❌ No — our image gen creates this separately |
| SKU ID | Text | Unique seller identifier for each product variation. | ⚠️ Partial — can suggest format |
| Product ID / Style ID | Text | Different for each color, same across size variations. | ⚠️ Partial — can generate pattern |
| Inventory | Number | Stock count. | ❌ No — seller provides |

#### Recommended fields (green header)

| Column name | Data type | Validation rules | AI can fill? |
|-------------|-----------|-----------------|-------------|
| Product Description | Text | Under 1000 chars. Simple, direct. Avoid long/complex descriptions. | ✅ Yes — AI generated |
| Key Features | Text | 4-6 features separated by `\|\|` (double pipe). Short sentences. | ✅ Yes — AI generated |
| Search Keywords | Text | 8-12 keywords separated by `\|\|`. No competitor brand names. | ✅ Yes — AI generated with Hindi transliterations |
| Group ID | Text | Groups products in same catalog. Same ID for all products in one catalog. | ✅ Yes — auto-generate |
| Other Image URL 1-3 | URL | Additional product images. | ❌ No — our image gen creates these |
| Pattern | Text/Dropdown | Solid, Printed, Striped, Checkered, Floral, etc. | ✅ Yes — from image/description |
| Packaging Length/Breadth/Height | Number | Package dimensions. | ⚠️ Partial — estimate from product type |
| Packaging Unit | Dropdown | cm, inch, etc. | ✅ Yes — default "cm" |
| Manufacturer Details | Text | Name and address. | ⚠️ Partial — from description |

#### Category-specific fields (vary by vertical)

| Category | Extra fields |
|----------|-------------|
| Women's Ethnic Wear | Sleeve Length, Neck Type, Occasion, Fabric Care |
| Men's Fashion | Fit Type, Collar Type, Sleeve Length |
| Footwear | Sole Material, Closure Type, Heel Height |
| Home & Kitchen | Capacity, Microwave Safe, Dishwasher Safe |
| Electronics | Warranty, Connectivity, Battery Life |
| Beauty | Skin Type, SPF, Ingredients |

### 1.4 Separator convention

Meesho uses `||` (double pipe) as the separator for multi-value fields:

```
Key Features: Soft cotton fabric || Elegant floral print || A-line pattern || 3/4 sleeves || Machine washable
Search Keywords: Women Kurti || Cotton Kurti || Casual Kurti || कुर्ती || Daily Wear
```

### 1.5 Common HSN codes for Meesho categories

| Category | HSN Code | GST Rate |
|----------|----------|----------|
| Women's clothing (kurtis, sarees, tops) | 6204 / 5208 | 5% (under ₹1000) |
| Men's clothing | 6205 | 5% (under ₹1000) |
| Kids' clothing | 6209 | 5% |
| Footwear (under ₹1000) | 6404 | 5% |
| Footwear (₹1000+) | 6404 | 18% |
| Jewelry (artificial) | 7117 | 5% |
| Bags / handbags | 4202 | 12% |
| Bedsheets / home textiles | 6302 | 5% |
| Kitchen (stainless steel) | 7323 | 18% |
| Kitchen (plastic) | 3924 | 18% |
| Mobile covers | 3926 | 18% |
| Electronics accessories | 8544 | 18% |
| Beauty / cosmetics | 3304 | 18% |

### 1.6 Key rules for our AI parser

1. **Never modify column headers** — read them exactly from the template
2. **Respect dropdown values** — colors, materials, patterns must match predefined lists
3. **Title: 50-120 chars strictly** — post-processing truncation as safety net
4. **Description: under 1000 chars** — simple language, avoid complex sentences
5. **Keywords separator: `||`** — not comma, not pipe, double pipe
6. **No Google Drive links** for images — must be direct URLs
7. **Price ≤ MRP always** — this is a legal requirement in India
8. **Brand: default to "Generic"** — never invent brand names

---

## 2. Architecture: Template parser design

### 2.1 Plugin adapter pattern

```
User uploads template → Template Parser → Platform Detection → Meesho Adapter
                                                                    ↓
Core AI Engine → Universal Product Schema → Meesho Column Mapper → Filled Template
```

### 2.2 Universal product schema (maps to all platforms)

| Universal attribute | Meesho column | Amazon column (V2) | Flipkart column (V2) | Shopify column (V2) |
|--------------------|--------------|--------------------|---------------------|---------------------|
| Product Title | Product Title | item_name | Product Title | Title |
| Description | Product Description | product_description | Product Description | Body (HTML) |
| Brand | Brand | brand_name | Brand | Vendor |
| Price | Meesho Price | standard_price | Selling Price | Variant Price |
| SKU | SKU ID | item_sku | Seller SKU ID | Variant SKU |
| Features | Key Features (\|\| sep) | bullet_point1-5 | Key Features (\|\| sep) | Tags + Body |
| Keywords | Search Keywords (\|\| sep) | generic_keyword | Search Keywords (\|\| sep) | Tags |
| Main Image | Main Image URL | main_image_url | Main Image URL | Image Src |
| Color | Color | color_name | Brand Colour | Option1 Value |
| Material | Material | material_type | Material | — |
| Weight | Product Weight | item_weight | Package Weight | Variant Grams |
| Tax Code | HSN Code + GST Rate | — | HSN Code + GST Rate | — |

### 2.3 AI-fillable classification

| Category | Fields | Approach |
|----------|--------|----------|
| **AI generates** (high confidence) | Title, Description, Features, Keywords, Category, Color, Material, Pattern, HSN, GST | Direct Gemini generation |
| **AI suggests** (needs confirmation) | Price range, Weight estimate, Brand, Pack quantity | Show as "suggested" in output |
| **Seller must provide** | SKU, Price, MRP, Inventory, Image URLs | Leave blank or placeholder |
| **Auto-derived** (rules, no AI) | HSN→GST mapping, Handle/slug from title, default country | Code logic, no API call |

---

## 3. Future platforms (brief reference for adapter design)

### 3.1 Amazon India (V2)
- **Format:** XLSM/CSV (tab-delimited .txt for upload)
- **Template:** Category-specific, 50-150+ columns, 7 sheets including Valid Values tab
- **Key complexity:** 3 template tiers (Lite/Advanced/Custom), case-sensitive Valid Values, parent-child variations
- **Title limit:** 200 chars (125 for some apparel)
- **Save as:** Tab-delimited .txt for upload

### 3.2 Flipkart (V2)
- **Format:** XLS/XLSX
- **Template:** Category-specific, 30-80+ columns
- **Key complexity:** QC validation, HSN+GST mandatory, brand approval required
- **Separator:** Same `||` as Meesho for keywords
- **Processing:** QC review similar to Meesho

### 3.3 Shopify (V3)
- **Format:** CSV (UTF-8 encoded)
- **Template:** Universal (one format for all products), ~27 columns
- **Key complexity:** Simplest format. Only Handle + Title required. Case-sensitive headers.
- **Max file size:** 15 MB
- **Variants:** Multi-row (same Handle, different Option values)
