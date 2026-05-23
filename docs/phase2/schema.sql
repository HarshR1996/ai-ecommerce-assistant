-- ============================================================
-- DATABASE SCHEMA — AI E-Commerce Assistant for Meesho
-- V1 — Phase 2 Architecture & System Design
-- PostgreSQL 16+
-- ============================================================

-- Enum types
CREATE TYPE task_type AS ENUM ('LISTING', 'IMAGE_GENERATION', 'IMAGE_ANALYSIS', 'COMBINED');
CREATE TYPE task_status AS ENUM ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED');
CREATE TYPE image_mode AS ENUM ('fast', 'budget');
CREATE TYPE generation_method AS ENUM ('ai_generated', 'code_generated');
CREATE TYPE api_call_mode AS ENUM ('standard', 'batch');

-- ============================================================
-- TABLE: tasks
-- Central table — every API request creates one task
-- ============================================================
CREATE TABLE tasks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         VARCHAR(255) NOT NULL,
    type            task_type NOT NULL,
    status          task_status NOT NULL DEFAULT 'PENDING',
    image_mode      image_mode,                          -- NULL for listing-only tasks
    platform        VARCHAR(50) NOT NULL DEFAULT 'meesho',
    category        VARCHAR(255),                        -- detected from template: "Chronograph-Watches"

    -- Progress tracking
    total_products      INT NOT NULL DEFAULT 1,
    completed_products  INT NOT NULL DEFAULT 0,

    -- File paths
    input_template_path  TEXT,                           -- uploaded Meesho template
    output_template_path TEXT,                           -- filled template
    output_images_path   TEXT,                           -- output images directory / ZIP

    -- Batch API
    batch_job_id    VARCHAR(255),                        -- Google Batch API job ID (budget mode)

    -- Cost tracking
    total_tokens_input   INT NOT NULL DEFAULT 0,
    total_tokens_output  INT NOT NULL DEFAULT 0,
    total_cost_usd       DECIMAL(10,6) NOT NULL DEFAULT 0,

    -- Error info
    error_code      VARCHAR(50),
    error_message   TEXT,

    -- Timestamps
    created_at      TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    started_at      TIMESTAMP WITH TIME ZONE,
    completed_at    TIMESTAMP WITH TIME ZONE,
    expires_at      TIMESTAMP WITH TIME ZONE,            -- output file expiry (created_at + 24h)
    files_deleted   BOOLEAN NOT NULL DEFAULT FALSE       -- true after cleanup cron runs
);

-- Indexes for tasks
CREATE INDEX idx_tasks_user_status ON tasks (user_id, status);
CREATE INDEX idx_tasks_status ON tasks (status);
CREATE INDEX idx_tasks_expires ON tasks (expires_at, files_deleted);
CREATE INDEX idx_tasks_created ON tasks (created_at);
CREATE INDEX idx_tasks_batch ON tasks (batch_job_id) WHERE batch_job_id IS NOT NULL;

-- ============================================================
-- TABLE: task_products
-- One row per product in a bulk task
-- ============================================================
CREATE TABLE task_products (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id         UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    product_index   INT NOT NULL,                        -- order within batch (0, 1, 2, ...)
    status          task_status NOT NULL DEFAULT 'PENDING',

    -- Input
    input_description   TEXT,                            -- seller's text description
    input_image_paths   JSONB,                           -- array of 2-4 reference image paths

    -- AI results (JSONB for flexible schema per category)
    analysis_result     JSONB,                           -- Gemini analysis: product_type, colors, etc.
    listing_data        JSONB,                           -- generated listing: column_name → value pairs
    listing_validation  JSONB,                           -- validation results: dropdown matches, warnings

    -- Template reference
    template_row    INT,                                 -- which row in template this product was written to

    -- Cost
    tokens_used     INT NOT NULL DEFAULT 0,
    cost_usd        DECIMAL(10,6) NOT NULL DEFAULT 0,

    -- Timestamps
    created_at      TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    completed_at    TIMESTAMP WITH TIME ZONE
);

-- Indexes for task_products
CREATE INDEX idx_products_task ON task_products (task_id);
CREATE INDEX idx_products_status ON task_products (task_id, status);

-- ============================================================
-- TABLE: generated_images
-- One row per generated image (AI or code-generated)
-- ============================================================
CREATE TABLE generated_images (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id         UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    product_id      UUID NOT NULL REFERENCES task_products(id) ON DELETE CASCADE,
    slot            INT NOT NULL,                        -- image position (1-7)
    shot_type       VARCHAR(50) NOT NULL,                -- white_bg_main, alternate_angle, close_up, lifestyle, infographic, size_chart

    generation_method  generation_method NOT NULL,       -- ai_generated or code_generated

    -- Output
    file_path       TEXT,
    file_size_bytes INT,
    width           INT NOT NULL DEFAULT 1024,
    height          INT NOT NULL DEFAULT 1024,

    -- Validation
    compliance      JSONB,                               -- {white_bg, watermark_free, text_free, framing_ok, overall_pass}
    consistency_score DECIMAL(3,2),                      -- color match vs Image 1 (0.00-1.00)
    retries_used    INT NOT NULL DEFAULT 0,              -- regeneration attempts (max 2)
    needs_review    BOOLEAN NOT NULL DEFAULT FALSE,      -- true if validation failed after max retries

    -- Cost (0 for code_generated)
    tokens_used     INT NOT NULL DEFAULT 0,
    cost_usd        DECIMAL(10,6) NOT NULL DEFAULT 0,

    -- Timestamps
    created_at      TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

-- Indexes for generated_images
CREATE INDEX idx_images_task ON generated_images (task_id);
CREATE INDEX idx_images_product ON generated_images (product_id);
CREATE INDEX idx_images_review ON generated_images (needs_review) WHERE needs_review = TRUE;

-- ============================================================
-- TABLE: usage_records
-- Monthly aggregated usage per user
-- ============================================================
CREATE TABLE usage_records (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         VARCHAR(255) NOT NULL,
    month           VARCHAR(7) NOT NULL,                 -- YYYY-MM format (e.g., "2026-05")

    -- Usage counters
    listings_generated      INT NOT NULL DEFAULT 0,
    images_generated        INT NOT NULL DEFAULT 0,      -- total (AI + code)
    ai_images_generated     INT NOT NULL DEFAULT 0,      -- AI-generated only (billable)

    -- Token counters
    total_tokens_input      BIGINT NOT NULL DEFAULT 0,
    total_tokens_output     BIGINT NOT NULL DEFAULT 0,
    total_cost_usd          DECIMAL(10,4) NOT NULL DEFAULT 0,

    -- Tier info (from JWT at time of recording)
    tier            VARCHAR(50) NOT NULL,                -- free, starter, growth, pro
    max_listings    INT NOT NULL,                        -- tier limit
    max_images      INT NOT NULL,                        -- tier limit

    -- Timestamps
    updated_at      TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),

    -- Unique constraint: one record per user per month
    CONSTRAINT uq_usage_user_month UNIQUE (user_id, month)
);

-- Index for usage_records
CREATE INDEX idx_usage_user_month ON usage_records (user_id, month);

-- ============================================================
-- TABLE: api_cost_log
-- Append-only log of every Gemini API call
-- ============================================================
CREATE TABLE api_cost_log (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id         UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    model           VARCHAR(100) NOT NULL,               -- gemini-2.5-flash, imagen-4.0-generate-001
    call_type       VARCHAR(50) NOT NULL,                -- listing_gen, image_analysis, image_gen, image_retry
    mode            api_call_mode NOT NULL,              -- standard, batch

    -- Token usage
    tokens_input    INT NOT NULL,
    tokens_output   INT NOT NULL,
    cost_usd        DECIMAL(10,6) NOT NULL,

    -- Performance
    duration_ms     INT,                                 -- API call latency

    -- Result
    success         BOOLEAN NOT NULL,
    error_detail    TEXT,

    -- Timestamps
    created_at      TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

-- Indexes for api_cost_log
CREATE INDEX idx_cost_task ON api_cost_log (task_id);
CREATE INDEX idx_cost_created ON api_cost_log (created_at);
CREATE INDEX idx_cost_model ON api_cost_log (model, created_at);

-- ============================================================
-- COMMENTS
-- ============================================================
COMMENT ON TABLE tasks IS 'Central task tracking — one row per API request';
COMMENT ON TABLE task_products IS 'Per-product tracking within bulk tasks';
COMMENT ON TABLE generated_images IS 'Per-image tracking with validation results';
COMMENT ON TABLE usage_records IS 'Monthly usage aggregation for billing and quota enforcement';
COMMENT ON TABLE api_cost_log IS 'Append-only audit log of every Gemini API call for spend tracking';
