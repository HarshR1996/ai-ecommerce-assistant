import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, Numeric, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.models.base import Base
from app.models.enums import TaskStatus


class TaskProduct(Base):
    __tablename__ = "task_products"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False
    )
    product_index: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[TaskStatus] = mapped_column(Enum(TaskStatus, name="task_status", create_type=False, values_callable=lambda e: [x.value for x in e]), nullable=False, server_default="PENDING")

    input_description: Mapped[str | None] = mapped_column(Text)
    input_image_paths: Mapped[dict | None] = mapped_column(JSONB)

    analysis_result: Mapped[dict | None] = mapped_column(JSONB)
    listing_data: Mapped[dict | None] = mapped_column(JSONB)
    listing_validation: Mapped[dict | None] = mapped_column(JSONB)

    template_row: Mapped[int | None] = mapped_column(Integer)

    tokens_used: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), nullable=False, server_default="0"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    task: Mapped["Task"] = relationship(back_populates="products")
    images: Mapped[list["GeneratedImage"]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("idx_products_task", "task_id"),
        Index("idx_products_status", "task_id", "status"),
    )
