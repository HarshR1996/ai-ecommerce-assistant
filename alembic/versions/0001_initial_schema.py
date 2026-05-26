"""Initial schema — all 5 tables with enums and indexes

Revision ID: 0001
Revises:
Create Date: 2026-05-25
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# postgresql.ENUM with create_type=False — type is pre-created via DO...EXCEPTION below
_task_type = postgresql.ENUM(name="task_type", create_type=False)
_task_status = postgresql.ENUM(name="task_status", create_type=False)
_image_mode = postgresql.ENUM(name="image_mode", create_type=False)
_generation_method = postgresql.ENUM(name="generation_method", create_type=False)
_api_call_mode = postgresql.ENUM(name="api_call_mode", create_type=False)


def upgrade() -> None:
    # Create enum types idempotently using DO...EXCEPTION (works reliably with asyncpg)
    op.execute(sa.text("""
        DO $$ BEGIN
            CREATE TYPE task_type AS ENUM ('LISTING', 'IMAGE_GENERATION', 'IMAGE_ANALYSIS', 'COMBINED');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """))
    op.execute(sa.text("""
        DO $$ BEGIN
            CREATE TYPE task_status AS ENUM ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """))
    op.execute(sa.text("""
        DO $$ BEGIN
            CREATE TYPE image_mode AS ENUM ('fast', 'budget');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """))
    op.execute(sa.text("""
        DO $$ BEGIN
            CREATE TYPE generation_method AS ENUM ('ai_generated', 'code_generated');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """))
    op.execute(sa.text("""
        DO $$ BEGIN
            CREATE TYPE api_call_mode AS ENUM ('standard', 'batch');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
    """))

    # --- tasks ---
    op.create_table(
        "tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("type", _task_type, nullable=False),
        sa.Column("status", _task_status, server_default="PENDING", nullable=False),
        sa.Column("image_mode", _image_mode, nullable=True),
        sa.Column("platform", sa.String(50), server_default="meesho", nullable=False),
        sa.Column("category", sa.String(255), nullable=True),
        sa.Column("total_products", sa.Integer(), server_default="1", nullable=False),
        sa.Column("completed_products", sa.Integer(), server_default="0", nullable=False),
        sa.Column("input_template_path", sa.Text(), nullable=True),
        sa.Column("output_template_path", sa.Text(), nullable=True),
        sa.Column("output_images_path", sa.Text(), nullable=True),
        sa.Column("batch_job_id", sa.String(255), nullable=True),
        sa.Column("total_tokens_input", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_tokens_output", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_cost_usd", sa.Numeric(10, 6), server_default="0", nullable=False),
        sa.Column("error_code", sa.String(50), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("files_deleted", sa.Boolean(), server_default="false", nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_tasks_user_status", "tasks", ["user_id", "status"])
    op.create_index("idx_tasks_status", "tasks", ["status"])
    op.create_index("idx_tasks_expires", "tasks", ["expires_at", "files_deleted"])
    op.create_index("idx_tasks_created", "tasks", ["created_at"])
    op.create_index(
        "idx_tasks_batch", "tasks", ["batch_job_id"],
        postgresql_where=sa.text("batch_job_id IS NOT NULL"),
    )

    # --- task_products ---
    op.create_table(
        "task_products",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_index", sa.Integer(), nullable=False),
        sa.Column("status", _task_status, server_default="PENDING", nullable=False),
        sa.Column("input_description", sa.Text(), nullable=True),
        sa.Column("input_image_paths", postgresql.JSONB(), nullable=True),
        sa.Column("analysis_result", postgresql.JSONB(), nullable=True),
        sa.Column("listing_data", postgresql.JSONB(), nullable=True),
        sa.Column("listing_validation", postgresql.JSONB(), nullable=True),
        sa.Column("template_row", sa.Integer(), nullable=True),
        sa.Column("tokens_used", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cost_usd", sa.Numeric(10, 6), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_products_task", "task_products", ["task_id"])
    op.create_index("idx_products_status", "task_products", ["task_id", "status"])

    # --- generated_images ---
    op.create_table(
        "generated_images",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("product_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("slot", sa.Integer(), nullable=False),
        sa.Column("shot_type", sa.String(50), nullable=False),
        sa.Column("generation_method", _generation_method, nullable=False),
        sa.Column("file_path", sa.Text(), nullable=True),
        sa.Column("file_size_bytes", sa.Integer(), nullable=True),
        sa.Column("width", sa.Integer(), server_default="1024", nullable=False),
        sa.Column("height", sa.Integer(), server_default="1024", nullable=False),
        sa.Column("compliance", postgresql.JSONB(), nullable=True),
        sa.Column("consistency_score", sa.Numeric(3, 2), nullable=True),
        sa.Column("retries_used", sa.Integer(), server_default="0", nullable=False),
        sa.Column("needs_review", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("tokens_used", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cost_usd", sa.Numeric(10, 6), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["task_products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_images_task", "generated_images", ["task_id"])
    op.create_index("idx_images_product", "generated_images", ["product_id"])
    op.create_index(
        "idx_images_review", "generated_images", ["needs_review"],
        postgresql_where=sa.text("needs_review = TRUE"),
    )

    # --- usage_records ---
    op.create_table(
        "usage_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("month", sa.String(7), nullable=False),
        sa.Column("listings_generated", sa.Integer(), server_default="0", nullable=False),
        sa.Column("images_generated", sa.Integer(), server_default="0", nullable=False),
        sa.Column("ai_images_generated", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_tokens_input", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("total_tokens_output", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("total_cost_usd", sa.Numeric(10, 4), server_default="0", nullable=False),
        sa.Column("tier", sa.String(50), nullable=False),
        sa.Column("max_listings", sa.Integer(), nullable=False),
        sa.Column("max_images", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "month", name="uq_usage_user_month"),
    )
    op.create_index("idx_usage_user_month", "usage_records", ["user_id", "month"])

    # --- api_cost_log ---
    op.create_table(
        "api_cost_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("task_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("call_type", sa.String(50), nullable=False),
        sa.Column("mode", _api_call_mode, nullable=False),
        sa.Column("tokens_input", sa.Integer(), nullable=False),
        sa.Column("tokens_output", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Numeric(10, 6), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("NOW()"), nullable=False),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_cost_task", "api_cost_log", ["task_id"])
    op.create_index("idx_cost_created", "api_cost_log", ["created_at"])
    op.create_index("idx_cost_model", "api_cost_log", ["model", "created_at"])


def downgrade() -> None:
    op.drop_table("api_cost_log")
    op.drop_table("usage_records")
    op.drop_table("generated_images")
    op.drop_table("task_products")
    op.drop_table("tasks")

    op.execute("DROP TYPE IF EXISTS api_call_mode")
    op.execute("DROP TYPE IF EXISTS generation_method")
    op.execute("DROP TYPE IF EXISTS image_mode")
    op.execute("DROP TYPE IF EXISTS task_status")
    op.execute("DROP TYPE IF EXISTS task_type")
