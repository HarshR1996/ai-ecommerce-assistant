from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse

from app.middleware.auth import CurrentUser

router = APIRouter(prefix="/listing", tags=["Listing"])


@router.post("/generate", status_code=status.HTTP_202_ACCEPTED)
async def generate_listing(
    current_user: CurrentUser,
    template: Annotated[UploadFile, File(description="Meesho Excel template (.xlsx)")],
    product_images: Annotated[list[UploadFile] | None, File()] = None,
    product_descriptions: Annotated[list[str] | None, Form()] = None,
) -> dict:
    """
    Upload a Meesho Excel template and product inputs.
    Returns a task_id for polling via GET /listing/status/{task_id}.
    """
    if not product_images and not product_descriptions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_FILE",
                "message": "At least one product image or description is required",
            },
        )
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="Not implemented yet")


@router.get("/status/{task_id}")
async def get_listing_status(task_id: str, current_user: CurrentUser) -> dict:
    """Poll task progress. Returns status, progress, result (when complete), or error."""
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="Not implemented yet")


@router.get("/download/{task_id}")
async def download_listing(task_id: str, current_user: CurrentUser) -> FileResponse:
    """Download the filled Meesho Excel file. Link expires 24 hours after task completion."""
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="Not implemented yet")
