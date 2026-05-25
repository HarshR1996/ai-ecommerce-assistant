import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.repositories.task_repo import TaskRepository
from app.db.session import get_db
from app.middleware.auth import CurrentUser
from app.models.enums import TaskStatus, TaskType
from app.models.task import Task
from app.models.task_product import TaskProduct
from app.services.template_reader import load_template
from app.workers.batch_worker import submit_batch_job as _batch_task
from app.workers.listing_worker import generate_listing as _listing_task

router = APIRouter(prefix="/listing", tags=["Listing"])

_FAST_SECS_PER_PRODUCT = 12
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
async def generate_listing(
    current_user: CurrentUser,
    template: Annotated[UploadFile, File(description="Meesho Excel template (.xlsx)")],
    product_images: Annotated[list[UploadFile] | None, File()] = None,
    product_descriptions: Annotated[list[str] | None, Form()] = None,
    mode: Annotated[Literal["fast", "budget"], Form()] = "fast",
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Upload a Meesho Excel template and product inputs.
    Returns a task_id for polling via GET /listing/status/{task_id}.
    """
    if not product_images and not product_descriptions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_FILE", "message": "At least one product image or description is required"},
        )

    if mode == "budget" and not settings.gcs_batch_bucket:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "BUDGET_NOT_CONFIGURED", "message": "Budget mode is not available on this server"},
        )

    if template.filename and not template.filename.lower().endswith((".xlsx", ".xls")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_FILE", "message": "Template must be an Excel file (.xlsx)"},
        )

    user_id: str = current_user["user_id"]
    task_id = uuid.uuid4()

    num_products = max(
        len(product_images) if product_images else 0,
        len(product_descriptions) if product_descriptions else 0,
        1,
    )

    # Save template
    template_rel = f"tasks/{task_id}/input.xlsx"
    template_path = Path(settings.storage_path) / template_rel
    template_data = await template.read()
    await asyncio.to_thread(_write_bytes, template_path, template_data)

    # Validate it's a real Meesho template
    try:
        await asyncio.to_thread(load_template, template_path)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_FILE", "message": f"Not a valid Meesho template: {exc}"},
        )

    # Save product images
    image_paths_per_product: list[list[str]] = [[] for _ in range(num_products)]
    if product_images:
        for idx, img in enumerate(product_images):
            if idx >= num_products:
                break
            img_rel = f"tasks/{task_id}/products/{idx}/img_0{_ext(img)}"
            img_data = await img.read()
            await asyncio.to_thread(_write_bytes, Path(settings.storage_path) / img_rel, img_data)
            image_paths_per_product[idx].append(img_rel)

    # Persist Task
    now = datetime.now(timezone.utc)
    task_obj = Task(
        id=task_id,
        user_id=user_id,
        type=TaskType.LISTING,
        total_products=num_products,
        input_template_path=template_rel,
    )
    db.add(task_obj)

    # Persist TaskProducts
    for i in range(num_products):
        desc = product_descriptions[i] if product_descriptions and i < len(product_descriptions) else None
        paths = image_paths_per_product[i]
        db.add(TaskProduct(
            id=uuid.uuid4(),
            task_id=task_id,
            product_index=i,
            input_description=desc,
            input_image_paths={"paths": paths} if paths else None,
        ))

    await db.commit()

    # Dispatch worker
    task_id_str = str(task_id)
    if mode == "budget":
        _batch_task.apply_async(args=[task_id_str, "listing"], queue="batch_queue")
    else:
        _listing_task.apply_async(args=[task_id_str], queue="listing_queue")

    return {
        "task_id": task_id_str,
        "status": "PENDING",
        "type": "LISTING",
        "created_at": now.isoformat(),
        "estimated_time_seconds": num_products * _FAST_SECS_PER_PRODUCT if mode == "fast" else _BUDGET_SECS_ESTIMATE,
    }


@router.get("/status/{task_id}")
async def get_listing_status(
    task_id: str,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Poll task progress. Returns status, progress, result (when complete), or error."""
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

    response: dict = {
        "task_id": str(task.id),
        "status": task.status.value,
        "type": task.type.value,
        "progress": {
            "total_products": task.total_products,
            "completed_products": task.completed_products,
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
            "download_url": f"/api/v1/listing/download/{task.id}",
            "products_filled": task.completed_products,
            "expires_at": expires_at,
        }
        response["metadata"] = {
            "tokens_used_input": task.total_tokens_input,
            "tokens_used_output": task.total_tokens_output,
            "cost_usd": float(task.total_cost_usd),
            "cost_inr": round(float(task.total_cost_usd) * 83.5, 2),
            "model_used": "gemini-2.5-flash",
        }

    elif task.status == TaskStatus.FAILED:
        response["error"] = {
            "code": task.error_code,
            "message": task.error_message,
        }

    return response


@router.get("/download/{task_id}")
async def download_listing(
    task_id: str,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    """Download the filled Meesho Excel file. Link expires 24 hours after task completion."""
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
            detail={"code": "FILE_EXPIRED", "message": "Generated file has expired and been deleted"},
        )
    if task.completed_at and datetime.now(timezone.utc) > task.completed_at + timedelta(hours=24):
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail={"code": "FILE_EXPIRED", "message": "Download link has expired (24-hour limit)"},
        )

    if not task.output_template_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "FILE_NOT_FOUND", "message": "Output file path not recorded"},
        )

    file_path = Path(settings.storage_path) / task.output_template_path
    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail={"code": "FILE_EXPIRED", "message": "Output file not found on disk"},
        )

    return FileResponse(
        path=str(file_path),
        filename=f"meesho_listing_{task_id}.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
