"""Hand-written sqlite3 database bootstrap and seed loader for Ordering service.

Owner: Furkan Ali Çetin
GRASP Pure Fabrication / SOLID SRP:
  - Owns schema creation, foreign-key enforcement, corruption check (BR-18),
    explicit connection lifecycle (commit/rollback + close), and one-time
    seeding of Ordering's private copy of districts.json.
  - Strictly NO ORM and NO Pydantic models here.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class DataAccessError(Exception):
    """Raised when ordering.db or data/districts.json is missing or damaged (BR-18)."""


def _is_positive_number(value: object) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and float(value) > 0.0


class OrderingDatabase:
    """Manages connections, transactions, schema DDL, and district seeding for ordering.db."""

    def __init__(self, db_path: Path, seed_districts_path: Path) -> None:
        self._db_path = db_path
        self._seed_districts_path = seed_districts_path

    @property
    def db_path(self) -> Path:
        return self._db_path

    def connect(self) -> sqlite3.Connection:
        """Open a sqlite3 connection with Row factory, busy timeout, and foreign keys enabled."""
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            conn = sqlite3.connect(self._db_path, timeout=5.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            return conn
        except sqlite3.Error as exc:
            raise DataAccessError(f"Could not open Ordering database '{self._db_path}': {exc}") from exc

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield a connection inside an atomic transaction and ALWAYS close it on exit."""
        conn = self.connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def initialize(self) -> None:
        """Verify integrity, create tables if absent, and seed districts once (BR-18)."""
        conn = self.connect()
        try:
            check_row = conn.execute("PRAGMA quick_check").fetchone()
            if check_row is None or str(check_row[0]).lower() != "ok":
                raise DataAccessError(f"Ordering database '{self._db_path}' failed integrity check.")
            self._create_schema(conn)
            with conn:
                self._seed_districts_if_empty(conn)
        except DataAccessError:
            raise
        except sqlite3.Error as exc:
            raise DataAccessError(f"Ordering database initialization failed: {exc}") from exc
        finally:
            conn.close()

    def _create_schema(self, conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS districts (
                name TEXT PRIMARY KEY
            );

            CREATE TABLE IF NOT EXISTS district_distances (
                district_a TEXT NOT NULL,
                district_b TEXT NOT NULL,
                distance_km REAL NOT NULL,
                PRIMARY KEY (district_a, district_b),
                FOREIGN KEY (district_a) REFERENCES districts(name),
                FOREIGN KEY (district_b) REFERENCES districts(name)
            );

            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                district TEXT NOT NULL,
                street TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS carts (
                customer_id INTEGER PRIMARY KEY,
                restaurant_id TEXT NOT NULL,
                restaurant_name TEXT NOT NULL,
                restaurant_district TEXT NOT NULL,
                FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS cart_lines (
                customer_id INTEGER NOT NULL,
                line_index INTEGER NOT NULL,
                item_id TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                PRIMARY KEY (customer_id, item_id),
                FOREIGN KEY (customer_id) REFERENCES carts(customer_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY,
                status TEXT NOT NULL,
                customer_id INTEGER NOT NULL,
                customer_email TEXT NOT NULL,
                customer_district TEXT NOT NULL,
                delivery_street TEXT NOT NULL,
                restaurant_id TEXT NOT NULL,
                restaurant_name TEXT NOT NULL,
                restaurant_district TEXT NOT NULL,
                subtotal TEXT NOT NULL,
                delivery_fee TEXT NOT NULL,
                total TEXT NOT NULL,
                prep_minutes INTEGER,
                rejection_reason TEXT,
                assigned_courier_id TEXT,
                FOREIGN KEY (customer_id) REFERENCES customers(id)
            );

            CREATE TABLE IF NOT EXISTS order_lines (
                order_id INTEGER NOT NULL,
                line_index INTEGER NOT NULL,
                item_id TEXT NOT NULL,
                item_name TEXT NOT NULL,
                unit_price TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                line_total TEXT NOT NULL,
                PRIMARY KEY (order_id, line_index),
                FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
            );
            """
        )

    def _seed_districts_if_empty(self, conn: sqlite3.Connection) -> None:
        count_row = conn.execute("SELECT COUNT(*) AS cnt FROM districts").fetchone()
        if count_row is not None and int(count_row["cnt"]) > 0:
            return

        if not self._seed_districts_path.is_file():
            raise DataAccessError(
                f"Required districts seed file not found: '{self._seed_districts_path}'."
            )

        try:
            payload = json.loads(self._seed_districts_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DataAccessError(
                f"Malformed districts seed file '{self._seed_districts_path}': {exc}"
            ) from exc

        if not isinstance(payload, dict):
            raise DataAccessError("districts.json root must be a JSON object.")

        raw_districts = payload.get("districts")
        same_km = payload.get("sameDistrictKm")
        raw_distances = payload.get("distances")

        if not isinstance(raw_districts, list) or not raw_districts:
            raise DataAccessError("districts.json must contain a non-empty 'districts' list.")
        if not _is_positive_number(same_km):
            raise DataAccessError("districts.json must contain a positive numeric 'sameDistrictKm'.")
        if not isinstance(raw_distances, list):
            raise DataAccessError("districts.json must contain a 'distances' list.")

        district_names: list[str] = []
        for entry in raw_districts:
            if not isinstance(entry, str) or not entry.strip():
                raise DataAccessError("Every district name in districts.json must be a non-empty string.")
            district_names.append(entry.strip())

        known_set = set(district_names)
        for name in district_names:
            conn.execute("INSERT INTO districts (name) VALUES (?)", (name,))
            conn.execute(
                "INSERT INTO district_distances (district_a, district_b, distance_km) VALUES (?, ?, ?)",
                (name, name, float(same_km)),
            )

        for entry in raw_distances:
            if not isinstance(entry, dict):
                raise DataAccessError("Each entry in districts.json 'distances' must be an object.")
            a = entry.get("a")
            b = entry.get("b")
            km = entry.get("km")
            if (
                not isinstance(a, str)
                or not isinstance(b, str)
                or a.strip() not in known_set
                or b.strip() not in known_set
                or not _is_positive_number(km)
            ):
                raise DataAccessError(f"Invalid distance entry in districts.json: {entry!r}")
            a_clean, b_clean, km_val = a.strip(), b.strip(), float(km)
            conn.execute(
                "INSERT OR REPLACE INTO district_distances (district_a, district_b, distance_km) VALUES (?, ?, ?)",
                (a_clean, b_clean, km_val),
            )
            conn.execute(
                "INSERT OR REPLACE INTO district_distances (district_a, district_b, distance_km) VALUES (?, ?, ?)",
                (b_clean, a_clean, km_val),
            )
