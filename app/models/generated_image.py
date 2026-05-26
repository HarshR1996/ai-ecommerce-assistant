import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, Integer, Numeric, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.models.base import Base
from app.models.enums import GenerationMethod


class GeneratedImage(Base):
    __tablename__ = "generated_images"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("task_products.id", ondelete="CASCADE"), nullable=False
    )
    slot: Mapped[int] = mapped_column(Integer, nullable=False)
    shot_type: Mapped[str] = mapped_column(String(50), nullable=False)
    generation_method: Mapped[GenerationMethod] = mapped_column(Enum(GenerationMethod, name="generation_method", create_type=False, values_callable=lambda e: [x.value for x in e]), nullable=False)

    file_path: Mapped[str | None] = mapped_column(Text)
    file_size_bytes: Mapped[int | None] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1024")
    height: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1024")

    compliance: Mapped[dict | None] = mapped_column(JSONB)
    consistency_score: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    retries_used: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    needs_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )

    tokens_used: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), nullable=False, server_default="0"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    task: Mapped["Task"] = relationship(back_populates="images")
    product: Mapped["TaskProduct"] = relationship(back_populates="images")

    __table_args__ = (
        Index("idx_images_task", "task_id"),
        Index("idx_images_product", "product_id"),
        Index(
            "idx_images_review",
            "needs_review",
            postgresql_where=text("needs_review = TRUE"),
        ),
    )
