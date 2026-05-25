import shutil
import time
from datetime import datetime, timezone

import redis.asyncio as aioredis
from fastapi import APIRouter, Request

from app.core.config import settings

router = APIRouter()

# Set at app startup via lifespan
_startup_time: float = time.monotonic()


def record_startup() -> None:
    global _startup_time
    _startup_time = time.monotonic()


@router.get("/health", tags=["System"])
async def health_check(request: Request) -> dict:
    """
    Service health check. No authentication required.
    Checks Redis connectivity, Vertex AI config, disk usage, and queue depth.
    """
    redis_status = "disconnected"
    try:
        client = aioredis.from_url(settings.redis_url, socket_connect_timeout=2)
        await client.ping()
        await client.aclose()
        redis_status = "connected"
    except Exception:
        pass

    vertex_status = "reachable" if settings.google_cloud_project else "unreachable"

    disk_percent = 0.0
    try:
        usage = shutil.disk_usage(settings.storage_path if settings.storage_path else "/")
        disk_percent = round(usage.used / usage.total * 100, 1)
    except Exception:
        pass

    pending_tasks = 0
    try:
        client = aioredis.from_url(settings.redis_url, socket_connect_timeout=2)
        lengths = await client.mget(
            *[f"_kombu.binding.{q}" for q in ("listing_queue", "image_queue", "batch_queue")]
        )
        # Celery queues are Redis lists; use llen for accurate count
        for queue in ("listing_queue", "image_queue", "batch_queue"):
            n = await client.llen(queue)
            pending_tasks += n or 0
        await client.aclose()
    except Exception:
        pass

    uptime = int(time.monotonic() - _startup_time)

    overall = "healthy"
    if redis_status == "disconnected":
        overall = "degraded"

    return {
        "status": overall,
        "version": "1.0.0",
        "uptime_seconds": uptime,
        "services": {
            "redis": redis_status,
            "vertex_ai": vertex_status,
            "disk_usage_percent": disk_percent,
        },
        "queue": {
            "pending_tasks": pending_tasks,
            "active_workers": 0,
        },
    }
