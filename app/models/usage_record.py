import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, Index, Integer, Numeric, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.models.base import Base


class UsageRecord(Base):
    __tablename__ = "usage_records"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    month: Mapped[str] = mapped_column(String(7), nullable=False)  # YYYY-MM

    listings_generated: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    images_generated: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    ai_images_generated: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    total_tokens_input: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    total_tokens_output: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    total_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, server_default="0"
    )

    tier: Mapped[str] = mapped_column(String(50), nullable=False)
    max_listings: Mapped[int] = mapped_column(Integer, nullable=False)
    max_images: Mapped[int] = mapped_column(Integer, nullable=False)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        UniqueConstraint("user_id", "month", name="uq_usage_user_month"),
        Index("idx_usage_user_month", "user_id", "month"),
    )
