from kombu import Queue

from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "ai_ecommerce",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "app.workers.listing_worker",
        "app.workers.image_worker",
        "app.workers.batch_worker",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    # Re-queue the task if the worker crashes mid-execution
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # Result TTL — 24h is enough to serve the download endpoint
    result_expires=86400,
    task_queues=(
        Queue("listing_queue"),
        Queue("image_queue"),
        Queue("batch_queue"),
    ),
    task_default_queue="listing_queue",
    task_routes={
        "app.workers.listing_worker.*": {"queue": "listing_queue"},
        "app.workers.image_worker.*": {"queue": "image_queue"},
        "app.workers.batch_worker.*": {"queue": "batch_queue"},
    },
)
