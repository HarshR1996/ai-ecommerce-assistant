from fastapi import APIRouter

from app.api.v1.endpoints import health, images, listing, usage

api_router = APIRouter()

# Health check is unauthenticated — registered without prefix so it sits at /api/v1/health
api_router.include_router(health.router)

api_router.include_router(listing.router)
api_router.include_router(images.router)
api_router.include_router(usage.router)
