"""Hand-written sqlite3 Data Access Layer for Catalog (no ORM)."""

from services.catalog.dal.database import CatalogDatabase, DataAccessError
from services.catalog.dal.repository import SqliteRestaurantRepository

__all__ = [
    "CatalogDatabase",
    "DataAccessError",
    "SqliteRestaurantRepository",
]
