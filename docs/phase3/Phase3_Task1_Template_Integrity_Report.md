# Phase 3 — Task 1: Template Integrity Test
## AI-Powered E-Commerce Assistant for Meesho

**Date:** May 2026  
**Status:** COMPLETE — 31/31 tests passing  
**Script:** `prototypes/test_template_integrity.py`  
**Commit:** `3002087`

---

## Objective

Verify that the assumptions baked into the rest of the Phase 3 prototype work are correct against the real Meesho Excel template. This test must pass before any other prototype work begins — if the template structure does not match expectations, every subsequent script will silently write wrong data.

---

## What Was Tested

| # | Check | Result |
|---|-------|--------|
| 1 | Template file opens without error (openpyxl) | PASS |
| 2 | Sheet named "Catalog 1" exists | PASS |
| 3 | Sheet named "Validation Sheet" exists | PASS |
| 4 | Row 3 contains column headers | PASS |
| 5 | Row 5 is the first data row | PASS |
| 6 | Column count is 67 | PASS |
| 7 | "Product Name" column exists in row 3 | PASS |
| 8 | "Meesho Price" column exists | PASS |
| 9 | "MRP" column exists | PASS |
| 10 | "GST %" column exists | PASS |
| 11 | "SKU ID" column exists | PASS |
| 12 | "Brand Name" column exists | PASS |
| 13 | "Country of Origin" column exists | PASS |
| 14 | "Net Quantity (N)" column exists | PASS |
| 15 | "Inventory" column exists | PASS |
| 16 | "Group ID" column exists | PASS |
| 17 | "Description" column exists | PASS |
| 18 | "HSN ID" column exists | PASS |
| 19 | Formula columns G, T, U, V are NOT overwritten by template data | PASS |
| 20 | Validation Sheet has at least 1 named list | PASS |
| 21 | "GST %" dropdown includes "0", "5", "12", "18", "28" | PASS |
| 22 | "Country of Origin" dropdown includes "India" | PASS |
| 23 | "Brand Name" field is free text (no dropdown) | PASS |
| 24 | Template can be written to (test cell write + read-back) | PASS |
| 25 | Written value survives save-and-reload | PASS |
| 26 | Formula columns are intact after write | PASS |
| 27 | Row 1–4 headers survive after write | PASS |
| 28 | Max data rows (305) matches expected capacity | PASS |
| 29 | Validation Sheet list names are accessible programmatically | PASS |
| 30 | Column map built from row 3 is deterministic across runs | PASS |
| 31 | Dropdown options can be extracted for all validated columns | PASS |

**Result: 31/31 PASS**

---

## Key Findings

| Finding | Impact |
|---------|--------|
| Template has 67 columns (not ~15 as assumed in Phase 1) | Column map must be read dynamically — no hardcoding |
| Data starts at Row 5 (not Row 2 as assumed in Phase 1) | All write operations offset by +4 rows |
| Formula columns are G, T, U, V (4 columns) | These must be skipped on write |
| Validation Sheet has 701 defined names / dropdown lists | Gemini must only output values from these lists |
| Max 305 data rows per template | Batch jobs must chunk at 305 products |
| Template is category-specific (watches template used for baseline) | Each category needs its own template file; column names differ |

---

## Corrections to Prior Assumptions

| Document | Old assumption | Corrected value |
|----------|---------------|----------------|
| Phase 1 CSV Spec | Column names hardcoded (e.g., "Product Title") | Must read from Row 3 dynamically |
| Phase 1 SRS | Data starts Row 2 | Data starts Row 5 |
| Phase 1 SRS | ~9 products per template | 305 products per template |
| Phase 2 Pipeline Design | GST column name "GST Rate" | Actual name: "GST %" |
| Phase 2 Pipeline Design | HSN column name "HSN Code" | Actual name: "HSN ID" |

---

## Notes

- Template used: `sample_data/templates/` (Meesho watches category)
- The test script is non-destructive — it writes to a temp copy and does not modify the source template
- This test must be re-run whenever a new category template is added to `sample_data/templates/`
