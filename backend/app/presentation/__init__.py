"""HTTP presentation layer: FastAPI routers, DTOs, SSE and error mapping."""

from .api.chat_router import router as chat_router

__all__ = ["chat_router"]
