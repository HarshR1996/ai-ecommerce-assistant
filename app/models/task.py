import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Enum, Index, Integer, Numeric, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.models.base import Base
from app.models.enums import ImageMode, TaskStatus, TaskType


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[TaskType] = mapped_column(Enum(TaskType, name="task_type", create_type=False, values_callable=lambda e: [x.value for x in e]), nullable=False)
    status: Mapped[TaskStatus] = mapped_column(Enum(TaskStatus, name="task_status", create_type=False, values_callable=lambda e: [x.value for x in e]), nullable=False, server_default="PENDING")
    image_mode: Mapped[ImageMode | None] = mapped_column(Enum(ImageMode, name="image_mode", create_type=False, values_callable=lambda e: [x.value for x in e]), nullable=True)
    platform: Mapped[str] = mapped_column(String(50), nullable=False, server_default="meesho")
    category: Mapped[str | None] = mapped_column(String(255))

    total_products: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    completed_products: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    input_template_path: Mapped[str | None] = mapped_column(Text)
    output_template_path: Mapped[str | None] = mapped_column(Text)
    output_images_path: Mapped[str | None] = mapped_column(Text)

    batch_job_id: Mapped[str | None] = mapped_column(String(255))

    total_tokens_input: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    total_tokens_output: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    total_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), nullable=False, server_default="0"
    )

    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    files_deleted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )

    products: Mapped[list["TaskProduct"]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )
    images: Mapped[list["GeneratedImage"]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )
    cost_logs: Mapped[list["ApiCostLog"]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("idx_tasks_user_status", "user_id", "status"),
        Index("idx_tasks_status", "status"),
        Index("idx_tasks_expires", "expires_at", "files_deleted"),
        Index("idx_tasks_created", "created_at"),
        Index(
            "idx_tasks_batch",
            "batch_job_id",
            postgresql_where=text("batch_job_id IS NOT NULL"),
        ),
    )
