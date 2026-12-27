"""Hand-written sqlite3 repository implementing RestaurantRepository (SOLID DIP)."""

from __future__ import annotations

import sqlite3

from services.catalog.dal.database import CatalogDatabase, DataAccessError
from services.catalog.domain.errors import DomainError
from services.catalog.domain.models import DayOfWeek, MenuItem, Money, OpeningHours, Restaurant


class SqliteRestaurantRepository:
    """Explicit parameterised SQL mapping between catalog.db and Restaurant aggregates."""

    # SOLID DIP & SRP: implements domain RestaurantRepository Protocol with parameterised SQL only.
    def __init__(self, db: CatalogDatabase) -> None:
        self._db = db

    def list_all(self) -> list[Restaurant]:
        conn = self._db.connect()
        try:
            rows = conn.execute(
                """
                SELECT id, name, cuisine, district, minimum_basket, owner_pin
                FROM restaurants
                ORDER BY id ASC
                """
            ).fetchall()
            return [self._load_restaurant(conn, row) for row in rows]
        except sqlite3.Error as exc:
            raise DataAccessError(f"Failed to query restaurants: {exc}") from exc
        finally:
            conn.close()

    def find_by_id(self, restaurant_id: str) -> Restaurant | None:
        if restaurant_id is None or not restaurant_id.strip():
            return None
        conn = self._db.connect()
        try:
            row = conn.execute(
                """
                SELECT id, name, cuisine, district, minimum_basket, owner_pin
                FROM restaurants
                WHERE UPPER(id) = UPPER(?)
                """,
                (restaurant_id.strip(),),
            ).fetchone()
            if row is None:
                return None
            return self._load_restaurant(conn, row)
        except sqlite3.Error as exc:
            raise DataAccessError(
                f"Failed to load restaurant '{restaurant_id}': {exc}"
            ) from exc
        finally:
            conn.close()

    def find_by_item_id(self, item_id: str) -> tuple[Restaurant, MenuItem] | None:
        if item_id is None or not item_id.strip():
            return None
        conn = self._db.connect()
        try:
            item_row = conn.execute(
                """
                SELECT restaurant_id
                FROM menu_items
                WHERE UPPER(id) = UPPER(?)
                """,
                (item_id.strip(),),
            ).fetchone()
            if item_row is None:
                return None

            rest_row = conn.execute(
                """
                SELECT id, name, cuisine, district, minimum_basket, owner_pin
                FROM restaurants
                WHERE id = ?
                """,
                (item_row["restaurant_id"],),
            ).fetchone()
            if rest_row is None:
                return None

            restaurant = self._load_restaurant(conn, rest_row)
            item = restaurant.find_item(item_id)
            if item is None:
                return None
            return restaurant, item
        except sqlite3.Error as exc:
            raise DataAccessError(f"Failed to look up item '{item_id}': {exc}") from exc
        finally:
            conn.close()

    def save_menu_item(self, restaurant_id: str, item: MenuItem) -> None:
        conn = self._db.connect()
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO menu_items (id, restaurant_id, name, category, price, available)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        name = excluded.name,
                        category = excluded.category,
                        price = excluded.price,
                        available = excluded.available
                    """,
                    (
                        item.id,
                        restaurant_id.strip().upper(),
                        item.name,
                        item.category,
                        item.price.format_decimal(),
                        1 if item.available else 0,
                    ),
                )
        except sqlite3.Error as exc:
            raise DataAccessError(
                f"Failed to persist menu item '{item.id}': {exc}"
            ) from exc
        finally:
            conn.close()

    def _load_restaurant(self, conn: sqlite3.Connection, row: sqlite3.Row) -> Restaurant:
        restaurant_id = str(row["id"])
        hour_rows = conn.execute(
            """
            SELECT day_of_week, open_time, close_time
            FROM opening_hours
            WHERE restaurant_id = ?
            """,
            (restaurant_id,),
        ).fetchall()

        item_rows = conn.execute(
            """
            SELECT id, name, category, price, available
            FROM menu_items
            WHERE restaurant_id = ?
            ORDER BY id ASC
            """,
            (restaurant_id,),
        ).fetchall()

        try:
            opening_hours: dict[DayOfWeek, OpeningHours] = {}
            for h_row in hour_rows:
                interval = f"{h_row['open_time']}-{h_row['close_time']}"
                parsed = OpeningHours.parse(str(h_row["day_of_week"]), interval)
                opening_hours[parsed.day_of_week] = parsed

            menu: list[MenuItem] = []
            for m_row in item_rows:
                avail_int = int(m_row["available"])
                if avail_int not in (0, 1):
                    raise DataAccessError(
                        f"Invalid availability value '{m_row['available']}' for item '{m_row['id']}'."
                    )
                menu.append(
                    MenuItem(
                        item_id=str(m_row["id"]),
                        name=str(m_row["name"]),
                        category=str(m_row["category"]),
                        price=Money.positive(str(m_row["price"]), "Price"),
                        available=(avail_int == 1),
                    )
                )

            return Restaurant(
                restaurant_id=restaurant_id,
                name=str(row["name"]),
                cuisine=str(row["cuisine"]),
                district=str(row["district"]),
                minimum_basket=Money.non_negative(str(row["minimum_basket"]), "Minimum basket"),
                owner_pin=str(row["owner_pin"]),
                opening_hours=opening_hours,
                menu=menu,
            )
        except DomainError as exc:
            raise DataAccessError(
                f"Corrupted record in catalog.db for restaurant '{restaurant_id}': {exc.message}"
            ) from exc
