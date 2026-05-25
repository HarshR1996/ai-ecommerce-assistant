import asyncio
import logging
from pathlib import Path

from app.core.config import settings
from app.db.repositories.task_repo import TaskProductRepository, TaskRepository
from app.db.session import AsyncSessionLocal
from app.services.batch_service import BatchService
from app.services.gemini_client import get_client
from app.services.template_reader import load_template
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

# 5-minute poll interval — batch jobs take minutes to hours, no need to hammer the API
_POLL_RETRY_DELAY = 300


@celery_app.task(
    bind=True,
    name="app.workers.batch_worker.submit_batch_job",
    max_retries=3,
    default_retry_delay=60,
)
def submit_batch_job(self, task_id: str, job_type: str = "listing") -> dict:
    """
    Submit a Gemini Batch API job (budget mode).

    job_type: "listing" | "image_pass1" | "image_pass2"
      listing     — single-pass listing generation for all products
      image_pass1 — slot 1 (anchor) for every product; runs analysis first
      image_pass2 — slots 2–4 for every product, conditioned on slot 1 result
    """
    try:
        return asyncio.run(_submit_batch(task_id, job_type))
    except _RetryableError as exc:
        raise self.retry(exc=exc, countdown=60 * (self.request.retries + 1))


@celery_app.task(
    bind=True,
    name="app.workers.batch_worker.poll_batch_job",
    max_retries=200,        # up to ~16h at 5-min intervals
    default_retry_delay=_POLL_RETRY_DELAY,
)
def poll_batch_job(self, task_id: str, job_type: str = "listing") -> dict:
    """
    Poll the Gemini Batch API until the job completes, then process results.
    Scheduled by submit_batch_job; retries itself until the job finishes or errors.
    """
    try:
        return asyncio.run(_poll_batch(task_id, job_type))
    except _StillRunning as exc:
        raise self.retry(exc=exc, countdown=_POLL_RETRY_DELAY)
    except _RetryableError as exc:
        raise self.retry(exc=exc, countdown=60 * (self.request.retries + 1))


async def _submit_batch(task_id: str, job_type: str) -> dict:
    async with AsyncSessionLocal() as session:
        task_repo = TaskRepository(session)
        task = await task_repo.get_with_products(task_id)
        if task is None:
            logger.error("Task %s not found — dropping batch submit", task_id)
            return {"task_id": task_id, "status": "not_found"}

        service = BatchService(get_client(), session)

        if job_type == "listing":
            if not task.input_template_path:
                await task_repo.set_failed(task_id, "NO_TEMPLATE", "input_template_path not set")
                return {"task_id": task_id, "status": "failed"}
            template_path = Path(settings.storage_path) / task.input_template_path
            template = await asyncio.to_thread(load_template, template_path)
            batch_job_id = await service.submit_listing_batch(task, template)

        elif job_type == "image_pass1":
            batch_job_id = await service.submit_image_pass1(task)

        elif job_type == "image_pass2":
            batch_job_id = await service.submit_image_pass2(task)

        else:
            await task_repo.set_failed(
                task_id, "UNKNOWN_JOB_TYPE", f"Unknown job_type: {job_type!r}"
            )
            return {"task_id": task_id, "status": "failed"}

        await task_repo.set_batch_job_id(task_id, batch_job_id)
        logger.info(
            "Task %s batch job submitted: %s (type=%s)", task_id, batch_job_id, job_type
        )

        poll_batch_job.apply_async(
            args=[task_id, job_type],
            countdown=_POLL_RETRY_DELAY,
            queue="batch_queue",
        )
        return {"task_id": task_id, "batch_job_id": batch_job_id, "status": "submitted"}


async def _poll_batch(task_id: str, job_type: str) -> dict:
    async with AsyncSessionLocal() as session:
        task_repo = TaskRepository(session)
        task = await task_repo.get_with_products(task_id)
        if task is None:
            logger.error("Task %s not found during poll", task_id)
            return {"task_id": task_id, "status": "not_found"}

        batch_job_id = task.batch_job_id
        if not batch_job_id:
            await task_repo.set_failed(task_id, "BATCH_NO_JOB_ID", "No batch_job_id on task")
            return {"task_id": task_id, "status": "failed"}

        service = BatchService(get_client(), session)
        poll_result = await service.check_status(batch_job_id)

        if poll_result["status"] == "running":
            logger.info("Task %s batch job %s still running", task_id, batch_job_id)
            raise _StillRunning("batch job in progress")

        if poll_result["status"] == "failed":
            await task_repo.set_failed(
                task_id, "BATCH_JOB_FAILED", poll_result.get("error", "")
            )
            return {"task_id": task_id, "status": "failed"}

        # Job completed — process results
        if job_type == "listing":
            template_path = Path(settings.storage_path) / task.input_template_path
            template = await asyncio.to_thread(load_template, template_path)
            await service.process_listing_results(task, template)
            logger.info("Task %s listing batch COMPLETED", task_id)
            return {"task_id": task_id, "status": "completed", "job_type": job_type}

        if job_type == "image_pass1":
            await service.process_image_pass1(task)
            logger.info("Task %s image pass1 done — submitting pass2", task_id)
            # Chain: submit pass2 immediately (no delay — pass1 results are already saved)
            submit_batch_job.apply_async(
                args=[task_id, "image_pass2"],
                queue="batch_queue",
            )
            return {"task_id": task_id, "status": "pass1_complete", "job_type": job_type}

        if job_type == "image_pass2":
            await service.process_image_pass2(task)
            product_repo = TaskProductRepository(session)
            products = await product_repo.get_products(task_id)
            for product in products:
                await task_repo.increment_completed_products(task_id)
            await task_repo.set_completed(task_id)
            logger.info("Task %s image batch COMPLETED (pass1 + pass2)", task_id)
            return {"task_id": task_id, "status": "completed", "job_type": job_type}

        logger.error("Unknown job_type %r in poll for task %s", job_type, task_id)
        return {"task_id": task_id, "status": "unknown_job_type"}


class _StillRunning(Exception):
    """Raised by the poll task to reschedule itself via Celery retry."""


class _RetryableError(Exception):
    pass
