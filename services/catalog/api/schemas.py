"""Pydantic request and response DTOs for the Catalog FastAPI tier (API-only)."""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from services.catalog.domain.models import DayOfWeek, MenuItem, Restaurant


class _ApiModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class ErrorResponse(_ApiModel):
    detail: str
    code: str


class HealthResponse(_ApiModel):
    status: str
    service: str
    time: str


class MenuItemResponse(_ApiModel):
    id: str
    name: str
    category: str
    price: str
    available: bool

    @classmethod
    def from_domain(cls, item: MenuItem) -> MenuItemResponse:
        return cls(
            id=item.id,
            name=item.name,
            category=item.category,
            price=item.price.format_decimal(),
            available=item.available,
        )


class RestaurantSummaryResponse(_ApiModel):
    id: str
    name: str
    cuisine: str
    district: str
    minimum_basket: str = Field(serialization_alias="minimumBasket")
    open: bool

    @classmethod
    def from_domain(cls, restaurant: Restaurant, is_open: bool) -> RestaurantSummaryResponse:
        return cls(
            id=restaurant.id,
            name=restaurant.name,
            cuisine=restaurant.cuisine,
            district=restaurant.district,
            minimum_basket=restaurant.minimum_basket.format_decimal(),
            open=is_open,
        )


class RestaurantDetailResponse(_ApiModel):
    id: str
    name: str
    cuisine: str
    district: str
    minimum_basket: str = Field(serialization_alias="minimumBasket")
    open: bool
    opening_hours: dict[str, str] = Field(serialization_alias="openingHours")

    @classmethod
    def from_domain(cls, restaurant: Restaurant, is_open: bool) -> RestaurantDetailResponse:
        hours_map: dict[str, str] = {}
        hours_by_day = restaurant.opening_hours
        for day in DayOfWeek:
            if day in hours_by_day:
                hours_map[day.value] = hours_by_day[day].format_interval()
        return cls(
            id=restaurant.id,
            name=restaurant.name,
            cuisine=restaurant.cuisine,
            district=restaurant.district,
            minimum_basket=restaurant.minimum_basket.format_decimal(),
            open=is_open,
            opening_hours=hours_map,
        )


class RestaurantMenuResponse(_ApiModel):
    restaurant_id: str = Field(serialization_alias="restaurantId")
    restaurant_name: str = Field(serialization_alias="restaurantName")
    district: str
    minimum_basket: str = Field(serialization_alias="minimumBasket")
    open: bool
    items: list[MenuItemResponse]

    @classmethod
    def from_domain(cls, restaurant: Restaurant, is_open: bool) -> RestaurantMenuResponse:
        return cls(
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            district=restaurant.district,
            minimum_basket=restaurant.minimum_basket.format_decimal(),
            open=is_open,
            items=[MenuItemResponse.from_domain(item) for item in restaurant.menu],
        )


class RestaurantOpenResponse(_ApiModel):
    restaurant_id: str = Field(serialization_alias="restaurantId")
    open: bool
    at: str


class ItemWithRestaurantResponse(_ApiModel):
    restaurant_id: str = Field(serialization_alias="restaurantId")
    restaurant_name: str = Field(serialization_alias="restaurantName")
    restaurant_district: str = Field(serialization_alias="restaurantDistrict")
    minimum_basket: str = Field(serialization_alias="minimumBasket")
    open: bool
    item: MenuItemResponse

    @classmethod
    def from_domain(
        cls,
        restaurant: Restaurant,
        item: MenuItem,
        is_open: bool,
    ) -> ItemWithRestaurantResponse:
        return cls(
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            restaurant_district=restaurant.district,
            minimum_basket=restaurant.minimum_basket.format_decimal(),
            open=is_open,
            item=MenuItemResponse.from_domain(item),
        )


class OwnerLoginRequest(_ApiModel):
    restaurant_id: str = Field(alias="restaurantId")
    pin: str


class OwnerLoginResponse(_ApiModel):
    restaurant_id: str = Field(serialization_alias="restaurantId")
    name: str


class CreateMenuItemRequest(_ApiModel):
    name: str
    category: str
    price: Decimal | str | int | float


class UpdateMenuItemRequest(_ApiModel):
    price: Decimal | str | int | float | None = None
    available: StrictBool | None = None
