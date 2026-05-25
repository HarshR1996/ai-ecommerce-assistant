import asyncio
import logging

from app.db.repositories.task_repo import TaskProductRepository, TaskRepository
from app.db.session import AsyncSessionLocal
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

# How long to wait between poll attempts when the batch job is still running (seconds)
_POLL_RETRY_DELAY = 300  # 5 minutes — batch jobs take ~24h, no need to hammer the API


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
      - listing   — full listing generation for all products
      - image_pass1 — slot 1 image for every product (generates the anchor image)
      - image_pass2 — slots 2–4 conditioned on each product's slot 1 result
    """
    try:
        return asyncio.run(_submit_batch(task_id, job_type))
    except _RetryableError as exc:
        raise self.retry(exc=exc, countdown=60 * (self.request.retries + 1))


@celery_app.task(
    bind=True,
    name="app.workers.batch_worker.poll_batch_job",
    max_retries=200,          # up to ~16h of polling at 5-min intervals
    default_retry_delay=_POLL_RETRY_DELAY,
)
def poll_batch_job(self, task_id: str, job_type: str = "listing") -> dict:
    """
    Poll the Gemini Batch API until the job completes, then process results.
    Scheduled by submit_batch_job; retries itself until the job finishes or errors.
    """
    try:
        return asyncio.run(_poll_batch(self, task_id, job_type))
    except _StillRunning as exc:
        raise self.retry(exc=exc, countdown=_POLL_RETRY_DELAY)
    except _RetryableError as exc:
        raise self.retry(exc=exc, countdown=60 * (self.request.retries + 1))


async def _submit_batch(task_id: str, job_type: str) -> dict:
    async with AsyncSessionLocal() as session:
        task_repo = TaskRepository(session)
        product_repo = TaskProductRepository(session)

        task = await task_repo.get_with_products(task_id)
        if task is None:
            logger.error("Task %s not found — dropping batch submit", task_id)
            return {"task_id": task_id, "status": "not_found"}

        # TODO Task 6: call batch_service.build_batch_request(task, products, job_type)
        #              and submit via Gemini Batch API; store returned batch_job_id
        batch_job_id = _stub_submit_batch(task, job_type)
        await task_repo.set_batch_job_id(task_id, batch_job_id)

        logger.info("Task %s batch job submitted: %s (type=%s)", task_id, batch_job_id, job_type)

        # Schedule the first poll
        poll_batch_job.apply_async(
            args=[task_id, job_type],
            countdown=_POLL_RETRY_DELAY,
            queue="batch_queue",
        )
        return {"task_id": task_id, "batch_job_id": batch_job_id, "status": "submitted"}


async def _poll_batch(self_task, task_id: str, job_type: str) -> dict:
    async with AsyncSessionLocal() as session:
        task_repo = TaskRepository(session)
        product_repo = TaskProductRepository(session)

        task = await task_repo.get_by_id(task_id)
        if task is None:
            logger.error("Task %s not found during poll", task_id)
            return {"task_id": task_id, "status": "not_found"}

        batch_job_id = task.batch_job_id
        if not batch_job_id:
            logger.error("Task %s has no batch_job_id — cannot poll", task_id)
            await task_repo.set_failed(task_id, "BATCH_NO_JOB_ID", "No batch_job_id on task")
            return {"task_id": task_id, "status": "failed"}

        # TODO Task 6: call batch_service.check_status(batch_job_id)
        #              returns "running" | "completed" | "failed"
        poll_result = _stub_poll_batch(batch_job_id)

        if poll_result["status"] == "running":
            logger.info("Task %s batch job %s still running", task_id, batch_job_id)
            raise _StillRunning("batch job in progress")

        if poll_result["status"] == "failed":
            await task_repo.set_failed(task_id, "BATCH_JOB_FAILED", poll_result.get("error", ""))
            return {"task_id": task_id, "status": "failed"}

        # status == "completed" — process results
        # TODO Task 6: call batch_service.process_results(task, products, poll_result, job_type)
        products = await product_repo.get_products(task_id)
        for product in products:
            await product_repo.set_completed(str(product.id))
            await task_repo.increment_completed_products(task_id)

        await task_repo.set_completed(task_id)
        logger.info("Task %s batch job %s completed", task_id, batch_job_id)
        return {"task_id": task_id, "status": "completed"}


def _stub_submit_batch(task, job_type: str) -> str:
    """Returns a fake batch job ID until Task 6 wires the real Gemini Batch API."""
    return f"stub-batch-{task.id}-{job_type}"


def _stub_poll_batch(batch_job_id: str) -> dict:
    """Always returns 'running' until Task 6 implements real polling."""
    return {"status": "running"}


class _StillRunning(Exception):
    """Raised by the poll task to reschedule itself via Celery retry."""


class _RetryableError(Exception):
    pass
