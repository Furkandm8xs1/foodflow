"""Catalog application/domain coordinator (GRASP Controller)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from services.catalog.domain.errors import NotFoundError, ValidationError
from services.catalog.domain.models import MenuItem, Money, Restaurant, require_text
from services.catalog.domain.ports import Clock, RestaurantRepository


class CatalogService:
    """Coordinates Catalog use cases (F2–F4, F8, BR-10, live BR-17) over domain ports."""

    # GRASP Controller & SOLID DIP: depends only on RestaurantRepository and Clock Protocols.
    def __init__(self, repo: RestaurantRepository, clock: Clock) -> None:
        self._repo = repo
        self._clock = clock

    def current_time(self) -> datetime:
        return self._clock.now()

    def list_restaurants(
        self,
        cuisine: str | None = None,
        district: str | None = None,
    ) -> list[tuple[Restaurant, bool]]:
        now = self._clock.now()
        result: list[tuple[Restaurant, bool]] = []
        for restaurant in self._repo.list_all():
            if restaurant.matches_filter(cuisine, district):
                result.append((restaurant, restaurant.is_open_at(now)))
        return result

    def get_restaurant(self, restaurant_id: str) -> tuple[Restaurant, bool]:
        restaurant = self._require_restaurant(restaurant_id)
        return restaurant, restaurant.is_open_at(self._clock.now())

    def is_restaurant_open(
        self,
        restaurant_id: str,
        at: datetime | None = None,
    ) -> tuple[Restaurant, bool, datetime]:
        restaurant = self._require_restaurant(restaurant_id)
        moment = at if at is not None else self._clock.now()
        return restaurant, restaurant.is_open_at(moment), moment

    def get_item_with_restaurant(self, item_id: str) -> tuple[Restaurant, MenuItem, bool]:
        cleaned_id = require_text(item_id, "Menu item id").upper()
        found = self._repo.find_by_item_id(cleaned_id)
        if found is None:
            raise NotFoundError(f"Menu item '{cleaned_id}' was not found.", code="ITEM_NOT_FOUND")
        restaurant, item = found
        return restaurant, item, restaurant.is_open_at(self._clock.now())

    def authenticate_owner(self, restaurant_id: str, pin: str) -> Restaurant:
        restaurant = self._require_restaurant(restaurant_id)
        if pin is None or not str(pin).strip():
            raise ValidationError("Owner PIN is required.", code="INVALID_PIN")
        if not restaurant.verify_owner_pin(pin):
            raise ValidationError(
                f"Invalid owner PIN for restaurant '{restaurant.id}'.",
                code="INVALID_PIN",
            )
        return restaurant

    def add_menu_item(
        self,
        restaurant_id: str,
        name: str,
        category: str,
        price_value: Decimal | str,
    ) -> MenuItem:
        restaurant = self._require_restaurant(restaurant_id)
        price = Money.positive(price_value, "Price")
        created = restaurant.add_menu_item(name=name, category=category, price=price)
        self._repo.save_menu_item(restaurant.id, created)
        return created

    def update_menu_item(
        self,
        restaurant_id: str,
        item_id: str,
        price_value: Decimal | str | None,
        available: bool | None,
    ) -> MenuItem:
        restaurant = self._require_restaurant(restaurant_id)
        if price_value is None and available is None:
            raise ValidationError(
                "At least one of 'price' or 'available' must be provided.",
                code="EMPTY_MENU_UPDATE",
            )
        new_price = Money.positive(price_value, "Price") if price_value is not None else None
        updated = restaurant.update_menu_item(
            item_id=require_text(item_id, "Menu item id"),
            price=new_price,
            available=available,
        )
        self._repo.save_menu_item(restaurant.id, updated)
        return updated

    def _require_restaurant(self, restaurant_id: str) -> Restaurant:
        cleaned_id = require_text(restaurant_id, "Restaurant id").upper()
        restaurant = self._repo.find_by_id(cleaned_id)
        if restaurant is None:
            raise NotFoundError(
                f"Restaurant '{cleaned_id}' was not found.",
                code="RESTAURANT_NOT_FOUND",
            )
        return restaurant
