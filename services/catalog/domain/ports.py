"""Domain-owned Protocol interfaces for Catalog (SOLID DIP & ISP)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from services.catalog.domain.models import MenuItem, Restaurant


class Clock(Protocol):
    """Time source injected into domain logic so tests never read system time."""

    def now(self) -> datetime: ...


class RestaurantRepository(Protocol):
    """Persistence contract owned by the Catalog domain tier (SOLID DIP)."""

    def list_all(self) -> list[Restaurant]: ...
    def find_by_id(self, restaurant_id: str) -> Restaurant | None: ...
    def find_by_item_id(self, item_id: str) -> tuple[Restaurant, MenuItem] | None: ...
    def save_menu_item(self, restaurant_id: str, item: MenuItem) -> None: ...
