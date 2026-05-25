# PROJECT STATUS
## AI-Powered E-Commerce Assistant for Meesho

**Last updated:** May 25, 2026  
**Current phase:** Phase 3 COMPLETE → Phase 4 starting  
**V1 target:** Meesho marketplace only

---

## Phase Overview

| Phase | Status | Duration | Completion |
|-------|--------|----------|-----------|
| Phase 1 — Research & discovery | COMPLETE | 2 weeks | April 2026 |
| Phase 2 — Architecture & design | COMPLETE | 2 weeks | May 2026 |
| **Phase 3 — Prototype & prompt eng.** | **COMPLETE** | 3 weeks | May 2026 |
| Phase 4 — Core development | UP NEXT | 4-6 weeks | Jun-Jul 2026 |
| Phase 5 — Integration & testing | Pending | 2-3 weeks | Aug 2026 |
| Phase 6 — Beta & launch | Pending | 2 weeks | Sep 2026 |

---

## Phase 3 — Prototype & Prompt Engineering (COMPLETE)

### Task Completion

| # | Task | Status | Deliverable | Key outcome |
|---|------|--------|-------------|-------------|
| 1 | Template integrity test | COMPLETE | `test_template_integrity.py` | 31/31 checks passing — template assumptions confirmed |
| 2 | CSV generator POC | COMPLETE* | `csv_generator_poc.py` | End-to-end listing generation; 88% quality score |
| 3 | Image generator POC | COMPLETE* | `image_generator_poc.py` | Chained 4-slot generation; 98% quality score |
| 4 | Infographic / slot 3 routing | COMPLETE | `image_generator_poc.py` | 25+ category keywords → auto-selects infographic vs close-up |
| 5 | Batch API POC | COMPLETE | `batch_api_poc.py` | Listing batch validated; two-pass image batch architecture confirmed |
| 6 | Prompt template library | COMPLETE | `prompts/v1/` + `loader.py` | 5 YAML files, loader utility, caching, versioning strategy |
| 7 | Quality evaluation scripts | COMPLETE | `quality_eval.py` | 8 listing checks + 4 image checks; exit code 1 on FAIL |

*Known accuracy issues deferred to Phase 4 — see Deferred Issues below.

---

### Key Decisions Made in Phase 3

1. **Vertex AI (not AI Studio)** — `genai.Client(vertexai=True)` + ADC. No API key in code. Better quota, SLA, and IAM role auth (`roles/aiplatform.user`).
2. **Chained image generation** — Slot 1 generated first, then each of slots 2–4 receives slot 1 as visual anchor. Prevents style drift across the 4-image set.
3. **Two-pass batch image architecture** — Pass 1 batch job = all slot 1s. Pass 2 batch job = all slot 2-4s conditioned on their respective slot 1. Preserves chaining and achieves 50% batch discount on all 4 slots.
4. **Prompt-only JSON method** — Never use Gemini SDK structured-output/schema. Free text + regex extraction only. Confirmed reliable across all tests.
5. **Dynamic column map** — Template column headers read from Row 3 at runtime. Zero hardcoded column indices in any script.
6. **YAML prompt versioning** — All prompts in `prompts/v1/`. Loader caches on first read. Breaking prompt changes get a new version directory.
7. **Quality gate** — `quality_eval.py` exits with code 1 on any FAIL. Phase 4 CI will use this as a batch submission gate.

---

### Phase 3 Deliverables

| File | Type | Purpose |
|------|------|---------|
| `prototypes/test_template_integrity.py` | Test script | Template structure validation |
| `prototypes/csv_generator_poc.py` | POC script | End-to-end listing generation |
| `prototypes/image_generator_poc.py` | POC script | 4-slot product image generation |
| `prototypes/batch_api_poc.py` | POC script | Batch API validation |
| `prototypes/quality_eval.py` | Eval script | Automated quality scoring |
| `prompts/__init__.py` | Package | Prompt package entry point |
| `prompts/loader.py` | Utility | YAML loader with caching and rendering |
| `prompts/v1/product_analysis.yaml` | Prompt | Visual analysis for CSV pipeline |
| `prompts/v1/category_check.yaml` | Prompt | Pre-flight category verification |
| `prompts/v1/listing_generation.yaml` | Prompt | 67-column listing generation |
| `prompts/v1/image_analysis.yaml` | Prompt | Visual analysis for image pipeline |
| `prompts/v1/shot_prompts.yaml` | Prompt | 5 shot-type prompts |
| `docs/phase3/Phase3_Task1_Template_Integrity_Report.md` | Report | Task 1 findings |
| `docs/phase3/Phase3_Task2_CSV_Generator_Report.md` | Report | Task 2 findings |
| `docs/phase3/Phase3_Task3_Image_Generator_Report.md` | Report | Task 3 findings |
| `docs/phase3/Phase3_Task4_Infographic_Report.md` | Report | Task 4 findings |
| `docs/phase3/Phase3_Task5_Batch_API_Report.md` | Report | Task 5 findings + two-pass decision |
| `docs/phase3/Phase3_Task6_Prompt_Template_Library_Report.md` | Report | Task 6 prompt inventory |
| `docs/phase3/Phase3_Task7_Quality_Evaluation_Report.md` | Report | Task 7 baseline results |
| `docs/phase3/Phase3_Master_Summary.md` | Summary | Full Phase 3 summary |
| `docs/phase3/PROJECT_STATUS_Phase3.md` | Status | This document |

---

### Quality Baseline (End of Phase 3)

| Metric | Value | Notes |
|--------|-------|-------|
| Template integrity checks | 31/31 | All structural assumptions confirmed |
| Listing quality score | 88% | 2 FAILs (Product Name > 60 chars) — known issue, deferred |
| Image quality score | 98% | 1 WARN (slot 2 corner) — known issue, deferred |
| Batch listing turnaround | ~8 min | 4-request job on Vertex AI Batch API |
| Standard mode cost per product | ~₹13.09 | ₹0.06 text + ₹13.03 images |
| Batch mode cost per product | ~₹6.55 | 50% discount on image generation |
| Image generation time (standard) | ~180s | 4 slots, chained, single product |

---

### Deferred Issues (To Fix in Phase 4)

These are known accuracy bugs that do not block Phase 3 completion but must be resolved before Phase 4 ships to users.

#### From CSV Generator (Task 2)

| Issue | Severity | Proposed Fix |
|-------|----------|-------------|
| Product Name often exceeds 60 chars | HIGH | Stronger constraint in prompt + summary rewrite step |
| Model number not readable from photos | MEDIUM | pytesseract OCR pass OR optional user input field |
| Dropdown mismatch on some columns | MEDIUM | Inject more valid-value examples in listing prompt per column |
| General spec field accuracy | LOW | Prompt tuning guided by quality_eval.py scores |

#### From Image Generator (Task 3)

| Issue | Severity | Proposed Fix |
|-------|----------|-------------|
| Slot 2 alternate_angle occasional dark corner | LOW | Widen white-BG threshold from 235 to 220 |
| Close-up corner check false positive | LOW | Exclude `close_up` from corner-white validation |
| General image product accuracy | MEDIUM | Monitor with quality_eval.py; prompt tuning if below 90% |

---

### Critical Risk: Model Deprecation

`gemini-2.5-flash-image` **deprecates October 2, 2026.**  
V1 launches September 2026 — approximately 1 month of production use before deprecation.

**Required action before August 2026:**
1. Evaluate Gemini 3.x image successor (expected to be announced by Anthropic/Google by Q3 2026)
2. Test it against Phase 3 quality baseline (must achieve ≥98% image score)
3. Migrate `MODEL_IMAGE_GEN` constant in `image_generator_poc.py` and Phase 4 production code

Imagen 4 was evaluated in Phase 2 and **rejected** — text-to-image only, cannot accept reference images. It cannot generate exact product likeness. Do not re-evaluate Imagen 4.

---

## What's Next: Phase 4 — Core Development

### Priority Build Order

1. **FastAPI skeleton** — app factory, health check, auth middleware (JWT verification), error handlers
2. **Database layer** — SQLAlchemy models for all 5 tables; Alembic migrations; connection pooling
3. **Celery workers** — `listing_queue`, `image_queue`, `batch_queue`; Redis broker; task state machine
4. **Listing pipeline** — productionize `csv_generator_poc.py` into `services/listing_service.py`; fix deferred Task 2 accuracy issues
5. **Image pipeline** — productionize `image_generator_poc.py` into `services/image_service.py`; fix deferred Task 3 accuracy issues
6. **Batch/Budget mode** — implement two-pass batch job (confirmed architecture from Task 5)
7. **Template writer** — `services/template_writer.py`; thread-safe openpyxl write with chunking at 305 rows
8. **Quality gate** — integrate `quality_eval.py` as a post-generation CI check before job marked complete
9. **API endpoints** — implement all 9 endpoints from `API_Contract_OpenAPI_Spec.yaml`
10. **Docker Compose** — FastAPI + Celery workers + Redis + PostgreSQL

### Files to Build

| File | Description |
|------|-------------|
| `app/main.py` | FastAPI app factory, router registration |
| `app/api/v1/*.py` | Route handlers for all 9 API endpoints |
| `app/services/listing_service.py` | Production listing pipeline |
| `app/services/image_service.py` | Production image pipeline |
| `app/services/batch_service.py` | Two-pass batch job orchestration |
| `app/services/template_writer.py` | Thread-safe Meesho Excel writer |
| `app/models/*.py` | SQLAlchemy ORM models (5 tables) |
| `app/workers/*.py` | Celery tasks for 3 queues |
| `app/middleware/auth.py` | JWT verification middleware |
| `docker-compose.yml` | Full local dev stack |
| `Dockerfile` | FastAPI service container |

### Team Alignment Needed Before Phase 4 Starts

- [ ] Hosting provider decision — recommend DigitalOcean Bangalore or Vultr Mumbai
- [ ] Deployment timeline alignment — target Sep 2026 launch
- [ ] Revenue split model — recommend ₹8-10 per product API fee
- [ ] Partner to review wireframes (Phase2_Task9_Frontend_Wireframes.jsx) and provide UI feedback
- [ ] Schedule Gemini 3.x image successor evaluation (deadline Aug 2026)

---

## Key Metrics (Updated with Phase 3 Findings)

| Metric | Phase 2 value | Phase 3 update | Source |
|--------|---------------|----------------|--------|
| Cost per listing (text) | ₹0.06 | ₹0.06 (confirmed) | Task 2 |
| Cost per image (standard) | ₹3.26 ($0.039) | ₹3.26 (confirmed) | Task 3 |
| Cost per image (batch, 50% off) | ₹1.63 | ₹1.63 (confirmed) | Task 5 |
| Cost per product (standard, 4 imgs) | ₹13.22 | ₹13.09 (measured) | Task 3 |
| Cost per product (batch, 4 imgs) | ₹6.61 | ₹6.55 (measured) | Task 5 |
| Listing quality score | N/A | 88% | Task 7 |
| Image quality score | N/A | 98% | Task 7 |
| Template integrity | N/A | 31/31 PASS | Task 1 |
| Batch turnaround time | ~30 min estimated | ~8 min actual | Task 5 |
| Image generation time (standard) | ~44s estimated | ~180s actual (4 slots) | Task 3 |

---

## Risk Register (Updated with Phase 3)

| Risk | Status | Notes |
|------|--------|-------|
| `gemini-2.5-flash-image` deprecates Oct 2026 | OPEN | Must evaluate successor model by Aug 2026. Imagen 4 rejected (no image-to-image). |
| Product Name accuracy (>60 chars) | CONFIRMED — fix required | 50% failure rate in tests. High priority for Phase 4. |
| Batch API incompatible with image generation | RESOLVED | Two-pass architecture confirmed. No Phase 4 blocker. |
| Dropdown compliance issues | LOW | Only Group ID triggered (correctly bypassed). Other columns clean. |
| Chained generation latency | CONFIRMED | ~180s for 4 slots per product in standard mode. Acceptable for Fast mode; batch mode hides latency. |
| Template format changes by Meesho | LOW | Dynamic column map reader; re-run `test_template_integrity.py` on any new template. |
| JSON output reliability | LOW | 100% parse success in all Phase 3 tests. Retry logic added. |
