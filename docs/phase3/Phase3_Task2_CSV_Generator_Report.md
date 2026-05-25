# Phase 3 — Task 2: CSV Generator POC
## AI-Powered E-Commerce Assistant for Meesho

**Date:** May 2026  
**Status:** COMPLETE — end-to-end working; known accuracy issues deferred to Phase 4  
**Script:** `prototypes/csv_generator_poc.py`  
**Platform:** Vertex AI (migrated from Google AI Studio mid-task)

---

## Objective

Validate the full end-to-end CSV generation pipeline: reference photos → Gemini analysis → populated Meesho Excel template. This is the core value proposition of the product — everything else (images, batch mode) is secondary.

---

## Pipeline Implemented

```
Reference photos (2-4 JPG/PNG)
        ↓
  Pass 1: Category check (gemini-2.5-flash)
  — "Does this product belong to category X?"
  — If NO: abort with clear error
        ↓
  Pass 2: Visual analysis (gemini-2.5-flash)
  — Returns structured JSON: model#, brand, colors, materials, specs
  — Thinking budget: 2048 tokens
        ↓
  Pass 3: Listing generation (gemini-2.5-flash)
  — Reads all 67 columns + dropdown validations from live template
  — Injects valid options into prompt for each validated column
  — Returns JSON mapping column_name → value
        ↓
  Post-processing
  — Dropdown compliance check + autocorrect
  — Product name length enforcement (≤60 chars)
  — Price validation
        ↓
  Excel write
  — Dynamic column map from Row 3
  — Skips formula columns G, T, U, V
  — Data written from Row 5 onward
```

---

## Test Results

| Test | Input | Outcome |
|------|-------|---------|
| Single product (watches) | 3 reference photos | Full 67-column Excel generated |
| Batch 4 products | 4 product folders | Excel with 4 rows, group IDs assigned |
| Category mismatch guard | Wrong category template | Script aborted with clear message |
| Dropdown enforcement | Listing with invalid GST value | Autocorrected to nearest valid option |
| Multi-product grouping | 4 products | Group IDs assigned by style/color family |

**Output files validated:** `output/accuracy_test.xlsx`, `output/batch_4products.xlsx`

---

## Quality Evaluation Results (from Task 8)

Scored by `prototypes/quality_eval.py` against Meesho listing guidelines:

| Check | Result | Detail |
|-------|--------|--------|
| Required fields populated | PASS | All 9 required fields filled |
| Product Name length (≤60 chars) | FAIL | 2 of 4 products exceeded 60 chars |
| Price sanity (Meesho ≤ MRP) | PASS | — |
| GST % valid | PASS | All values in {0, 5, 12, 18, 28} |
| Dropdown compliance | PASS | Group ID bypass applied correctly |
| Pincode format | PASS | 6-digit strings |
| Description (3-5 sentences) | PASS | — |
| SKU uniqueness | PASS | No duplicates |

**Overall listing score: 88%**  
**Exit code: 1** (correct — FAIL stops the pipeline from pushing bad data)

---

## Known Issues (Deferred to Phase 4)

| Issue | Severity | Notes |
|-------|----------|-------|
| Product Name often > 60 chars | HIGH | Gemini generates descriptive names; truncation breaks meaning. Need smarter summarization in prompt. |
| Model number not readable from photos | MEDIUM | OCR on watch face is unreliable for small text. May need a dedicated OCR pass or user input field. |
| Dropdown mismatch on some columns | MEDIUM | Some category-specific dropdown values differ from what Gemini outputs. Need to inject more examples in prompt. |
| General listing accuracy | LOW | Descriptions are good but spec fields (movement type, case material) are sometimes generic. |

These issues are captured in `memory/project_task2_known_issues.md` and will be addressed in Phase 4 prompt engineering.

---

## Key Decisions Made

1. **Dynamic column map** — column headers read from Row 3 at runtime; no hardcoded column indices anywhere in the code.
2. **Dropdown injection** — all valid options for each validated column are read from the Validation Sheet and included in the Gemini prompt, not stored in code.
3. **JSON prompt method** — never use Gemini's structured-output SDK method; all JSON extracted from free text. This keeps prompts portable and avoids schema rigidity.
4. **Group ID assignment** — separate Gemini call groups products by style/color family after all listings are generated.
5. **Vertex AI migration** — migrated from Google AI Studio to Vertex AI mid-task for better quota, SLA, and ADC-based auth (no API key in code).

---

## Cost Estimate (Standard Mode)

| Step | Model | Cost |
|------|-------|------|
| Category check | gemini-2.5-flash | ~₹0.01 |
| Visual analysis | gemini-2.5-flash | ~₹0.02 |
| Listing generation | gemini-2.5-flash | ~₹0.03 |
| **Total per product** | — | **~₹0.06** |

Images are handled separately (Task 3). Text generation is <0.5% of total per-product cost.
