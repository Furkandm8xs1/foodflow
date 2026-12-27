"""Catalog domain models: Money, DayOfWeek, OpeningHours, MenuItem, and Restaurant."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from enum import StrEnum

from services.catalog.domain.errors import NotFoundError, ValidationError

_TWO_PLACES = Decimal("0.01")
_TURKISH_ASCII_MAP = str.maketrans(
    {
        "ç": "c",
        "Ç": "c",
        "ğ": "g",
        "Ğ": "g",
        "ı": "i",
        "I": "i",
        "İ": "i",
        "ö": "o",
        "Ö": "o",
        "ş": "s",
        "Ş": "s",
        "ü": "u",
        "Ü": "u",
    }
)


def require_text(value: str | None, field_name: str) -> str:
    if value is None or not str(value).strip():
        raise ValidationError(f"{field_name} must not be blank.", code="BLANK_FIELD")
    return str(value).strip()


def normalize_key(value: str) -> str:
    return value.strip().translate(_TURKISH_ASCII_MAP).lower()


class DayOfWeek(StrEnum):
    """Days of the week matching restaurants.json keys."""

    MONDAY = "MONDAY"
    TUESDAY = "TUESDAY"
    WEDNESDAY = "WEDNESDAY"
    THURSDAY = "THURSDAY"
    FRIDAY = "FRIDAY"
    SATURDAY = "SATURDAY"
    SUNDAY = "SUNDAY"

    @staticmethod
    def from_datetime(moment: datetime) -> DayOfWeek:
        ordered = list(DayOfWeek)
        return ordered[moment.weekday()]

    def previous_day(self) -> DayOfWeek:
        ordered = list(DayOfWeek)
        idx = ordered.index(self)
        return ordered[(idx - 1) % 7]


@dataclass(frozen=True)
class Money:
    """Immutable 2-decimal monetary value in TL."""

    amount: Decimal

    def __post_init__(self) -> None:
        if not isinstance(self.amount, Decimal) or not self.amount.is_finite():
            raise ValidationError("Money amount must be a finite Decimal.", code="INVALID_MONEY")
        quantized = self.amount.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
        object.__setattr__(self, "amount", quantized)

    @staticmethod
    def of(value: Decimal | str | int | float) -> Money:
        if isinstance(value, bool) or value is None:
            raise ValidationError("Monetary amount is required.", code="INVALID_MONEY")
        try:
            raw = value if isinstance(value, Decimal) else Decimal(str(value).strip())
        except (InvalidOperation, ValueError) as exc:
            raise ValidationError(f"Invalid monetary amount '{value}'.", code="INVALID_MONEY") from exc
        if not raw.is_finite():
            raise ValidationError(f"Invalid monetary amount '{value}'.", code="INVALID_MONEY")
        return Money(raw)

    @staticmethod
    def positive(value: Decimal | str | int | float, field_name: str = "Price") -> Money:
        money = Money.of(value)
        if money.amount <= Decimal("0.00"):
            raise ValidationError(f"{field_name} must be greater than 0.00 TL.", code="INVALID_PRICE")
        return money

    @staticmethod
    def non_negative(value: Decimal | str | int | float, field_name: str = "Amount") -> Money:
        money = Money.of(value)
        if money.amount < Decimal("0.00"):
            raise ValidationError(f"{field_name} must not be negative.", code="INVALID_MONEY")
        return money

    def format_decimal(self) -> str:
        return f"{self.amount:.2f}"


@dataclass(frozen=True)
class OpeningHours:
    """Daily operating interval supporting overnight shifts past midnight (BR-10)."""

    # GRASP Information Expert & SOLID SRP: owns open/close times and overnight interval logic.
    day_of_week: DayOfWeek
    open_time: time
    close_time: time

    def __post_init__(self) -> None:
        if self.open_time == self.close_time:
            raise ValidationError(
                "Open time and close time must not be identical.",
                code="INVALID_OPENING_HOURS",
            )

    @staticmethod
    def parse(day_name: str, interval: str) -> OpeningHours:
        cleaned_day = require_text(day_name, "Day of week").upper()
        try:
            day = DayOfWeek(cleaned_day)
        except ValueError as exc:
            raise ValidationError(f"Unknown day of week '{day_name}'.", code="INVALID_DAY") from exc

        cleaned_interval = require_text(interval, "Opening hours interval")
        parts = cleaned_interval.split("-")
        if len(parts) != 2:
            raise ValidationError(
                f"Invalid opening hours format '{interval}' (expected HH:MM-HH:MM).",
                code="INVALID_OPENING_HOURS",
            )
        start = _parse_hhmm(parts[0].strip(), interval)
        end = _parse_hhmm(parts[1].strip(), interval)
        return OpeningHours(day_of_week=day, open_time=start, close_time=end)

    @property
    def is_overnight(self) -> bool:
        return self.close_time < self.open_time

    def is_open_on_same_day(self, query_time: time) -> bool:
        if self.is_overnight:
            return query_time >= self.open_time
        return self.open_time <= query_time <= self.close_time

    def is_open_carry_over_next_day(self, query_time: time) -> bool:
        return self.is_overnight and query_time <= self.close_time

    def format_interval(self) -> str:
        return f"{self.open_time.strftime('%H:%M')}-{self.close_time.strftime('%H:%M')}"


def _parse_hhmm(raw: str, full_interval: str) -> time:
    pieces = raw.split(":")
    if len(pieces) != 2 or len(pieces[0]) != 2 or len(pieces[1]) != 2:
        raise ValidationError(
            f"Invalid time in opening hours '{full_interval}'.",
            code="INVALID_OPENING_HOURS",
        )
    if not (pieces[0].isdigit() and pieces[1].isdigit()):
        raise ValidationError(
            f"Invalid time in opening hours '{full_interval}'.",
            code="INVALID_OPENING_HOURS",
        )
    try:
        return time(int(pieces[0]), int(pieces[1]))
    except ValueError as exc:
        raise ValidationError(
            f"Invalid time in opening hours '{full_interval}'.",
            code="INVALID_OPENING_HOURS",
        ) from exc


class MenuItem:
    """Menu item owning its positive unit price and live availability flag (F8, BR-1, BR-17)."""

    # GRASP Information Expert: guards strictly positive price and live availability state.
    def __init__(
        self,
        item_id: str,
        name: str,
        category: str,
        price: Money,
        available: bool = True,
    ) -> None:
        self._id = require_text(item_id, "Menu item id").upper()
        self._name = require_text(name, "Menu item name")
        self._category = require_text(category, "Menu item category")
        if price.amount <= Decimal("0.00"):
            raise ValidationError("Price must be greater than 0.00 TL.", code="INVALID_PRICE")
        self._price = price
        self._available = bool(available)

    @property
    def id(self) -> str:
        return self._id

    @property
    def name(self) -> str:
        return self._name

    @property
    def category(self) -> str:
        return self._category

    @property
    def price(self) -> Money:
        return self._price

    @property
    def available(self) -> bool:
        return self._available

    def change_price(self, new_price: Money) -> None:
        if new_price.amount <= Decimal("0.00"):
            raise ValidationError("Price must be greater than 0.00 TL.", code="INVALID_PRICE")
        self._price = new_price

    def set_available(self, available: bool) -> None:
        self._available = bool(available)


class Restaurant:
    """Restaurant aggregate owning opening hours, minimum basket, owner PIN, and live menu."""

    # GRASP Information Expert & Creator; SOLID SRP: owns BR-10 schedule, PIN, and MenuItem creation.
    def __init__(
        self,
        restaurant_id: str,
        name: str,
        cuisine: str,
        district: str,
        minimum_basket: Money,
        owner_pin: str,
        opening_hours: dict[DayOfWeek, OpeningHours],
        menu: list[MenuItem],
    ) -> None:
        self._id = require_text(restaurant_id, "Restaurant id").upper()
        self._name = require_text(name, "Restaurant name")
        self._cuisine = require_text(cuisine, "Cuisine")
        self._district = require_text(district, "District")
        if minimum_basket.amount < Decimal("0.00"):
            raise ValidationError("Minimum basket must not be negative.", code="INVALID_MINIMUM_BASKET")
        self._minimum_basket = minimum_basket
        self._owner_pin = require_text(owner_pin, "Owner PIN")
        self._opening_hours = dict(opening_hours)

        copied_menu: list[MenuItem] = []
        seen_ids: set[str] = set()
        for item in menu:
            key = item.id.upper()
            if key in seen_ids:
                raise ValidationError(f"Duplicate menu item id '{item.id}'.", code="DUPLICATE_ITEM_ID")
            seen_ids.add(key)
            copied_menu.append(item)
        self._menu = copied_menu

    @property
    def id(self) -> str:
        return self._id

    @property
    def name(self) -> str:
        return self._name

    @property
    def cuisine(self) -> str:
        return self._cuisine

    @property
    def district(self) -> str:
        return self._district

    @property
    def minimum_basket(self) -> Money:
        return self._minimum_basket

    @property
    def owner_pin(self) -> str:
        return self._owner_pin

    @property
    def opening_hours(self) -> dict[DayOfWeek, OpeningHours]:
        return dict(self._opening_hours)

    @property
    def menu(self) -> list[MenuItem]:
        return list(self._menu)

    def verify_owner_pin(self, pin: str) -> bool:
        if pin is None:
            return False
        return self._owner_pin == pin.strip()

    def is_open_at(self, moment: datetime) -> bool:
        today = DayOfWeek.from_datetime(moment)
        query_time = moment.time().replace(second=0, microsecond=0)

        today_hours = self._opening_hours.get(today)
        if today_hours is not None and today_hours.is_open_on_same_day(query_time):
            return True

        yesterday_hours = self._opening_hours.get(today.previous_day())
        return yesterday_hours is not None and yesterday_hours.is_open_carry_over_next_day(query_time)

    def matches_filter(self, cuisine: str | None, district: str | None) -> bool:
        if cuisine is not None and cuisine.strip():
            if normalize_key(self._cuisine) != normalize_key(cuisine):
                return False
        if district is not None and district.strip():
            if normalize_key(self._district) != normalize_key(district):
                return False
        return True

    def find_item(self, item_id: str) -> MenuItem | None:
        if item_id is None or not item_id.strip():
            return None
        wanted = item_id.strip().upper()
        for item in self._menu:
            if item.id.upper() == wanted:
                return item
        return None

    def add_menu_item(self, name: str, category: str, price: Money) -> MenuItem:
        # GRASP Creator: Restaurant aggregates MenuItems and allocates the next sequential ID.
        next_number = len(self._menu) + 1
        candidate_id = f"{self._id}-{next_number:02d}"
        while self.find_item(candidate_id) is not None:
            next_number += 1
            candidate_id = f"{self._id}-{next_number:02d}"

        created = MenuItem(
            item_id=candidate_id,
            name=name,
            category=category,
            price=price,
            available=True,
        )
        self._menu.append(created)
        return created

    def update_menu_item(
        self,
        item_id: str,
        price: Money | None,
        available: bool | None,
    ) -> MenuItem:
        if price is None and available is None:
            raise ValidationError(
                "At least one of 'price' or 'available' must be provided.",
                code="EMPTY_MENU_UPDATE",
            )
        item = self.find_item(item_id)
        if item is None:
            raise NotFoundError(
                f"Menu item '{item_id}' was not found on restaurant '{self._id}'.",
                code="ITEM_NOT_FOUND",
            )
        if price is not None:
            item.change_price(price)
        if available is not None:
            item.set_available(available)
        return item
