import asyncio
import logging
from pathlib import Path

from app.core.config import settings
from app.db.repositories.task_repo import TaskProductRepository, TaskRepository
from app.db.session import AsyncSessionLocal
from app.services.gemini_client import get_client
from app.services.listing_service import ListingService
from app.services.quality_gate import to_dict as quality_to_dict
from app.services.template_reader import load_template
from app.services.template_writer import write_template
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    bind=True,
    name="app.workers.listing_worker.generate_listing",
    max_retries=3,
    default_retry_delay=60,
)
def generate_listing(self, task_id: str) -> dict:
    """
    Synchronous Celery entry point — runs the async pipeline in a fresh event loop.
    Retries up to 3× with 60 s / 120 s / 180 s backoff on transient failures.
    """
    try:
        return asyncio.run(_run_listing_pipeline(task_id))
    except _RetryableError as exc:
        raise self.retry(exc=exc, countdown=60 * (self.request.retries + 1))


async def _run_listing_pipeline(task_id: str) -> dict:
    async with AsyncSessionLocal() as session:
        task_repo = TaskRepository(session)
        product_repo = TaskProductRepository(session)

        task = await task_repo.get_with_products(task_id)
        if task is None:
            logger.error("Task %s not found — dropping job", task_id)
            return {"task_id": task_id, "status": "not_found"}

        if not task.products:
            await task_repo.set_failed(task_id, "NO_PRODUCTS", "Task has no products")
            return {"task_id": task_id, "status": "failed"}

        if not task.input_template_path:
            await task_repo.set_failed(task_id, "NO_TEMPLATE", "input_template_path is not set")
            return {"task_id": task_id, "status": "failed"}

        await task_repo.set_processing(task_id)
        logger.info("Task %s → PROCESSING (%d products)", task_id, len(task.products))

        # Load template once — shared across all products in this task
        template_path = Path(settings.storage_path) / task.input_template_path
        template = await asyncio.to_thread(load_template, template_path)

        service = ListingService(get_client(), session)

        # Pass 1 + Pass 2 per product
        successful: list[tuple] = []  # (product, ProductResult)
        for product in task.products:
            pid = str(product.id)
            await product_repo.set_processing(pid)
            try:
                result = await service.generate_for_product(task, product, template)
                successful.append((product, result))
                logger.info(
                    "Product %s done — %d quality issues, cost $%.4f",
                    pid, len(result.quality_issues), result.total_cost_usd,
                )
            except Exception as exc:
                logger.exception("Product %s failed: %s", pid, exc)
                await product_repo.set_failed(pid, str(exc))

        if not successful:
            await task_repo.set_failed(task_id, "ALL_PRODUCTS_FAILED", "Every product errored")
            return {"task_id": task_id, "status": "failed"}

        # Batch post-processing: normalize casing, unique SKUs, group IDs, defaults
        products_list = [p for p, _ in successful]
        results_list = [r for _, r in successful]
        await service.post_process_batch(task, products_list, results_list, template)

        # Write completed template to output path
        output_rel = f"tasks/{task_id}/output.xlsx"
        output_path = Path(settings.storage_path) / output_rel
        await asyncio.to_thread(
            write_template,
            template_path,
            output_path,
            [r.listing_data for r in results_list],
            template.name_to_col,
        )

        # Persist final product results to DB
        tokens_in = tokens_out = 0
        cost = 0.0
        for product, result in successful:
            await product_repo.set_completed(
                str(product.id),
                listing_data=result.listing_data,
                analysis_result=result.analysis_result,
                listing_validation=quality_to_dict(result.quality_issues),
                tokens_used=result.total_tokens_input + result.total_tokens_output,
                cost_usd=result.total_cost_usd,
            )
            await task_repo.increment_completed_products(task_id)
            tokens_in += result.total_tokens_input
            tokens_out += result.total_tokens_output
            cost += result.total_cost_usd

        await task_repo.set_completed(
            task_id,
            total_tokens_input=tokens_in,
            total_tokens_output=tokens_out,
            total_cost_usd=cost,
            output_template_path=output_rel,
        )
        logger.info(
            "Task %s → COMPLETED (%d/%d products, cost $%.4f)",
            task_id, len(successful), len(task.products), cost,
        )
        return {
            "task_id": task_id,
            "status": "completed",
            "products_ok": len(successful),
            "products_total": len(task.products),
            "cost_usd": cost,
        }


class _RetryableError(Exception):
    """Raise inside the async pipeline to trigger a Celery retry."""
