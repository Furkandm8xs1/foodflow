"""Hand-written sqlite3 repositories for the Ordering service (No ORM, parameterised SQL).

Owner: Furkan Ali Çetin
SOLID DIP & ISP: Each repository implements one narrow domain Protocol from
services/ordering/domain/ports.py and explicitly maps sqlite3.Row fields to domain objects.
"""

from __future__ import annotations

import sqlite3
from decimal import Decimal

from services.ordering.dal.database import DataAccessError, OrderingDatabase
from services.ordering.domain.errors import ConflictError, ValidationError
from services.ordering.domain.models import (
    Cart,
    CartItemEntry,
    Customer,
    DeliveryAddress,
    Order,
    OrderLine,
    OrderStatus,
    quantize_money,
)

_TURKISH_FOLD = str.maketrans(
    {
        "İ": "i",
        "I": "i",
        "ı": "i",
        "Ğ": "g",
        "ğ": "g",
        "Ü": "u",
        "ü": "u",
        "Ş": "s",
        "ş": "s",
        "Ö": "o",
        "ö": "o",
        "Ç": "c",
        "ç": "c",
    }
)


def _normalize_text(value: str) -> str:
    return value.strip().translate(_TURKISH_FOLD).lower()


def _format_money(value: Decimal) -> str:
    return f"{quantize_money(value):.2f}"


class SqliteCustomerRepository:
    """Implements CustomerRepository using parameterised sqlite3 queries."""

    def __init__(self, db: OrderingDatabase) -> None:
        self._db = db

    def find_by_id(self, customer_id: int) -> Customer | None:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT id, name, email, district, street FROM customers WHERE id = ?",
                (customer_id,),
            ).fetchone()
            return self._to_customer(row) if row is not None else None

    def find_by_email(self, email: str) -> Customer | None:
        cleaned = email.strip().lower()
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT id, name, email, district, street FROM customers WHERE LOWER(email) = ?",
                (cleaned,),
            ).fetchone()
            return self._to_customer(row) if row is not None else None

    def exists_by_email(self, email: str) -> bool:
        return self.find_by_email(email) is not None

    def create(self, customer: Customer) -> Customer:
        canonical_email = customer.email.strip().lower()
        try:
            with self._db.transaction() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO customers (name, email, district, street)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        customer.name.strip(),
                        canonical_email,
                        customer.address.district.strip(),
                        customer.address.street.strip(),
                    ),
                )
                new_id = int(cursor.lastrowid)
        except sqlite3.IntegrityError as exc:
            if "UNIQUE" in str(exc).upper():
                raise ConflictError(
                    f"A customer with e-mail '{canonical_email}' already exists.",
                    code="DUPLICATE_EMAIL",
                ) from exc
            raise DataAccessError(f"Could not insert customer: {exc}") from exc

        return Customer(
            id=new_id,
            name=customer.name.strip(),
            email=canonical_email,
            address=DeliveryAddress(
                district=customer.address.district.strip(),
                street=customer.address.street.strip(),
            ),
        )

    @staticmethod
    def _to_customer(row: sqlite3.Row) -> Customer:
        return Customer(
            id=int(row["id"]),
            name=str(row["name"]),
            email=str(row["email"]),
            address=DeliveryAddress(
                district=str(row["district"]),
                street=str(row["street"]),
            ),
        )


class SqliteCartRepository:
    """Implements CartRepository using atomic sqlite3 transactions."""

    def __init__(self, db: OrderingDatabase) -> None:
        self._db = db

    def find_by_customer_id(self, customer_id: int) -> Cart | None:
        with self._db.transaction() as conn:
            cart_row = conn.execute(
                """
                SELECT customer_id, restaurant_id, restaurant_name, restaurant_district
                FROM carts
                WHERE customer_id = ?
                """,
                (customer_id,),
            ).fetchone()
            if cart_row is None:
                return None

            line_rows = conn.execute(
                """
                SELECT item_id, quantity
                FROM cart_lines
                WHERE customer_id = ?
                ORDER BY line_index ASC
                """,
                (customer_id,),
            ).fetchall()
            items = [
                CartItemEntry(item_id=str(r["item_id"]), quantity=int(r["quantity"]))
                for r in line_rows
            ]
            return Cart(
                customer_id=int(cart_row["customer_id"]),
                restaurant_id=str(cart_row["restaurant_id"]),
                restaurant_name=str(cart_row["restaurant_name"]),
                restaurant_district=str(cart_row["restaurant_district"]),
                items=items,
            )

    def save(self, cart: Cart) -> None:
        if cart.is_empty or cart.restaurant_id is None:
            self.clear(cart.customer_id)
            return

        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO carts (customer_id, restaurant_id, restaurant_name, restaurant_district)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(customer_id) DO UPDATE SET
                    restaurant_id = excluded.restaurant_id,
                    restaurant_name = excluded.restaurant_name,
                    restaurant_district = excluded.restaurant_district
                """,
                (
                    cart.customer_id,
                    cart.restaurant_id,
                    cart.restaurant_name or "",
                    cart.restaurant_district or "",
                ),
            )
            conn.execute("DELETE FROM cart_lines WHERE customer_id = ?", (cart.customer_id,))
            for idx, entry in enumerate(cart.items):
                conn.execute(
                    """
                    INSERT INTO cart_lines (customer_id, line_index, item_id, quantity)
                    VALUES (?, ?, ?, ?)
                    """,
                    (cart.customer_id, idx, entry.item_id, entry.quantity),
                )

    def clear(self, customer_id: int) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM cart_lines WHERE customer_id = ?", (customer_id,))
            conn.execute("DELETE FROM carts WHERE customer_id = ?", (customer_id,))


class SqliteOrderRepository:
    """Implements OrderRepository with explicit row mapping and atomic checkout (BR-18)."""

    def __init__(self, db: OrderingDatabase) -> None:
        self._db = db

    def find_by_id(self, order_id: int) -> Order | None:
        with self._db.transaction() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
            if row is None:
                return None
            return self._to_order(row, self._load_lines(conn, order_id))

    def find_by_customer_id(self, customer_id: int) -> list[Order]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM orders WHERE customer_id = ? ORDER BY id ASC",
                (customer_id,),
            ).fetchall()
            return [self._to_order(row, self._load_lines(conn, int(row["id"]))) for row in rows]

    def find_by_restaurant_id(
        self,
        restaurant_id: str,
        status: OrderStatus | None = None,
    ) -> list[Order]:
        cleaned_id = restaurant_id.strip().lower()
        with self._db.transaction() as conn:
            if status is None:
                rows = conn.execute(
                    "SELECT * FROM orders WHERE LOWER(restaurant_id) = ? ORDER BY id ASC",
                    (cleaned_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM orders
                    WHERE LOWER(restaurant_id) = ? AND status = ?
                    ORDER BY id ASC
                    """,
                    (cleaned_id, status.value),
                ).fetchall()
            return [self._to_order(row, self._load_lines(conn, int(row["id"]))) for row in rows]

    def next_order_id(self) -> int:
        """Strictly increasing order numbers starting at 1001 across restarts (BR-6, BR-18)."""
        with self._db.transaction() as conn:
            row = conn.execute("SELECT COALESCE(MAX(id), 1000) + 1 AS next_id FROM orders").fetchone()
            return int(row["next_id"]) if row is not None else 1001

    def save(self, order: Order) -> None:
        with self._db.transaction() as conn:
            self._upsert_order(conn, order)

    def save_order_and_clear_cart(self, order: Order, customer_id: int) -> None:
        """Atomically persist a newly placed order and clear the customer's cart in one transaction."""
        with self._db.transaction() as conn:
            self._upsert_order(conn, order)
            conn.execute("DELETE FROM cart_lines WHERE customer_id = ?", (customer_id,))
            conn.execute("DELETE FROM carts WHERE customer_id = ?", (customer_id,))

    def _upsert_order(self, conn: sqlite3.Connection, order: Order) -> None:
        conn.execute(
            """
            INSERT INTO orders (
                id, status, customer_id, customer_email, customer_district, delivery_street,
                restaurant_id, restaurant_name, restaurant_district,
                subtotal, delivery_fee, total,
                prep_minutes, rejection_reason, assigned_courier_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                status = excluded.status,
                prep_minutes = excluded.prep_minutes,
                rejection_reason = excluded.rejection_reason,
                assigned_courier_id = excluded.assigned_courier_id
            """,
            (
                order.id,
                order.status.value,
                order.customer_id,
                order.customer_email,
                order.delivery_address.district,
                order.delivery_address.street,
                order.restaurant_id,
                order.restaurant_name,
                order.restaurant_district,
                _format_money(order.subtotal),
                _format_money(order.delivery_fee),
                _format_money(order.total),
                order.prep_minutes,
                order.rejection_reason,
                order.assigned_courier_id,
            ),
        )
        conn.execute("DELETE FROM order_lines WHERE order_id = ?", (order.id,))
        for idx, line in enumerate(order.lines):
            conn.execute(
                """
                INSERT INTO order_lines (
                    order_id, line_index, item_id, item_name, unit_price, quantity, line_total
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order.id,
                    idx,
                    line.item_id,
                    line.item_name,
                    _format_money(line.unit_price),
                    line.quantity,
                    _format_money(line.line_total),
                ),
            )

    @staticmethod
    def _load_lines(conn: sqlite3.Connection, order_id: int) -> list[OrderLine]:
        rows = conn.execute(
            """
            SELECT item_id, item_name, unit_price, quantity, line_total
            FROM order_lines
            WHERE order_id = ?
            ORDER BY line_index ASC
            """,
            (order_id,),
        ).fetchall()
        return [
            OrderLine(
                item_id=str(r["item_id"]),
                item_name=str(r["item_name"]),
                unit_price=quantize_money(str(r["unit_price"])),
                quantity=int(r["quantity"]),
                line_total=quantize_money(str(r["line_total"])),
            )
            for r in rows
        ]

    @staticmethod
    def _to_order(row: sqlite3.Row, lines: list[OrderLine]) -> Order:
        try:
            status = OrderStatus(str(row["status"]))
        except ValueError as exc:
            raise DataAccessError(f"Unknown order status in DB: {row['status']!r}") from exc
        return Order(
            id=int(row["id"]),
            status=status,
            customer_id=int(row["customer_id"]),
            customer_email=str(row["customer_email"]),
            delivery_address=DeliveryAddress(
                district=str(row["customer_district"]),
                street=str(row["delivery_street"]),
            ),
            restaurant_id=str(row["restaurant_id"]),
            restaurant_name=str(row["restaurant_name"]),
            restaurant_district=str(row["restaurant_district"]),
            lines=lines,
            subtotal=quantize_money(str(row["subtotal"])),
            delivery_fee=quantize_money(str(row["delivery_fee"])),
            total=quantize_money(str(row["total"])),
            prep_minutes=int(row["prep_minutes"]) if row["prep_minutes"] is not None else None,
            rejection_reason=(
                str(row["rejection_reason"]) if row["rejection_reason"] is not None else None
            ),
            assigned_courier_id=(
                str(row["assigned_courier_id"]) if row["assigned_courier_id"] is not None else None
            ),
        )


class SqliteDistrictRepository:
    """Implements DistrictRepository over Ordering's own districts & distances tables (BR-4, BR-12)."""

    def __init__(self, db: OrderingDatabase) -> None:
        self._db = db

    def is_known_district(self, name: str) -> bool:
        return self.canonical_name(name) is not None

    def canonical_name(self, name: str) -> str | None:
        if not name or not name.strip():
            return None
        wanted = _normalize_text(name)
        with self._db.transaction() as conn:
            rows = conn.execute("SELECT name FROM districts").fetchall()
            for row in rows:
                candidate = str(row["name"])
                if _normalize_text(candidate) == wanted:
                    return candidate
        return None

    def distance_km(self, from_district: str, to_district: str) -> float:
        canonical_from = self.canonical_name(from_district)
        if canonical_from is None:
            raise ValidationError(f"Unknown district '{from_district}'.", code="UNKNOWN_DISTRICT")
        canonical_to = self.canonical_name(to_district)
        if canonical_to is None:
            raise ValidationError(f"Unknown district '{to_district}'.", code="UNKNOWN_DISTRICT")

        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT distance_km
                FROM district_distances
                WHERE district_a = ? AND district_b = ?
                """,
                (canonical_from, canonical_to),
            ).fetchone()
            if row is None:
                raise DataAccessError(
                    f"Missing road distance between '{canonical_from}' and '{canonical_to}'."
                )
            return float(row["distance_km"])
