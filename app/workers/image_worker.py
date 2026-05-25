import asyncio
import logging

from app.db.repositories.task_repo import TaskProductRepository, TaskRepository
from app.db.session import AsyncSessionLocal
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    bind=True,
    name="app.workers.image_worker.generate_images",
    max_retries=3,
    default_retry_delay=60,
)
def generate_images(self, task_id: str) -> dict:
    """Generate product images for all products in a task (fast mode)."""
    try:
        return asyncio.run(_run_image_pipeline(task_id))
    except _RetryableError as exc:
        raise self.retry(exc=exc, countdown=60 * (self.request.retries + 1))


@celery_app.task(
    bind=True,
    name="app.workers.image_worker.analyze_image",
    max_retries=2,
    default_retry_delay=30,
)
def analyze_image(self, task_id: str) -> dict:
    """Run image analysis for all products in a task (extracts attributes from photos)."""
    try:
        return asyncio.run(_run_analysis_pipeline(task_id))
    except _RetryableError as exc:
        raise self.retry(exc=exc, countdown=30 * (self.request.retries + 1))


async def _run_image_pipeline(task_id: str) -> dict:
    async with AsyncSessionLocal() as session:
        task_repo = TaskRepository(session)
        product_repo = TaskProductRepository(session)

        task = await task_repo.get_with_products(task_id)
        if task is None:
            logger.error("Task %s not found — dropping job", task_id)
            return {"task_id": task_id, "status": "not_found"}

        await task_repo.set_processing(task_id)
        logger.info("Task %s → image PROCESSING (%d products)", task_id, len(task.products))

        cost = 0.0
        for product in task.products:
            product_id = str(product.id)
            await product_repo.set_processing(product_id)
            try:
                # TODO Task 5: replace stub with image_service.generate(product, task)
                # Chaining rule: slot 1 generated first, slots 2–4 conditioned on slot 1 result
                result = _stub_image_generate(product)

                await product_repo.set_completed(product_id, cost_usd=result["cost_usd"])
                await task_repo.increment_completed_products(task_id)
                cost += result["cost_usd"]

            except Exception as exc:
                logger.exception("Image generation failed for product %s: %s", product_id, exc)
                await product_repo.set_failed(product_id, str(exc))

        await task_repo.set_completed(task_id, total_cost_usd=cost)
        logger.info("Task %s → image COMPLETED", task_id)
        return {"task_id": task_id, "status": "completed", "cost_usd": cost}


async def _run_analysis_pipeline(task_id: str) -> dict:
    async with AsyncSessionLocal() as session:
        task_repo = TaskRepository(session)
        product_repo = TaskProductRepository(session)

        task = await task_repo.get_with_products(task_id)
        if task is None:
            logger.error("Task %s not found — dropping job", task_id)
            return {"task_id": task_id, "status": "not_found"}

        await task_repo.set_processing(task_id)

        tokens_in = tokens_out = 0
        cost = 0.0
        for product in task.products:
            product_id = str(product.id)
            await product_repo.set_processing(product_id)
            try:
                # TODO Task 5: replace stub with image_service.analyze(product, task)
                result = _stub_image_analyze(product)

                await product_repo.set_completed(
                    product_id,
                    analysis_result=result["analysis_result"],
                    tokens_used=result["tokens_used"],
                    cost_usd=result["cost_usd"],
                )
                await task_repo.increment_completed_products(task_id)
                tokens_in += result.get("tokens_input", 0)
                tokens_out += result.get("tokens_output", 0)
                cost += result["cost_usd"]

            except Exception as exc:
                logger.exception("Image analysis failed for product %s: %s", product_id, exc)
                await product_repo.set_failed(product_id, str(exc))

        await task_repo.set_completed(
            task_id,
            total_tokens_input=tokens_in,
            total_tokens_output=tokens_out,
            total_cost_usd=cost,
        )
        return {"task_id": task_id, "status": "completed"}


def _stub_image_generate(product) -> dict:
    return {"cost_usd": 0.0}


def _stub_image_analyze(product) -> dict:
    return {
        "analysis_result": {},
        "tokens_input": 0,
        "tokens_output": 0,
        "tokens_used": 0,
        "cost_usd": 0.0,
    }


class _RetryableError(Exception):
    pass
