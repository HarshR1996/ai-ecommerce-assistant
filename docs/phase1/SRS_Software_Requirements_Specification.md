# Software Requirements Specification (SRS)
## V1 — AI E-Commerce Assistant for Meesho

**Version:** 1.0  
**Last updated:** April 2026  
**Scope:** V1 — Meesho marketplace only

---

## 1. System overview

The AI E-Commerce Assistant is a REST API microservice that automates product listing creation and image generation for Meesho sellers. It runs as an independent server, connected to the main desktop application via HTTPS API calls.

### 1.1 System context

```
Desktop App (Partner) ←→ [HTTPS/REST] ←→ AI API Service (You) ←→ Gemini API (Google)
```

### 1.2 Tech stack

| Layer | Technology | Version |
|-------|-----------|---------|
| Language | Python | 3.11+ |
| Web framework | FastAPI | Latest |
| AI provider | Google Vertex AI (Gemini) | gemini-2.5-flash (text); gemini-2.5-flash-image (image, deprecates Oct 2026) |
| Task queue | Celery | Latest |
| Message broker | Redis | Latest |
| File handling | openpyxl (Excel), Pillow (images) | Latest |
| Containerization | Docker + Docker Compose | Latest |
| API documentation | Auto-generated (FastAPI/Swagger) | — |

---

## 2. Functional requirements

### 2.1 FR-01: Product listing generation

| ID | Requirement |
|----|-------------|
| FR-01.1 | System SHALL accept an empty Meesho Excel template (.xls/.xlsx) as input |
| FR-01.2 | System SHALL accept product information as text description (string) |
| FR-01.3 | System SHALL accept product information as image(s) (JPG/PNG, max 10MB each) |
| FR-01.4 | System SHALL accept both text + images simultaneously |
| FR-01.5 | System SHALL auto-detect the Meesho product category from the template |
| FR-01.6 | System SHALL parse all column headers from the uploaded template |
| FR-01.7 | System SHALL classify each column as AI-fillable, seller-required, or auto-derivable |
| FR-01.8 | System SHALL generate content for all AI-fillable columns using Gemini API |
| FR-01.9 | System SHALL output valid JSON matching exact Meesho column names |
| FR-01.10 | System SHALL fill the original template with generated data |
| FR-01.11 | System SHALL return the filled Excel file in the same format as uploaded |
| FR-01.12 | System SHALL leave seller-required fields blank or with placeholder markers |
| FR-01.13 | System SHALL validate: title ≤120 chars, description ≤1000 chars, keywords separated by \|\| |
| FR-01.14 | System SHALL include Hindi keyword transliterations in search keywords |
| FR-01.15 | System SHALL auto-detect HSN code from product category |
| FR-01.16 | System SHALL derive GST rate from HSN code |

### 2.2 FR-02: Product image generation

| ID | Requirement |
|----|-------------|
| FR-02.1 | System SHALL accept raw product images (JPG/PNG/WebP, max 10MB each) |
| FR-02.2 | System SHALL analyze input images to detect product type, colors, material, and quality |
| FR-02.3 | System SHALL check input image compliance against Meesho guidelines |
| FR-02.4 | System SHALL generate 2-4 Meesho-compliant product images per request |
| FR-02.5 | System SHALL output images at 1024x1024 pixels, 1:1 aspect ratio |
| FR-02.6 | System SHALL output images in JPG format |
| FR-02.7 | System SHALL generate white-background main shots |
| FR-02.8 | System SHALL generate alternate angle and detail shots as secondary images |
| FR-02.9 | System SHALL validate output: no watermarks (OCR check), white background (color analysis), proper framing |
| FR-02.10 | System SHALL compress output images to under 2MB each |
| FR-02.11 | System SHALL return images as individual files or ZIP package |
| FR-02.12 | System SHALL process image generation asynchronously (task queue) |

### 2.3 FR-03: API endpoints

| ID | Method | Endpoint | Description |
|----|--------|----------|-------------|
| FR-03.1 | POST | `/api/v1/listing/generate` | Upload template + description/images → async task |
| FR-03.2 | GET | `/api/v1/listing/status/{task_id}` | Check listing generation status |
| FR-03.3 | GET | `/api/v1/listing/download/{task_id}` | Download filled Excel file |
| FR-03.4 | POST | `/api/v1/images/generate` | Upload raw images → async task |
| FR-03.5 | GET | `/api/v1/images/status/{task_id}` | Check image generation status |
| FR-03.6 | GET | `/api/v1/images/download/{task_id}` | Download generated images (ZIP) |
| FR-03.7 | POST | `/api/v1/images/analyze` | Analyze image for Meesho compliance (sync) |
| FR-03.8 | GET | `/api/v1/usage/{user_id}` | Get user's usage stats |
| FR-03.9 | GET | `/api/v1/health` | Health check endpoint |

### 2.4 FR-04: Authentication & authorization

| ID | Requirement |
|----|-------------|
| FR-04.1 | All endpoints (except /health) SHALL require Bearer token authentication |
| FR-04.2 | System SHALL validate tokens against the main app's auth service |
| FR-04.3 | System SHALL extract user_id from the token for usage tracking |
| FR-04.4 | System SHALL reject requests with invalid/expired tokens (401) |

### 2.5 FR-05: Usage tracking

| ID | Requirement |
|----|-------------|
| FR-05.1 | System SHALL track per-user: listings generated, images generated, tokens consumed |
| FR-05.2 | System SHALL enforce subscription tier limits (listings/month, images/month) |
| FR-05.3 | System SHALL return 429 when user exceeds their plan limits |
| FR-05.4 | System SHALL expose usage stats via API endpoint |

---

## 3. Non-functional requirements

### 3.1 Performance

| ID | Requirement |
|----|-------------|
| NFR-01 | Listing generation SHALL complete in <30 seconds |
| NFR-02 | Single image generation SHALL complete in <15 seconds |
| NFR-03 | 4-image set SHALL complete in <60 seconds |
| NFR-04 | API SHALL handle 50+ concurrent users |
| NFR-05 | API response time for status checks SHALL be <200ms |

### 3.2 Reliability

| ID | Requirement |
|----|-------------|
| NFR-06 | JSON output SHALL have 100% parse success rate |
| NFR-07 | System SHALL retry failed Gemini API calls (max 3 retries with exponential backoff) |
| NFR-08 | System SHALL gracefully handle Gemini API outages (queue requests, notify user) |
| NFR-09 | System SHALL detect incomplete JSON and auto-retry with higher token limit |
| NFR-10 | System uptime target: 99.5% |

### 3.3 Security

| ID | Requirement |
|----|-------------|
| NFR-11 | All API communication SHALL use HTTPS |
| NFR-12 | Uploaded files SHALL be scanned for malware/invalid formats before processing |
| NFR-13 | Generated files SHALL be stored temporarily and auto-deleted after 24 hours |
| NFR-14 | GCP credentials SHALL use Application Default Credentials (ADC); no API key stored in code or env vars. IAM role roles/aiplatform.user required. |
| NFR-15 | Rate limiting SHALL be enforced per user (based on subscription tier) |

### 3.4 Scalability

| ID | Requirement |
|----|-------------|
| NFR-16 | Architecture SHALL support horizontal scaling (multiple API server instances) |
| NFR-17 | Task queue SHALL support multiple worker nodes |
| NFR-18 | File storage SHALL support migration from local to cloud (S3-compatible) |
| NFR-19 | Marketplace adapters SHALL be pluggable (add new platforms without modifying core) |

---

## 4. Data models

### 4.1 Task

```
Task {
  id: UUID
  user_id: string
  type: enum (LISTING | IMAGE_GENERATION | IMAGE_ANALYSIS)
  status: enum (PENDING | PROCESSING | COMPLETED | FAILED)
  input_file_path: string (nullable)
  input_text: string (nullable)
  output_file_path: string (nullable)
  error_message: string (nullable)
  tokens_used_input: int
  tokens_used_output: int
  cost_usd: decimal
  created_at: datetime
  completed_at: datetime (nullable)
}
```

### 4.2 Usage record

```
UsageRecord {
  id: UUID
  user_id: string
  month: string (YYYY-MM)
  listings_generated: int
  images_generated: int
  total_tokens_input: int
  total_tokens_output: int
  total_cost_usd: decimal
}
```

---

## 5. Error handling

| Error code | HTTP status | Meaning |
|-----------|------------|---------|
| AUTH_INVALID | 401 | Invalid or expired authentication token |
| PLAN_EXCEEDED | 429 | User has exceeded their subscription limits |
| RATE_LIMITED | 429 | Too many requests per minute |
| INVALID_FILE | 400 | Uploaded file is not a valid Meesho Excel template |
| INVALID_IMAGE | 400 | Uploaded image format not supported or too large |
| GEMINI_ERROR | 502 | Gemini API returned an error or is unavailable |
| GENERATION_FAILED | 500 | AI generation failed after max retries |
| TASK_NOT_FOUND | 404 | Task ID does not exist |
| TASK_EXPIRED | 410 | Task output has expired (>24 hours) |

---

## 6. Constraints and assumptions

1. V1 supports Meesho only — no other marketplace adapters
2. Image generation uses `gemini-2.5-flash-image` on Vertex AI (image-to-image; Imagen 4 rejected — text-to-image only, cannot match exact product). Migration to Gemini 3.x image successor planned by Aug 2026 before Oct 2 deprecation.
3. Main desktop app handles all user management, subscription billing, and UI
4. AI API service handles only AI processing, usage tracking, and file management
5. Maximum file upload size: 10 MB per file
6. Maximum 9 products per batch (matching Meesho's catalog limit)
7. Generated files are temporary — auto-deleted after 24 hours
