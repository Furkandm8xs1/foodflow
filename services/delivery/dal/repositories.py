"""sqlite3 implementations of the domain-owned ports (SOLID DIP / LSP).

Hand-written parameterised SQL (?), no ORM. Each method opens its own short
transaction; assign_job and complete_job change TWO tables in ONE transaction.
"""

from __future__ import annotations

import sqlite3

from services.delivery.dal.database import DataAccessError, DeliveryDatabase
from services.delivery.domain.errors import ConflictError, ValidationError
from services.delivery.domain.models import Courier, DeliveryJob, WaitingEntry


class SqliteCourierRepository:
    def __init__(self, db: DeliveryDatabase) -> None:
        self._db = db

    def find_by_id(self, courier_id: str) -> Courier | None:
        with self._db.transaction() as conn:
            row = conn.execute("SELECT * FROM couriers WHERE id = ?", (courier_id,)).fetchone()
        return self._to_courier(row) if row else None

    def find_all(self) -> list[Courier]:
        with self._db.transaction() as conn:
            rows = conn.execute("SELECT * FROM couriers ORDER BY id").fetchall()
        return [self._to_courier(row) for row in rows]

    def find_job_by_order(self, order_id: int) -> DeliveryJob | None:
        with self._db.transaction() as conn:
            row = conn.execute("SELECT * FROM active_jobs WHERE order_id = ?", (order_id,)).fetchone()
        return self._to_job(row) if row else None

    def save(self, courier: Courier) -> None:
        with self._db.transaction() as conn:
            self._update_courier_row(conn, courier)

    def assign_job(self, courier: Courier, job: DeliveryJob) -> None:
        with self._db.transaction() as conn:  # ONE transaction: both or neither
            self._update_courier_row(conn, courier)
            conn.execute(
                "INSERT INTO active_jobs(order_id, courier_id, restaurant_district, customer_district) "
                "VALUES (?, ?, ?, ?)",
                (job.order_id, job.courier_id, job.restaurant_district, job.customer_district),
            )

    def complete_job(self, courier: Courier, order_id: int) -> None:
        with self._db.transaction() as conn:  # ONE transaction: both or neither
            self._update_courier_row(conn, courier)
            conn.execute("DELETE FROM active_jobs WHERE order_id = ?", (order_id,))

    @staticmethod
    def _update_courier_row(conn: sqlite3.Connection, courier: Courier) -> None:
        cursor = conn.execute(
            "UPDATE couriers SET online = ?, current_district = ?, active_order_id = ? WHERE id = ?",
            (int(courier.online), courier.current_district, courier.active_order_id, courier.id),
        )
        if cursor.rowcount != 1:
            raise DataAccessError(f"courier '{courier.id}' does not exist in delivery.db")

    @staticmethod
    def _to_courier(row: sqlite3.Row) -> Courier:
        return Courier(
            courier_id=row["id"],
            name=row["name"],
            pin=row["pin"],
            current_district=row["current_district"],
            online=bool(row["online"]),
            active_order_id=row["active_order_id"],
        )

    @staticmethod
    def _to_job(row: sqlite3.Row) -> DeliveryJob:
        return DeliveryJob(
            order_id=row["order_id"],
            courier_id=row["courier_id"],
            restaurant_district=row["restaurant_district"],
            customer_district=row["customer_district"],
        )


class SqliteWaitingQueueRepository:
    def __init__(self, db: DeliveryDatabase) -> None:
        self._db = db

    def enqueue(self, entry: WaitingEntry) -> None:
        try:
            with self._db.transaction() as conn:
                conn.execute(
                    "INSERT INTO waiting_queue(order_id, restaurant_district, customer_district) "
                    "VALUES (?, ?, ?)",
                    (entry.order_id, entry.restaurant_district, entry.customer_district),
                )
        except DataAccessError as exc:
            if isinstance(exc.__cause__, sqlite3.IntegrityError):
                raise ConflictError(f"order #{entry.order_id} is already waiting") from exc
            raise

    def peek(self) -> WaitingEntry | None:
        with self._db.transaction() as conn:
            row = conn.execute("SELECT * FROM waiting_queue ORDER BY seq LIMIT 1").fetchone()
        return self._to_entry(row) if row else None

    def remove(self, order_id: int) -> None:
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM waiting_queue WHERE order_id = ?", (order_id,))

    def contains(self, order_id: int) -> bool:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT 1 FROM waiting_queue WHERE order_id = ?", (order_id,)
            ).fetchone()
        return row is not None

    @staticmethod
    def _to_entry(row: sqlite3.Row) -> WaitingEntry:
        return WaitingEntry(
            order_id=row["order_id"],
            restaurant_district=row["restaurant_district"],
            customer_district=row["customer_district"],
        )


class SqliteDistrictRepository:
    def __init__(self, db: DeliveryDatabase) -> None:
        self._db = db

    def is_known_district(self, name: str) -> bool:
        with self._db.transaction() as conn:
            row = conn.execute("SELECT 1 FROM districts WHERE name = ?", (name,)).fetchone()
        return row is not None

    def distance_km(self, from_district: str, to_district: str) -> float:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT distance_km FROM district_distances WHERE district_a = ? AND district_b = ?",
                (from_district, to_district),
            ).fetchone()
        if row is None:
            raise ValidationError(f"no distance known between '{from_district}' and '{to_district}'")
        return float(row["distance_km"])
