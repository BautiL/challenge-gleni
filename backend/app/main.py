"""FastAPI application entrypoint."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.database import database_engine
from app.presentation.api.chat_router import router as chat_router
from app.presentation.errors import register_exception_handlers


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Release pooled connections when the application shuts down."""
    yield
    await database_engine.dispose()


def create_app() -> FastAPI:
    """Build the application with routers, middleware and error handlers."""
    application = FastAPI(
        title="Pet Adoption Chatbot API",
        version="1.0.0",
        lifespan=lifespan,
    )
    if settings.cors_allow_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_allow_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    register_exception_handlers(application)
    application.include_router(chat_router)

    @application.get("/health", tags=["health"], summary="Liveness probe")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return application


app = create_app()
