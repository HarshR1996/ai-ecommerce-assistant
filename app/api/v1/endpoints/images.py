from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse

from app.middleware.auth import CurrentUser

router = APIRouter(prefix="/images", tags=["Images"])


@router.post("/generate", status_code=status.HTTP_202_ACCEPTED)
async def generate_images(
    current_user: CurrentUser,
    product_images: Annotated[list[UploadFile], File(description="Raw product photos (1-5)")],
    product_description: Annotated[str | None, Form(max_length=500)] = None,
    num_images: Annotated[Literal[2, 4], Form()] = 4,
    mode: Annotated[Literal["fast", "budget"], Form()] = "fast",
) -> dict:
    """
    Upload raw product photos. AI generates Meesho-compliant images (1024×1024, white BG).
    fast = standard API (~50s, full price). budget = Batch API (30min–2hr, 50% cheaper).
    Returns a task_id for polling via GET /images/status/{task_id}.
    """
    if not product_images:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_FILE", "message": "At least one product image is required"},
        )
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="Not implemented yet")


@router.get("/status/{task_id}")
async def get_image_status(task_id: str, current_user: CurrentUser) -> dict:
    """Poll image generation progress. Returns per-image slot status."""
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="Not implemented yet")


@router.get("/download/{task_id}")
async def download_images(task_id: str, current_user: CurrentUser) -> FileResponse:
    """Download a ZIP of all generated images. Link expires 24 hours after completion."""
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="Not implemented yet")


@router.post("/analyze")
async def analyze_image(
    current_user: CurrentUser,
    image: Annotated[UploadFile, File(description="Product image to analyze (JPG/PNG/WebP)")],
) -> dict:
    """
    Synchronous endpoint. Analyzes a single product image and returns
    attributes and Meesho compliance report.
    """
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="Not implemented yet")
