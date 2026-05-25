from fastapi import APIRouter, HTTPException, status

from app.middleware.auth import CurrentUser

router = APIRouter(prefix="/usage", tags=["System"])


@router.get("/{user_id}")
async def get_usage(
    user_id: str,
    current_user: CurrentUser,
    month: str | None = None,
) -> dict:
    """
    Returns current month's usage stats: listings/images generated,
    tokens consumed, costs, and remaining quota based on subscription tier.
    month param format: YYYY-MM (defaults to current month).
    """
    if current_user.get("user_id") != user_id and current_user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot access another user's usage stats",
        )
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="Not implemented yet")
