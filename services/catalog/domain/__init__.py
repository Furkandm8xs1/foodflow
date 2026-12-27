"""Catalog pure domain tier (zero FastAPI, Pydantic, sqlite3, or httpx imports)."""

from services.catalog.domain.errors import (
    ConflictError,
    DomainError,
    NotFoundError,
    ValidationError,
)
from services.catalog.domain.models import (
    DayOfWeek,
    MenuItem,
    Money,
    OpeningHours,
    Restaurant,
)
from services.catalog.domain.ports import Clock, RestaurantRepository
from services.catalog.domain.service import CatalogService

__all__ = [
    "CatalogService",
    "Clock",
    "ConflictError",
    "DayOfWeek",
    "DomainError",
    "MenuItem",
    "Money",
    "NotFoundError",
    "OpeningHours",
    "Restaurant",
    "RestaurantRepository",
    "ValidationError",
]
