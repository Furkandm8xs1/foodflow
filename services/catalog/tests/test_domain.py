"""Unit tests for Catalog domain models and CatalogService with FixedClock and fake repository."""

from __future__ import annotations

from datetime import datetime, time
from decimal import Decimal

import pytest

from services.catalog.domain.errors import NotFoundError, ValidationError
from services.catalog.domain.models import (
    DayOfWeek,
    MenuItem,
    Money,
    OpeningHours,
    Restaurant,
)
from services.catalog.domain.service import CatalogService


class _FixedClock:
    def __init__(self, moment: datetime) -> None:
        self._moment = moment

    def now(self) -> datetime:
        return self._moment


class _FakeRestaurantRepository:
    def __init__(self, restaurants: list[Restaurant]) -> None:
        self._by_id: dict[str, Restaurant] = {r.id: r for r in restaurants}
        self.saved_items: list[tuple[str, str]] = []

    def list_all(self) -> list[Restaurant]:
        return list(self._by_id.values())

    def find_by_id(self, restaurant_id: str) -> Restaurant | None:
        return self._by_id.get(restaurant_id.strip().upper())

    def find_by_item_id(self, item_id: str) -> tuple[Restaurant, MenuItem] | None:
        wanted = item_id.strip().upper()
        for restaurant in self._by_id.values():
            item = restaurant.find_item(wanted)
            if item is not None:
                return restaurant, item
        return None

    def save_menu_item(self, restaurant_id: str, item: MenuItem) -> None:
        self.saved_items.append((restaurant_id, item.id))


def _sample_restaurants() -> list[Restaurant]:
    r01 = Restaurant(
        restaurant_id="R01",
        name="Kebapçı Mehmet",
        cuisine="Turkish",
        district="Kadıköy",
        minimum_basket=Money.of("150.00"),
        owner_pin="1120",
        opening_hours={
            DayOfWeek.FRIDAY: OpeningHours.parse("FRIDAY", "10:00-23:30"),
            DayOfWeek.SATURDAY: OpeningHours.parse("SATURDAY", "10:00-23:30"),
        },
        menu=[
            MenuItem("R01-01", "Lahmacun", "Main", Money.of("140.00"), True),
            MenuItem("R01-04", "Künefe", "Dessert", Money.of("110.00"), True),
        ],
    )
    r03 = Restaurant(
        restaurant_id="R03",
        name="Burger Atölyesi",
        cuisine="American",
        district="Kadıköy",
        minimum_basket=Money.of("180.00"),
        owner_pin="5560",
        opening_hours={
            DayOfWeek.FRIDAY: OpeningHours.parse("FRIDAY", "11:00-02:00"),
            DayOfWeek.SUNDAY: OpeningHours.parse("SUNDAY", "12:00-22:00"),
        },
        menu=[
            MenuItem("R03-01", "Klasik Burger", "Main", Money.of("190.00"), True),
        ],
    )
    r04 = Restaurant(
        restaurant_id="R04",
        name="Sushi İstanbul",
        cuisine="Japanese",
        district="Şişli",
        minimum_basket=Money.of("300.00"),
        owner_pin="4480",
        opening_hours={
            DayOfWeek.TUESDAY: OpeningHours.parse("TUESDAY", "12:00-22:00"),
        },
        menu=[
            MenuItem("R04-01", "Salmon Roll", "Main", Money.of("260.00"), True),
        ],
    )
    return [r01, r03, r04]


def test_money_quantizes_to_two_decimals_and_rejects_invalid_prices() -> None:
    assert Money.positive("149.995").format_decimal() == "150.00"
    assert Money.non_negative(0).format_decimal() == "0.00"

    with pytest.raises(ValidationError):
        Money.positive("0.00")
    with pytest.raises(ValidationError):
        Money.positive("-10.00")
    with pytest.raises(ValidationError):
        Money.of(True)
    with pytest.raises(ValidationError):
        Money.of("not-a-number")


def test_opening_hours_same_day_boundaries() -> None:
    hours = OpeningHours.parse("FRIDAY", "10:00-23:30")
    assert not hours.is_overnight
    assert not hours.is_open_on_same_day(time(9, 59))
    assert hours.is_open_on_same_day(time(10, 0))
    assert hours.is_open_on_same_day(time(23, 30))
    assert not hours.is_open_on_same_day(time(23, 31))
    assert not hours.is_open_carry_over_next_day(time(1, 0))


def test_opening_hours_overnight_shift_and_invalid_formats() -> None:
    overnight = OpeningHours.parse("FRIDAY", "11:00-02:00")
    assert overnight.is_overnight
    assert not overnight.is_open_on_same_day(time(10, 59))
    assert overnight.is_open_on_same_day(time(23, 45))
    assert overnight.is_open_carry_over_next_day(time(1, 30))
    assert overnight.is_open_carry_over_next_day(time(2, 0))
    assert not overnight.is_open_carry_over_next_day(time(2, 1))

    with pytest.raises(ValidationError):
        OpeningHours.parse("FRIDAY", "10:00-10:00")
    with pytest.raises(ValidationError):
        OpeningHours.parse("FRIDAY", "25:00-26:00")
    with pytest.raises(ValidationError):
        OpeningHours.parse("FUNDAY", "10:00-22:00")


def test_restaurant_overnight_carry_over_and_missing_day_closed() -> None:
    _, r03, r04 = _sample_restaurants()

    # Friday 21:30 -> open; Saturday 01:30 -> open via Friday overnight carry-over (BR-10)
    assert r03.is_open_at(datetime(2026, 11, 20, 21, 30))
    assert r03.is_open_at(datetime(2026, 11, 21, 1, 30))
    assert not r03.is_open_at(datetime(2026, 11, 21, 2, 15))

    # Monday 01:30 -> Sunday was 12:00-22:00 (not overnight), Monday missing -> closed
    assert not r03.is_open_at(datetime(2026, 11, 23, 1, 30))
    assert not r04.is_open_at(datetime(2026, 11, 23, 13, 0))
    assert r04.is_open_at(datetime(2026, 11, 24, 13, 0))


def test_restaurant_filter_ignores_case_and_turkish_diacritics() -> None:
    r01, _, r04 = _sample_restaurants()
    assert r01.matches_filter(cuisine="turkish", district="kadikoy")
    assert r04.matches_filter(cuisine="JAPANESE", district="sisli")
    assert not r01.matches_filter(cuisine="Italian", district="Kadıköy")


def test_add_menu_item_generates_sequential_id_and_preserves_state_on_error() -> None:
    r01, _, _ = _sample_restaurants()
    initial_count = len(r01.menu)

    with pytest.raises(ValidationError):
        r01.add_menu_item("", "Dessert", Money.of("130.00"))
    assert len(r01.menu) == initial_count

    added = r01.add_menu_item("Baklava", "Dessert", Money.of("130.00"))
    assert added.id == "R01-03"
    assert added.available is True
    assert len(r01.menu) == initial_count + 1


def test_update_menu_item_enforces_positive_price_and_keeps_old_state_on_refusal() -> None:
    r01, _, _ = _sample_restaurants()

    with pytest.raises(ValidationError):
        r01.update_menu_item("R01-01", price=None, available=None)

    with pytest.raises(NotFoundError):
        r01.update_menu_item("R01-99", price=Money.of("160.00"), available=None)

    updated = r01.update_menu_item("R01-01", price=Money.of("150.00"), available=False)
    assert updated.price.format_decimal() == "150.00"
    assert updated.available is False


def test_catalog_service_coordinates_use_cases_without_saving_on_refusal() -> None:
    repo = _FakeRestaurantRepository(_sample_restaurants())
    clock = _FixedClock(datetime(2026, 11, 20, 21, 30))  # Friday 21:30
    service = CatalogService(repo=repo, clock=clock)

    kadikoy_list = service.list_restaurants(district="kadikoy")
    assert [r.id for r, _ in kadikoy_list] == ["R01", "R03"]
    assert all(is_open for _, is_open in kadikoy_list)

    owner_rest = service.authenticate_owner("r01", "1120")
    assert owner_rest.id == "R01"

    with pytest.raises(ValidationError):
        service.authenticate_owner("R01", "9999")

    with pytest.raises(ValidationError):
        service.update_menu_item("R01", "R01-01", price_value="-5.00", available=False)
    assert repo.saved_items == []
    assert repo.find_by_item_id("R01-01")[1].price.format_decimal() == "140.00"

    item = service.update_menu_item("R01", "R01-01", price_value="150.00", available=None)
    assert item.price.format_decimal() == "150.00"
    assert repo.saved_items == [("R01", "R01-01")]


def test_day_of_week_previous_day_wraps_monday_to_sunday() -> None:
    assert DayOfWeek.MONDAY.previous_day() == DayOfWeek.SUNDAY
    assert DayOfWeek.SATURDAY.previous_day() == DayOfWeek.FRIDAY
    assert DayOfWeek.from_datetime(datetime(2026, 11, 20, 21, 30)) == DayOfWeek.FRIDAY


def test_restaurant_rejects_negative_minimum_basket_and_duplicate_item_ids() -> None:
    with pytest.raises(ValidationError):
        Restaurant(
            restaurant_id="R10",
            name="Bad Min",
            cuisine="Turkish",
            district="Kadıköy",
            minimum_basket=Money.of("-1.00"),
            owner_pin="1234",
            opening_hours={},
            menu=[],
        )

    dup_a = MenuItem("R10-01", "Item A", "Main", Money.of("50.00"))
    dup_b = MenuItem("r10-01", "Item B", "Main", Money.of("60.00"))
    with pytest.raises(ValidationError):
        Restaurant(
            restaurant_id="R10",
            name="Dup Menu",
            cuisine="Turkish",
            district="Kadıköy",
            minimum_basket=Money.of("100.00"),
            owner_pin="1234",
            opening_hours={},
            menu=[dup_a, dup_b],
        )


def test_verify_owner_pin_trims_whitespace_and_rejects_wrong_or_none_pin() -> None:
    r01, _, _ = _sample_restaurants()
    assert r01.verify_owner_pin(" 1120 ") is True
    assert r01.verify_owner_pin("1121") is False
    assert r01.verify_owner_pin("") is False


def test_menu_item_rejects_non_positive_price_and_preserves_previous_price() -> None:
    item = MenuItem("R01-01", "Lahmacun", "Main", Money.of("140.00"), True)
    with pytest.raises(ValidationError):
        MenuItem("R01-02", "Zero", "Main", Money(Decimal("0.00")), True)

    with pytest.raises(ValidationError):
        item.change_price(Money(Decimal("0.00")))
    assert item.price.format_decimal() == "140.00"


def test_catalog_service_is_restaurant_open_uses_clock_or_explicit_timestamp() -> None:
    repo = _FakeRestaurantRepository(_sample_restaurants())
    service = CatalogService(repo=repo, clock=_FixedClock(datetime(2026, 11, 20, 21, 30)))

    _, open_default, at_default = service.is_restaurant_open("R03")
    assert open_default is True
    assert at_default == datetime(2026, 11, 20, 21, 30)

    _, open_override, at_override = service.is_restaurant_open(
        "R03",
        at=datetime(2026, 11, 21, 3, 0),
    )
    assert open_override is False
    assert at_override == datetime(2026, 11, 21, 3, 0)

    with pytest.raises(NotFoundError):
        service.is_restaurant_open("R99")


def test_catalog_service_get_item_with_restaurant_returns_parent_and_404_when_missing() -> None:
    repo = _FakeRestaurantRepository(_sample_restaurants())
    service = CatalogService(repo=repo, clock=_FixedClock(datetime(2026, 11, 20, 21, 30)))

    restaurant, item, is_open = service.get_item_with_restaurant("r01-04")
    assert restaurant.id == "R01"
    assert item.id == "R01-04"
    assert is_open is True

    with pytest.raises(NotFoundError):
        service.get_item_with_restaurant("R01-99")


def test_catalog_service_add_menu_item_persists_valid_item_and_skips_save_on_invalid_price() -> None:
    repo = _FakeRestaurantRepository(_sample_restaurants())
    service = CatalogService(repo=repo, clock=_FixedClock(datetime(2026, 11, 20, 21, 30)))

    with pytest.raises(ValidationError):
        service.add_menu_item("R01", "Baklava", "Dessert", "0.00")
    assert repo.saved_items == []

    created = service.add_menu_item("R01", "Baklava", "Dessert", "130.00")
    assert created.id == "R01-03"
    assert repo.saved_items == [("R01", "R01-03")]

