import asyncio
import logging

from app.db.repositories.task_repo import TaskProductRepository, TaskRepository
from app.db.session import AsyncSessionLocal
from app.services.gemini_client import get_client
from app.services.image_service import ImageService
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
    """Run image analysis for all products in a task (extracts visual attributes from photos)."""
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

        service = ImageService(get_client(), session)
        cost = 0.0
        for product in task.products:
            product_id = str(product.id)
            await product_repo.set_processing(product_id)
            try:
                result = await service.generate(task, product)

                await product_repo.set_completed(
                    product_id,
                    analysis_result=result.analysis,
                    cost_usd=result.total_cost_usd,
                )
                await task_repo.increment_completed_products(task_id)
                cost += result.total_cost_usd
                logger.info(
                    "Product %s done — %d images, cost $%.4f",
                    product_id, len(result.slots), result.total_cost_usd,
                )
            except Exception as exc:
                logger.exception("Image generation failed for product %s: %s", product_id, exc)
                await product_repo.set_failed(product_id, str(exc))

        await task_repo.set_completed(task_id, total_cost_usd=cost)
        logger.info("Task %s → image COMPLETED (cost $%.4f)", task_id, cost)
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

        service = ImageService(get_client(), session)
        tokens_in = tokens_out = 0
        cost = 0.0
        for product in task.products:
            product_id = str(product.id)
            await product_repo.set_processing(product_id)
            try:
                analysis, usage = await service.analyze(task, product)

                await product_repo.set_completed(
                    product_id,
                    analysis_result=analysis,
                    tokens_used=usage.tokens_input + usage.tokens_output + usage.tokens_thinking,
                    cost_usd=usage.cost_usd,
                )
                await task_repo.increment_completed_products(task_id)
                tokens_in += usage.tokens_input
                tokens_out += usage.tokens_output + usage.tokens_thinking
                cost += usage.cost_usd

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


class _RetryableError(Exception):
    pass
