# PROJECT STATUS
## AI-Powered E-Commerce Assistant for Meesho

**Last updated:** May 3, 2026  
**Current phase:** Phase 2 COMPLETE → Phase 3 starting  
**V1 target:** Meesho marketplace only

---

## Phase overview

| Phase | Status | Duration | Completion |
|-------|--------|----------|-----------|
| Phase 1 — Research & discovery | ✅ COMPLETE | 2 weeks | April 2026 |
| Phase 2 — Architecture & design | ✅ COMPLETE | 2 weeks | May 2026 |
| Phase 3 — Prototype & prompt eng. | 🔜 UP NEXT | 2-3 weeks | May-Jun 2026 |
| Phase 4 — Core development | ⏳ Pending | 4-6 weeks | Jun-Jul 2026 |
| Phase 5 — Integration & testing | ⏳ Pending | 2-3 weeks | Aug 2026 |
| Phase 6 — Beta & launch | ⏳ Pending | 2 weeks | Sep 2026 |

---

## Phase 2 — Architecture & design (COMPLETE)

### Task completion

| # | Task | Status | Deliverable | Key outcome |
|---|------|--------|-------------|-------------|
| 1 | System architecture diagram | ✅ Done | Phase2_Task1_System_Architecture.docx | High-level architecture, API flow, multi-user concurrency, Tier 1 capacity, file storage design |
| 2 | API contract definition | ✅ Done | API_Contract_OpenAPI_Spec.yaml + Phase2_Task2_API_Contract.docx | 9 endpoints, request/response schemas, error codes, integration patterns |
| 3 | CSV processing pipeline design | ✅ Done | Phase2_Task3_CSV_Processing_Pipeline.docx | 6-stage pipeline, 67 columns classified, dropdown validation, dynamic template parsing |
| 4 | Image generation pipeline design | ✅ Done | Phase2_Task4_Image_Generation_Pipeline_Updated.docx | Chained generation, 2-4 reference images, category-specific templates, infographics, size charts |
| 5 | Database schema design | ✅ Done | Phase2_Task5_Database_Schema.docx | 5 PostgreSQL tables, 4 Redis keys, indexes, migration strategy |
| 6 | Authentication strategy | ✅ Done | Phase2_Task6_Authentication_Strategy.docx | Shared JWT (HS256), tier from token, 4 subscription tiers, partner checklist |
| 7 | Queue & async architecture | ✅ Done | Phase2_Task7_Queue_Architecture.docx | 3 queues, 6 workers, retry strategy, rate limiting, scaling plan |
| 8 | Error handling strategy | ✅ Done | Phase2_Task8_Error_Handling.docx | 4-layer error taxonomy, graceful degradation, partial success, support references |
| 9 | Frontend wireframes | ✅ Done | Phase2_Task9_Frontend_Wireframes.jsx | 6 interactive screens, step-by-step flows, API mapping |
| 10 | Cost modeling | ✅ Done | Phase2_Task10_Cost_Modeling.docx | API costs, server costs, break-even analysis, model deprecation alert |
| 11 | Pricing tier finalization | ✅ Done | Phase2_Task11_Pricing_Tiers.docx | 4 tiers (Free/Starter/Growth/Pro), overage pricing, margin analysis |
| 12 | Final documentation | ✅ Done | Phase2_Master_Summary.docx + PROJECT_STATUS.md | Phase 2 compilation, status update |

### Key decisions made in Phase 2

1. **Database:** PostgreSQL (primary) + Redis (real-time counters, caching, message broker)
2. **Authentication:** Shared JWT secret (HS256) — partner signs, we verify. Tier from JWT claim.
3. **Queue architecture:** 3 separate queues (listing, image, batch) with dedicated worker pools
4. **Image consistency:** Chained generation — Image 1 first, then each subsequent image includes reference + Image 1
5. **Reference images:** Minimum 2, maximum 4 reference photos per product (updated from 1-5)
6. **Category-specific images:** Infographics (code + AI hybrid) and size charts (code-only) — zero AI cost
7. **Dual-mode processing:** Fast (standard API, ~44s) vs Budget (Batch API, 50% cheaper, 30min-2hr)
8. **Pricing model:** Base subscription + included product credits + per-product overage charges
9. **Pricing tiers:** Free ₹0 / Starter ₹799 / Growth ₹1,999 / Pro ₹4,999 per month
10. **Server:** VPS with 4 vCPU, 8 GB RAM — ₹4,500/month covers 50+ users
11. **File storage:** Local disk V1 with StorageBackend abstraction for S3 migration in V2

### Critical discoveries

| Discovery | Impact | Action |
|-----------|--------|--------|
| gemini-2.5-flash-image deprecated Oct 2, 2026 | V1 launches Sep 2026 — ~1 month of production usage before shutdown | **OPEN:** Imagen 4 evaluated and rejected (text-to-image only, cannot match exact product). Sticking with `gemini-2.5-flash-image` on Vertex AI for now. **Action:** evaluate Gemini 3.x image successor by Aug 2026 and migrate before deprecation. |
| Phase 1 pricing tiers lose money at full utilization | Standard ₹999 loses ₹631/user, Pro ₹2,499 loses ₹5,651/user | Restructured pricing: higher prices, lower quotas, overage charges |
| Real Meesho template has 67 columns, 701 validations | Column names differ from Phase 1 assumptions, data starts at Row 5 not Row 2 | Parser must be fully dynamic, read dropdowns from Validation Sheet |
| Batch API gives 50% off image generation | Per-product cost drops from ₹13.22 to ₹6.61 | Built dual-mode into architecture from day one |
| Tier 1 RPM is ~500 (not 150 as assumed) | Much higher throughput capacity | Rate limiting redesigned around actual limits |

### Corrections to Phase 1 documents

| Document | What changed |
|----------|-------------|
| Feature Specification | Column names: Product Title → Product Name, GST Rate → GST %, HSN Code → HSN ID |
| Feature Specification | Input requirement: minimum 2 reference images per product (was 1) |
| SRS | Data starts at Row 5 (was Row 2), max 305 products per template (was 9) |
| CSV Specifications | Separator || not universal — some categories have no separator fields |
| Prompt Engineering | Column names must be read dynamically from each template, not hardcoded |
| PRD | Added Budget mode (Batch API), infographic generation, size chart generation |
| Risk Assessment | Added model deprecation risk (Oct 2026) and pricing risk |

### Phase 2 deliverables

| Document | Type | File |
|----------|------|------|
| System Architecture | Design (.docx) | Phase2_Task1_System_Architecture.docx |
| API Contract (OpenAPI) | Spec (.yaml) | API_Contract_OpenAPI_Spec.yaml |
| API Contract (Guide) | Design (.docx) | Phase2_Task2_API_Contract.docx |
| CSV Processing Pipeline | Design (.docx) | Phase2_Task3_CSV_Processing_Pipeline.docx |
| Image Generation Pipeline | Design (.docx) | Phase2_Task4_Image_Generation_Pipeline_Updated.docx |
| Database Schema | Design (.docx) | Phase2_Task5_Database_Schema.docx |
| Authentication Strategy | Design (.docx) | Phase2_Task6_Authentication_Strategy.docx |
| Queue Architecture | Design (.docx) | Phase2_Task7_Queue_Architecture.docx |
| Error Handling Strategy | Design (.docx) | Phase2_Task8_Error_Handling.docx |
| Frontend Wireframes | Prototype (.jsx) | Phase2_Task9_Frontend_Wireframes.jsx |
| Cost Modeling | Analysis (.docx) | Phase2_Task10_Cost_Modeling.docx |
| Pricing Tiers | Analysis (.docx) | Phase2_Task11_Pricing_Tiers.docx |
| Master Summary | Compilation (.docx) | Phase2_Master_Summary.docx |
| Updated Project Status | Status (.md) | PROJECT_STATUS.md |

---

## What's next: Phase 3 — Prototype & prompt engineering

### Priority tasks

1. Template integrity test — open Meesho template with openpyxl → write 1 cell → save → upload to Meesho → verify QC accepts
2. Working CSV generator POC — parse real template → call Gemini → fill template → download
3. Working image generator POC — upload reference photos → analyze → generate 4 images → validate
4. Infographic generation POC — extract features with AI → overlay with Pillow → output 1024x1024
5. Size chart template POC — generate standard size charts for fashion/footwear categories
6. Chained generation consistency test — compare chained vs parallel across 20 products
7. Multi-category template testing — test with 3+ different Meesho category templates
8. Batch API integration test — submit 20-image batch → verify results within 2 hours
9. Prompt template library — build versioned config files for all prompt templates
10. Quality evaluation framework — automated scoring for listing quality and image compliance
11. Gemini 3.1 Flash Image testing — test as backup for model migration
12. User interviews (deferred from Phase 1) — interview 5-10 Meesho sellers alongside prototype

### Team alignment needed

- [x] ~~Architecture review with dev partner~~ → Phase 2 docs ready for review
- [x] ~~API contract agreed~~ → OpenAPI spec finalized
- [x] ~~Authentication approach~~ → Shared JWT (HS256) decided
- [ ] Hosting provider decision — recommend DigitalOcean Bangalore or Vultr Mumbai
- [ ] Deployment timeline alignment — target Sep 2026 launch
- [ ] Revenue split model — recommend API fee per product (₹8-10/product)
- [ ] Partner to review wireframes and provide UI feedback
- [ ] Schedule Gemini 3.x image successor evaluation for `gemini-2.5-flash-image` migration (deadline Aug 2026)

---

## Key metrics (updated with Phase 2 findings)

| Metric | Phase 1 value | Phase 2 update | Source |
|--------|---------------|----------------|--------|
| Cost per listing (text-only) | ₹0.058 | ₹0.06 (confirmed) | Task 10 |
| Cost per image (standard) | ₹3.257 | ₹3.26 ($0.039/image) | Task 10 |
| Cost per image (batch, 50% off) | N/A | ₹1.63 ($0.0195/image) | Task 10 — NEW |
| Cost per product (standard, 4 imgs) | ₹13.18 | ₹13.22 (with analysis) | Task 10 |
| Cost per product (batch, 4 imgs) | N/A | ₹6.61 | Task 10 — NEW |
| Server cost (monthly) | N/A | ₹4,500/month | Task 10 — NEW |
| Break-even users | N/A | 15 Starter users | Task 11 — NEW |
| Starter margin at 100% use | N/A | 59% | Task 11 — NEW |
| Growth margin at 100% use | N/A | 50% | Task 11 — NEW |
| Tier 1 RPM (Flash Image) | ~150 (assumed) | ~500 (actual) | Task 1 |
| Tier 1 spend cap | N/A | $250/month | Task 1 |
| Products/month at cap (batch) | N/A | ~3,160 | Task 1 |
| Template columns (watches) | ~15 assumed | 67 actual | Task 1 template analysis |
| Template validations | Unknown | 701 data validations | Task 1 template analysis |
| Template data rows | 9 assumed | 305 actual | Task 1 template analysis |

---

## Risk updates (from Phase 2)

| Risk | Phase 1 status | Phase 2 update |
|------|---------------|----------------|
| Gemini API pricing increases | Medium probability | MITIGATED: Migrated to Vertex AI (better SLA + IAM auth). `gemini-2.5-flash-image` still $0.039/image — Imagen 4 was cheaper but rejected (text-to-image only, cannot match exact product). |
| Image quality inconsistency | Medium probability | MITIGATED: Chained generation + multi-reference + validation pipeline |
| Meesho CSV template format changes | Low probability | MITIGATED: Dynamic parser reads column headers, not hardcoded |
| JSON output reliability drops | Low probability | MITIGATED: Prompt method locked, retry logic designed |
| High server costs at scale | Low probability | CONFIRMED LOW: ₹4,500/month covers 50+ users |
| NEW: Pricing model loses money | — | RESOLVED: Restructured from flat subscription to base + overage model |
| NEW: Model deprecation risk | — | OPEN: `gemini-2.5-flash-image` deprecates Oct 2, 2026. Imagen 4 evaluated and rejected (text-to-image only). Must evaluate Gemini 3.x image successor and migrate by Aug 2026. |
