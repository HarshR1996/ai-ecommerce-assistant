# Phase 3 — Task 7/8: Quality Evaluation Scripts
## AI-Powered E-Commerce Assistant for Meesho

**Date:** May 2026  
**Status:** COMPLETE — automated scoring working, baseline results captured  
**Script:** `prototypes/quality_eval.py`  
**Commit:** `ef59700`

---

## Objective

Build an automated quality evaluation script that scores AI-generated Meesho listings (Excel) and product images against Meesho listing guidelines. Produces per-check PASS/WARN/FAIL results and an overall percentage score. This closes the feedback loop on Phase 3 — without measurable quality scores, we cannot know if the prototype is good enough for Phase 4.

---

## CLI Usage

```bash
# Evaluate listing only
python prototypes/quality_eval.py --listing output/accuracy_test.xlsx

# Evaluate images only
python prototypes/quality_eval.py --images output/images/product\ 1/

# Full evaluation (listing + images)
python prototypes/quality_eval.py --listing output/accuracy_test.xlsx --images output/images/product\ 1/

# With explicit template (optional — auto-detected from sample_data/templates/ otherwise)
python prototypes/quality_eval.py --listing output/accuracy_test.xlsx --template sample_data/templates/watches.xlsx
```

---

## Listing Checks

| Check | Severity | Condition |
|-------|----------|-----------|
| Required fields | FAIL if empty | All 9 required fields must be non-empty |
| Product Name length | FAIL if >60 | Meesho displays 60 chars max in search results |
| Price sanity | WARN | Meesho Price must be ≤ MRP |
| GST % valid | FAIL if invalid | Must be one of {0, 5, 12, 18, 28} |
| Dropdown compliance | WARN per violation | Each validated column value must appear in Validation Sheet list |
| Pincode format | WARN | Must be 6-digit string if present |
| Description quality | WARN | Should be 3–5 sentences |
| SKU uniqueness | FAIL | Duplicate SKU IDs across rows not allowed |

**Required fields checked:** Product Name, Meesho Price, MRP, GST %, SKU ID, Brand Name, Country of Origin, Net Quantity (N), Inventory.

**Dropdown bypass:** Group ID is intentionally excluded from dropdown validation (it is free text assigned by the pipeline, not a Meesho-defined list).

---

## Image Checks

| Check | Severity | Condition |
|-------|----------|-----------|
| Dimensions | FAIL | Must be exactly 1024×1024 pixels |
| File size | FAIL | Must be ≤ 2.0 MB |
| White background | WARN | Applies to white_bg_main, alternate_angle, infographic slots; checks 20×20px corner samples using ImageStat mean |
| Image has content | FAIL | Grayscale stddev must be > 10.0 (rejects blank/solid images) |

---

## Scoring Model

| Status | Weight |
|--------|--------|
| PASS | 1.0 |
| WARN | 0.5 |
| FAIL | 0.0 |

Overall score = sum(weights) / total_checks × 100%

**Exit code:** 0 if no FAILs; 1 if any FAIL present. CI/CD pipelines can use exit code to block bad batches.

---

## Baseline Results (Phase 3 Output)

### Listing Evaluation — `output/accuracy_test.xlsx` (4 products)

| Product | Required Fields | Name Length | Price | GST | Dropdowns | Description | Score |
|---------|----------------|-------------|-------|-----|-----------|-------------|-------|
| Product 1 | PASS | FAIL (>60) | PASS | PASS | PASS | PASS | 83% |
| Product 2 | PASS | PASS | PASS | PASS | PASS | PASS | 100% |
| Product 3 | PASS | FAIL (>60) | PASS | PASS | PASS | PASS | 83% |
| Product 4 | PASS | PASS | PASS | PASS | PASS | PASS | 100% |

**Overall listing score: 88%**  
**FAILs: 2** (Product Name too long — known Task 2 deferred issue)

### Image Evaluation — `output/images/product 1/` (4 slots)

| Slot | Dimensions | Size | White BG | Content | Score |
|------|-----------|------|----------|---------|-------|
| slot_1_white_bg_main | PASS | PASS | PASS | PASS | 100% |
| slot_2_alternate_angle | PASS | PASS | WARN (1 corner slightly dark) | PASS | 88% |
| slot_3_infographic | PASS | PASS | PASS | PASS | 100% |
| slot_4_lifestyle | PASS | PASS | N/A (not white BG) | PASS | 100% |

**Overall image score: 98%**  
**WARNs: 1** (slot 2 corner — known Task 3 deferred issue)

---

## Issues Found and Fixed During Development

| Issue | Fix Applied |
|-------|------------|
| Group ID dropdown false positive | Added `DROPDOWN_BYPASS = {"Group ID"}` constant; skipped in check |
| Pillow `getdata()` deprecation warning | Replaced pixel iteration with `ImageStat.Stat().mean` and `.stddev` |
| PyYAML not installed | `pip install pyyaml` — added to requirements |

---

## Template Auto-Detection

If `--template` is not provided, the script auto-detects the template by:
1. Scanning `sample_data/templates/` for `.xlsx` files
2. Matching the template whose column headers overlap most with the listing file
3. Using the best-match template for dropdown validation

If no template is found, dropdown compliance check is skipped (WARN logged).

---

## Phase 4 Integration Notes

1. **CI gate** — `quality_eval.py` exit code 1 on any FAIL. In Phase 4, the batch pipeline should run quality eval on every generated batch before marking the job as complete.
2. **Score threshold** — recommend rejecting batches below 85% per-product listing score or any image FAIL.
3. **Prompt feedback loop** — low scores on a specific check (e.g., Product Name consistently too long) should trigger automatic prompt tuning in Phase 4.
4. **Per-product JSON output** — consider adding `--json-out` flag in Phase 4 to write structured results for the API to return to the frontend.
