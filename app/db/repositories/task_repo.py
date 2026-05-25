from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.enums import TaskStatus
from app.models.task import Task
from app.models.task_product import TaskProduct


class TaskRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, task_id: str | UUID) -> Task | None:
        result = await self.session.execute(
            select(Task).where(Task.id == task_id)
        )
        return result.scalar_one_or_none()

    async def get_with_products(self, task_id: str | UUID) -> Task | None:
        result = await self.session.execute(
            select(Task)
            .options(selectinload(Task.products))
            .where(Task.id == task_id)
        )
        return result.scalar_one_or_none()

    async def set_processing(self, task_id: str | UUID) -> None:
        await self.session.execute(
            update(Task)
            .where(Task.id == task_id, Task.status == TaskStatus.PENDING)
            .values(
                status=TaskStatus.PROCESSING,
                started_at=datetime.now(timezone.utc),
            )
        )
        await self.session.commit()

    async def set_completed(
        self,
        task_id: str | UUID,
        *,
        total_tokens_input: int = 0,
        total_tokens_output: int = 0,
        total_cost_usd: float = 0.0,
        output_template_path: str | None = None,
    ) -> None:
        values: dict = {
            "status": TaskStatus.COMPLETED,
            "completed_at": datetime.now(timezone.utc),
            "total_tokens_input": total_tokens_input,
            "total_tokens_output": total_tokens_output,
            "total_cost_usd": total_cost_usd,
        }
        if output_template_path is not None:
            values["output_template_path"] = output_template_path
        await self.session.execute(update(Task).where(Task.id == task_id).values(**values))
        await self.session.commit()

    async def set_failed(
        self,
        task_id: str | UUID,
        error_code: str,
        error_message: str,
    ) -> None:
        await self.session.execute(
            update(Task)
            .where(Task.id == task_id)
            .values(
                status=TaskStatus.FAILED,
                completed_at=datetime.now(timezone.utc),
                error_code=error_code,
                error_message=error_message,
            )
        )
        await self.session.commit()

    async def increment_completed_products(self, task_id: str | UUID) -> None:
        """Atomic counter bump — called after each product finishes."""
        task = await self.get_by_id(task_id)
        if task is not None:
            await self.session.execute(
                update(Task)
                .where(Task.id == task_id)
                .values(completed_products=task.completed_products + 1)
            )
            await self.session.commit()

    async def set_batch_job_id(self, task_id: str | UUID, batch_job_id: str) -> None:
        await self.session.execute(
            update(Task)
            .where(Task.id == task_id)
            .values(batch_job_id=batch_job_id)
        )
        await self.session.commit()


class TaskProductRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_products(self, task_id: str | UUID) -> list[TaskProduct]:
        result = await self.session.execute(
            select(TaskProduct)
            .where(TaskProduct.task_id == task_id)
            .order_by(TaskProduct.product_index)
        )
        return list(result.scalars().all())

    async def set_processing(self, product_id: str | UUID) -> None:
        await self.session.execute(
            update(TaskProduct)
            .where(TaskProduct.id == product_id, TaskProduct.status == TaskStatus.PENDING)
            .values(status=TaskStatus.PROCESSING)
        )
        await self.session.commit()

    async def set_completed(
        self,
        product_id: str | UUID,
        *,
        listing_data: dict | None = None,
        analysis_result: dict | None = None,
        listing_validation: dict | None = None,
        tokens_used: int = 0,
        cost_usd: float = 0.0,
    ) -> None:
        values: dict = {
            "status": TaskStatus.COMPLETED,
            "completed_at": datetime.now(timezone.utc),
            "tokens_used": tokens_used,
            "cost_usd": cost_usd,
        }
        if listing_data is not None:
            values["listing_data"] = listing_data
        if analysis_result is not None:
            values["analysis_result"] = analysis_result
        if listing_validation is not None:
            values["listing_validation"] = listing_validation
        await self.session.execute(
            update(TaskProduct).where(TaskProduct.id == product_id).values(**values)
        )
        await self.session.commit()

    async def set_failed(self, product_id: str | UUID, error_message: str) -> None:
        await self.session.execute(
            update(TaskProduct)
            .where(TaskProduct.id == product_id)
            .values(status=TaskStatus.FAILED)
        )
        await self.session.commit()
