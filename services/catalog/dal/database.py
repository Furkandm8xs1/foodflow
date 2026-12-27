"""Hand-written sqlite3 database bootstrap and seed loader for Catalog (BR-18, no ORM)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from services.catalog.domain.errors import DomainError
from services.catalog.domain.models import MenuItem, Money, OpeningHours, Restaurant


class DataAccessError(Exception):
    """Raised when catalog.db or restaurants.json is missing or corrupted (BR-18)."""


class CatalogDatabase:
    """Manages sqlite3 connections, schema DDL, and initial seeding for catalog.db."""

    # GRASP Pure Fabrication & SOLID SRP: isolates SQLite connection and seed lifecycle from domain.
    def __init__(self, db_path: Path, seed_restaurants_path: Path) -> None:
        self._db_path = db_path
        self._seed_restaurants_path = seed_restaurants_path

    @property
    def db_path(self) -> Path:
        return self._db_path

    def connect(self) -> sqlite3.Connection:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            conn = sqlite3.connect(self._db_path, timeout=5.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            return conn
        except sqlite3.Error as exc:
            raise DataAccessError(
                f"Could not open Catalog database '{self._db_path}': {exc}"
            ) from exc

    def initialize(self) -> None:
        conn = self.connect()
        try:
            check_row = conn.execute("PRAGMA quick_check").fetchone()
            if check_row is None or str(check_row[0]).lower() != "ok":
                raise DataAccessError(
                    f"Catalog database '{self._db_path}' failed integrity check."
                )
            self._create_schema(conn)
            with conn:
                self._seed_restaurants_if_empty(conn)
        except DataAccessError:
            raise
        except sqlite3.Error as exc:
            raise DataAccessError(f"Catalog database initialization failed: {exc}") from exc
        finally:
            conn.close()

    def _create_schema(self, conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS restaurants (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                cuisine TEXT NOT NULL,
                district TEXT NOT NULL,
                minimum_basket TEXT NOT NULL,
                owner_pin TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS opening_hours (
                restaurant_id TEXT NOT NULL,
                day_of_week TEXT NOT NULL,
                open_time TEXT NOT NULL,
                close_time TEXT NOT NULL,
                PRIMARY KEY (restaurant_id, day_of_week),
                FOREIGN KEY (restaurant_id) REFERENCES restaurants(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS menu_items (
                id TEXT PRIMARY KEY,
                restaurant_id TEXT NOT NULL,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                price TEXT NOT NULL,
                available INTEGER NOT NULL,
                FOREIGN KEY (restaurant_id) REFERENCES restaurants(id) ON DELETE CASCADE
            );
            """
        )

    def _seed_restaurants_if_empty(self, conn: sqlite3.Connection) -> None:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM restaurants").fetchone()
        if row is not None and int(row["cnt"]) > 0:
            return

        if not self._seed_restaurants_path.is_file():
            raise DataAccessError(
                f"Seed file '{self._seed_restaurants_path}' does not exist."
            )

        try:
            payload = json.loads(self._seed_restaurants_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DataAccessError(
                f"Could not parse seed file '{self._seed_restaurants_path}': {exc}"
            ) from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("restaurants"), list):
            raise DataAccessError(
                f"Seed file '{self._seed_restaurants_path}' must contain a 'restaurants' list."
            )

        seen_restaurants: set[str] = set()
        for entry in payload["restaurants"]:
            restaurant = _parse_seed_restaurant(entry)
            if restaurant.id in seen_restaurants:
                raise DataAccessError(f"Duplicate restaurant id '{restaurant.id}' in seed data.")
            seen_restaurants.add(restaurant.id)

            conn.execute(
                """
                INSERT INTO restaurants (id, name, cuisine, district, minimum_basket, owner_pin)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    restaurant.id,
                    restaurant.name,
                    restaurant.cuisine,
                    restaurant.district,
                    restaurant.minimum_basket.format_decimal(),
                    restaurant.owner_pin,
                ),
            )

            for day, hours in restaurant.opening_hours.items():
                conn.execute(
                    """
                    INSERT INTO opening_hours (restaurant_id, day_of_week, open_time, close_time)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        restaurant.id,
                        day.value,
                        hours.open_time.strftime("%H:%M"),
                        hours.close_time.strftime("%H:%M"),
                    ),
                )

            for item in restaurant.menu:
                conn.execute(
                    """
                    INSERT INTO menu_items (id, restaurant_id, name, category, price, available)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item.id,
                        restaurant.id,
                        item.name,
                        item.category,
                        item.price.format_decimal(),
                        1 if item.available else 0,
                    ),
                )


def _parse_seed_restaurant(entry: Any) -> Restaurant:
    if not isinstance(entry, dict):
        raise DataAccessError("Each restaurant entry in restaurants.json must be a JSON object.")

    try:
        hours_raw = entry.get("openingHours")
        if not isinstance(hours_raw, dict):
            raise DataAccessError("Restaurant 'openingHours' must be a JSON object.")
        opening_hours = {}
        for day_key, interval_str in hours_raw.items():
            if not isinstance(day_key, str) or not isinstance(interval_str, str):
                raise DataAccessError("Opening hours keys and intervals must be strings.")
            parsed = OpeningHours.parse(day_key, interval_str)
            opening_hours[parsed.day_of_week] = parsed

        menu_raw = entry.get("menu")
        if not isinstance(menu_raw, list):
            raise DataAccessError("Restaurant 'menu' must be a JSON array.")
        menu: list[MenuItem] = []
        for item_obj in menu_raw:
            if not isinstance(item_obj, dict):
                raise DataAccessError("Each menu item in restaurants.json must be a JSON object.")
            available_val = item_obj.get("available", True)
            if not isinstance(available_val, bool):
                raise DataAccessError("Menu item 'available' field must be a boolean.")
            menu.append(
                MenuItem(
                    item_id=_require_str(item_obj, "id"),
                    name=_require_str(item_obj, "name"),
                    category=_require_str(item_obj, "category"),
                    price=Money.positive(item_obj.get("price"), "Price"),
                    available=available_val,
                )
            )

        return Restaurant(
            restaurant_id=_require_str(entry, "id"),
            name=_require_str(entry, "name"),
            cuisine=_require_str(entry, "cuisine"),
            district=_require_str(entry, "district"),
            minimum_basket=Money.non_negative(entry.get("minimumBasket"), "Minimum basket"),
            owner_pin=_require_str(entry, "ownerPin"),
            opening_hours=opening_hours,
            menu=menu,
        )
    except DomainError as exc:
        raise DataAccessError(f"Invalid seed data in restaurants.json: {exc.message}") from exc


def _require_str(obj: dict[str, Any], key: str) -> str:
    val = obj.get(key)
    if not isinstance(val, str) or not val.strip():
        raise DataAccessError(f"Missing or invalid string field '{key}' in restaurants.json.")
    return val.strip()
