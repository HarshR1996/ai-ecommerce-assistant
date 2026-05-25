from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.middleware.auth import CurrentUser
from app.models.usage_record import UsageRecord

router = APIRouter(prefix="/usage", tags=["System"])

_TIER_LIMITS: dict[str, dict[str, int]] = {
    "free":    {"max_listings": 5,   "max_images": 20},
    "starter": {"max_listings": 50,  "max_images": 200},
    "growth":  {"max_listings": 150, "max_images": 600},
    "pro":     {"max_listings": 500, "max_images": 2000},
}

_USD_TO_INR = 83.5


@router.get("/{user_id}")
async def get_usage(
    user_id: str,
    current_user: CurrentUser,
    month: str | None = None,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Returns current month's usage stats: listings/images generated,
    tokens consumed, costs, and remaining quota based on subscription tier.
    month param format: YYYY-MM (defaults to current month).
    """
    if current_user.get("user_id") != user_id and current_user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN", "message": "Cannot access another user's usage stats"},
        )

    if month is None:
        month = datetime.now(timezone.utc).strftime("%Y-%m")

    result = await db.execute(
        select(UsageRecord).where(
            UsageRecord.user_id == user_id,
            UsageRecord.month == month,
        )
    )
    record = result.scalar_one_or_none()

    tier = current_user.get("tier", "free")
    defaults = _TIER_LIMITS.get(tier, _TIER_LIMITS["free"])

    if record is None:
        return {
            "user_id": user_id,
            "month": month,
            "listings_generated": 0,
            "images_generated": 0,
            "total_tokens_input": 0,
            "total_tokens_output": 0,
            "total_cost_usd": 0.0,
            "total_cost_inr": 0.0,
            "tier": tier,
            "limits": {
                "max_listings_per_month": defaults["max_listings"],
                "max_images_per_month": defaults["max_images"],
                "listings_remaining": defaults["max_listings"],
                "images_remaining": defaults["max_images"],
            },
        }

    max_listings = record.max_listings or defaults["max_listings"]
    max_images = record.max_images or defaults["max_images"]
    cost_usd = float(record.total_cost_usd)

    return {
        "user_id": record.user_id,
        "month": record.month,
        "listings_generated": record.listings_generated,
        "images_generated": record.images_generated,
        "total_tokens_input": record.total_tokens_input,
        "total_tokens_output": record.total_tokens_output,
        "total_cost_usd": cost_usd,
        "total_cost_inr": round(cost_usd * _USD_TO_INR, 2),
        "tier": record.tier,
        "limits": {
            "max_listings_per_month": max_listings,
            "max_images_per_month": max_images,
            "listings_remaining": max(0, max_listings - record.listings_generated),
            "images_remaining": max(0, max_images - record.images_generated),
        },
    }
