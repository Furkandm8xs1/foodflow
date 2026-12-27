"""Thin FastAPI transport tier for the Catalog microservice (Port 8001)."""

from services.catalog.api.routes import (
    CatalogRouter,
    ErrorMapper,
    create_catalog_router,
    register_exception_handlers,
)

__all__ = [
    "CatalogRouter",
    "ErrorMapper",
    "create_catalog_router",
    "register_exception_handlers",
]
