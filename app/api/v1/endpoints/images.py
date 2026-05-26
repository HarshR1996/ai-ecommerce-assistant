import asyncio
import io
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.repositories.task_repo import TaskProductRepository, TaskRepository
from app.db.session import get_db
from app.middleware.auth import CurrentUser
from app.models.enums import ImageMode, TaskStatus, TaskType
from app.models.generated_image import GeneratedImage
from app.models.task import Task
from app.models.task_product import TaskProduct
from app.services.gemini_client import get_client
from app.services.image_service import ImageService
from app.workers.batch_worker import submit_batch_job as _batch_task
from app.workers.image_worker import generate_images as _image_task

router = APIRouter(prefix="/images", tags=["Images"])

_FAST_SECS_PER_IMAGE = 15
_BUDGET_SECS_ESTIMATE = 3600


def _ext(upload: UploadFile) -> str:
    if upload.filename:
        s = Path(upload.filename).suffix.lower()
        if s in (".jpg", ".jpeg", ".png", ".webp"):
            return ".jpg" if s == ".jpeg" else s
    return ".jpg"


def _write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


@router.post("/generate", status_code=status.HTTP_202_ACCEPTED)
async def generate_images(
    current_user: CurrentUser,
    product_images: Annotated[list[UploadFile], File(description="Raw product photos (1-5)")],
    product_description: Annotated[str | None, Form(max_length=500)] = None,
    num_images: Annotated[int, Form()] = 4,
    mode: Annotated[Literal["fast", "budget"], Form()] = "fast",
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Upload raw product photos. AI generates Meesho-compliant images (1024×1024, white BG).
    fast = standard API (~50s, full price). budget = Batch API (30min–2hr, 50% cheaper).
    Returns a task_id for polling via GET /images/status/{task_id}.
    """
    if num_images not in (2, 4):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "VALIDATION_ERROR", "message": "num_images must be 2 or 4"},
        )
    if not product_images:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_FILE", "message": "At least one product image is required"},
        )
    if len(product_images) > 5:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_FILE", "message": "Maximum 5 reference images allowed"},
        )

    if mode == "budget" and not settings.gcs_batch_bucket:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "BUDGET_NOT_CONFIGURED", "message": "Budget mode is not available on this server"},
        )

    user_id: str = current_user["user_id"]
    task_id = uuid.uuid4()

    # Save reference images
    saved_paths: list[str] = []
    for idx, img in enumerate(product_images):
        img_rel = f"tasks/{task_id}/input/img_{idx}{_ext(img)}"
        img_data = await img.read()
        await asyncio.to_thread(_write_bytes, Path(settings.storage_path) / img_rel, img_data)
        saved_paths.append(img_rel)

    # Persist Task + single TaskProduct
    now = datetime.now(timezone.utc)
    product_id = uuid.uuid4()
    task_obj = Task(
        id=task_id,
        user_id=user_id,
        type=TaskType.IMAGE_GENERATION,
        image_mode=ImageMode.BUDGET if mode == "budget" else ImageMode.FAST,
        total_products=1,
    )
    db.add(task_obj)
    db.add(TaskProduct(
        id=product_id,
        task_id=task_id,
        product_index=0,
        input_description=product_description,
        input_image_paths={"paths": saved_paths},
    ))
    await db.commit()

    # Dispatch worker
    task_id_str = str(task_id)
    if mode == "budget":
        _batch_task.apply_async(args=[task_id_str, "image_pass1"], queue="batch_queue")
    else:
        _image_task.apply_async(args=[task_id_str], queue="image_queue")

    return {
        "task_id": task_id_str,
        "status": "PENDING",
        "type": "IMAGE_GENERATION",
        "created_at": now.isoformat(),
        "estimated_time_seconds": num_images * _FAST_SECS_PER_IMAGE if mode == "fast" else _BUDGET_SECS_ESTIMATE,
    }


@router.get("/status/{task_id}")
async def get_image_status(
    task_id: str,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Poll image generation progress. Returns per-image slot status."""
    repo = TaskRepository(db)
    task = await repo.get_by_id(task_id)
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "TASK_NOT_FOUND", "message": "Task not found"},
        )
    if task.user_id != current_user["user_id"] and current_user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN", "message": "Access denied"},
        )

    result = await db.execute(
        select(GeneratedImage)
        .where(GeneratedImage.task_id == task.id)
        .order_by(GeneratedImage.slot)
    )
    images = list(result.scalars().all())

    total_images = 4  # default slots per product
    completed_images = len(images)
    retries_used = sum(img.retries_used for img in images)

    response: dict = {
        "task_id": str(task.id),
        "status": task.status.value,
        "type": task.type.value,
        "mode": task.image_mode.value if task.image_mode else "fast",
        "progress": {
            "total_images": total_images,
            "completed_images": completed_images,
            "failed_images": 0,
            "retries_used": retries_used,
        },
        "created_at": task.created_at.isoformat() if task.created_at else None,
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
    }

    if task.status == TaskStatus.COMPLETED:
        expires_at = (
            (task.completed_at + timedelta(hours=24)).isoformat()
            if task.completed_at else None
        )
        response["result"] = {
            "download_url": f"/api/v1/images/download/{task.id}",
            "images": [
                {
                    "slot": img.slot,
                    "shot_type": img.shot_type,
                    "filename": Path(img.file_path).name if img.file_path else None,
                    "width": img.width,
                    "height": img.height,
                    "file_size_bytes": img.file_size_bytes,
                    "compliance": img.compliance,
                    "needs_review": img.needs_review,
                }
                for img in images
            ],
            "expires_at": expires_at,
        }
        response["metadata"] = {
            "tokens_used_input": task.total_tokens_input,
            "tokens_used_output": task.total_tokens_output,
            "cost_usd": float(task.total_cost_usd),
            "cost_inr": round(float(task.total_cost_usd) * 83.5, 2),
            "model_used": "gemini-2.5-flash-image",
        }

    elif task.status == TaskStatus.FAILED:
        response["error"] = {
            "code": task.error_code,
            "message": task.error_message,
        }

    return response


@router.get("/download/{task_id}")
async def download_images(
    task_id: str,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Download a ZIP of all generated images. Link expires 24 hours after completion."""
    repo = TaskRepository(db)
    task = await repo.get_by_id(task_id)

    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "TASK_NOT_FOUND", "message": "Task not found"},
        )
    if task.user_id != current_user["user_id"] and current_user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN", "message": "Access denied"},
        )
    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "NOT_READY", "message": f"Task is {task.status.value}, not COMPLETED"},
        )
    if task.files_deleted:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail={"code": "FILE_EXPIRED", "message": "Generated files have expired and been deleted"},
        )
    if task.completed_at and datetime.now(timezone.utc) > task.completed_at + timedelta(hours=24):
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail={"code": "FILE_EXPIRED", "message": "Download link has expired (24-hour limit)"},
        )

    result = await db.execute(
        select(GeneratedImage)
        .where(GeneratedImage.task_id == task.id)
        .order_by(GeneratedImage.slot)
    )
    images = list(result.scalars().all())

    if not images:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "FILE_NOT_FOUND", "message": "No generated images found for this task"},
        )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for img in images:
            if not img.file_path:
                continue
            img_path = Path(settings.storage_path) / img.file_path
            if img_path.exists():
                zf.write(img_path, arcname=img_path.name)
    buf.seek(0)

    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="product_images_{task_id}.zip"'},
    )


@router.post("/analyze")
async def analyze_image(
    current_user: CurrentUser,
    image: Annotated[UploadFile, File(description="Product image to analyze (JPG/PNG/WebP)")],
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Synchronous endpoint. Analyzes a single product image and returns
    attributes and Meesho compliance report.
    """
    user_id: str = current_user["user_id"]
    task_id = uuid.uuid4()
    product_id = uuid.uuid4()

    # Save image
    img_rel = f"tasks/{task_id}/input/img_0{_ext(image)}"
    img_data = await image.read()
    await asyncio.to_thread(_write_bytes, Path(settings.storage_path) / img_rel, img_data)

    # Create minimal Task + TaskProduct for tracking
    task_obj = Task(
        id=task_id,
        user_id=user_id,
        type=TaskType.IMAGE_ANALYSIS,
        total_products=1,
    )
    product_obj = TaskProduct(
        id=product_id,
        task_id=task_id,
        product_index=0,
        input_image_paths={"paths": [img_rel]},
    )
    db.add(task_obj)
    db.add(product_obj)
    await db.commit()

    # Run analysis inline (sync Gemini call in a thread)
    service = ImageService(get_client(), db)
    analysis, usage = await service.analyze(task_obj, product_obj)

    # Persist results
    task_repo = TaskRepository(db)
    product_repo = TaskProductRepository(db)
    await product_repo.set_completed(
        str(product_id),
        analysis_result=analysis,
        tokens_used=usage.tokens_input + usage.tokens_output + usage.tokens_thinking,
        cost_usd=usage.cost_usd,
    )
    await task_repo.set_completed(
        str(task_id),
        total_tokens_input=usage.tokens_input,
        total_tokens_output=usage.tokens_output + usage.tokens_thinking,
        total_cost_usd=usage.cost_usd,
    )

    return analysis
