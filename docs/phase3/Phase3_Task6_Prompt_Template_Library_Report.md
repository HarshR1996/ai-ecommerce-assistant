# Phase 3 — Task 6/7: Prompt Template Library
## AI-Powered E-Commerce Assistant for Meesho

**Date:** May 2026  
**Status:** COMPLETE — all prompts extracted and versioned  
**Files:** `prompts/v1/*.yaml`, `prompts/loader.py`, `prompts/__init__.py`  
**Commit:** `353f9e5`

---

## Objective

Extract all hardcoded prompt strings from `csv_generator_poc.py` and `image_generator_poc.py` into versioned YAML config files. Build a reusable loader utility (`prompts/loader.py`) that all scripts and Phase 4 production code will use. This allows prompt iteration without touching Python code and creates a clear audit trail for prompt versions.

---

## File Structure Created

```
prompts/
  __init__.py           — package; re-exports render() and describe()
  loader.py             — core utility; lazy-loads + caches YAML files
  v1/
    product_analysis.yaml     — Pass 1: visual analysis for CSV generation
    category_check.yaml       — pre-flight: does product match category?
    listing_generation.yaml   — Pass 2: full listing generation + group ID
    image_analysis.yaml       — Pass 1: visual analysis for image generation
    shot_prompts.yaml         — 5 shot-type prompts for image generation
```

---

## Prompt Inventory

### `product_analysis.yaml`

| Key | Placeholders | Purpose |
|-----|-------------|---------|
| `analysis` | `{category}` | Extracts structured product facts from reference photos. Returns JSON with model_number, brand, colors, materials, spec fields. Includes CRITICAL RULES section to prevent hallucination. |

### `category_check.yaml`

| Key | Placeholders | Purpose |
|-----|-------------|---------|
| `category_check` | `{category}` | One-word YES/NO check: does the product in these images belong to category X? Aborts pipeline if NO. |

### `listing_generation.yaml`

| Key | Placeholders | Purpose |
|-----|-------------|---------|
| `listing` | `{category}`, `{image_count}`, `{facts_block}`, `{product_name}`, `{price}`, `{mrp}`, `{user_context}`, `{fields_block}` | Full 67-column listing generation. Dynamic `facts_block` and `fields_block` are assembled in Python and injected as kwargs. |
| `group_id` | `{count}`, `{summaries}`, `{example}` | Groups N products by style/color family, assigns Group IDs. |

### `image_analysis.yaml`

| Key | Placeholders | Purpose |
|-----|-------------|---------|
| `analysis` | (none — static) | Extracts product visual description as JSON for image generation: product_type, primary_colors, accent_colors, materials, shape, distinctive_features, brand_markings, model_markings, design_style, overall_description. |

### `shot_prompts.yaml`

| Key | Placeholders | Purpose |
|-----|-------------|---------|
| `white_bg_main` | (none — static) | Slot 1: front-facing, pure white background, product fills 80% frame |
| `alternate_angle` | (none — static) | Slot 2: side/back angle, same white background |
| `close_up` | (none — static) | Slot 3 (non-infographic): extreme close-up of key features |
| `lifestyle` | (none — static) | Slot 4: natural use context, environmental background |
| `infographic` | (none — static) | Slot 3 (infographic): white background + text callouts for specs |

---

## Loader API

```python
from prompts.loader import render, describe

# Static prompt (no placeholders)
prompt = render("image_analysis", "analysis")

# Prompt with placeholders
prompt = render("product_analysis", "analysis", category="Chronograph Watches")

# Get description (for logging/debugging)
desc = describe("listing_generation", "listing")
```

### Implementation Details

- **Lazy loading** — YAML files are only opened on first use
- **In-process cache** — `_cache: dict[str, dict]` avoids re-reading YAML on repeated calls
- **Rendering** — `str.format(**kwargs)` with `{placeholder}` syntax; JSON literal braces in templates escaped as `{{` and `}}`
- **Error messages** — raises `FileNotFoundError` with path if YAML missing; raises `KeyError` listing available keys if prompt key not found

---

## Changes to Existing Scripts

### `csv_generator_poc.py`

| Function | Before | After |
|----------|--------|-------|
| `_build_analysis_prompt()` | 40-line hardcoded string | `render("product_analysis", "analysis", category=...)` |
| `_build_category_check_prompt()` | Inline f-string | `render("category_check", "category_check", category=...)` |
| `_build_listing_prompt()` | 60-line hardcoded string | Python builds data kwargs, then `render("listing_generation", "listing", ...)` |
| `_assign_group_ids_smart()` | Inline multi-line string | `render("listing_generation", "group_id", ...)` |

### `image_generator_poc.py`

| Before | After |
|--------|-------|
| `SHOT_PROMPTS = {...}` dict (5 inline strings, ~30 lines) | Removed; `_get_shot_prompt(shot_type)` calls `render("shot_prompts", shot_type)` |
| `ANALYSIS_PROMPT = "..."` constant (~15 lines) | Removed; `_get_analysis_prompt()` calls `render("image_analysis", "analysis")` |

---

## YAML Versioning Strategy

All prompts live under `prompts/v1/`. When prompts are updated in Phase 4:
- Increment-compatible edits (wording tweaks, examples added) → edit in place, commit with descriptive message
- Breaking changes (new required fields, changed output schema) → copy to `prompts/v2/`, update `loader.py` default path, keep v1 for rollback

This allows A/B testing between versions and safe rollback if a prompt regression is detected.

---

## Testing

After the refactor, all existing scripts ran without regression:
- `csv_generator_poc.py` produced identical output before/after extraction
- `image_generator_poc.py` generated images successfully using the new loader
- `quality_eval.py` (Task 8) scored the same files at the same scores post-refactor
