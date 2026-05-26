from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.endpoints.health import record_startup
from app.api.v1.router import api_router
from app.core.errors import register_error_handlers


@asynccontextmanager
async def lifespan(app: FastAPI):
    record_startup()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="AI E-Commerce Assistant API",
        description=(
            "AI-powered product listing and image generation for Meesho marketplace. "
            "V1 — Meesho only."
        ),
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_error_handlers(app)
    app.include_router(api_router, prefix="/api/v1")

    return app


app = create_app()
