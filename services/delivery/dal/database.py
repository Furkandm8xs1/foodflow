"""Hand-written sqlite3 bootstrap for delivery.db (BR-18).

GRASP Pure Fabrication / SRP: owns connections, transactions, schema creation
and the one-time seeding of couriers.json / districts.json. No ORM, no Pydantic.
Seeding happens ONLY when a table is empty, so runtime changes survive a
restart and the JSON files are never modified.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class DataAccessError(Exception):
    """delivery.db or a seed file is missing or damaged (BR-18)."""


class DeliveryDatabase:
    def __init__(
        self, db_path: Path, seed_couriers_path: Path, seed_districts_path: Path
    ) -> None:
        self._db_path = db_path
        self._seed_couriers_path = seed_couriers_path
        self._seed_districts_path = seed_districts_path

    def connect(self) -> sqlite3.Connection:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            conn = sqlite3.connect(self._db_path, timeout=5.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            return conn
        except sqlite3.Error as exc:
            raise DataAccessError(f"cannot open delivery database '{self._db_path}': {exc}") from exc

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """One atomic unit: commit on success, rollback on any exception, always close."""
        conn = self.connect()
        try:
            with conn:
                yield conn
        except sqlite3.Error as exc:
            raise DataAccessError(f"delivery database error: {exc}") from exc
        finally:
            conn.close()

    def initialize(self) -> None:
        conn = self.connect()
        try:
            check = conn.execute("PRAGMA quick_check").fetchone()
            if check is None or str(check[0]).lower() != "ok":
                raise DataAccessError(f"delivery database '{self._db_path}' failed integrity check")
            self._create_schema(conn)
            with conn:
                self._seed_districts_if_empty(conn)
                self._seed_couriers_if_empty(conn)
        except DataAccessError:
            raise
        except sqlite3.Error as exc:
            raise DataAccessError(f"delivery database initialisation failed: {exc}") from exc
        finally:
            conn.close()

    def _create_schema(self, conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS districts (name TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS district_distances (
                district_a TEXT NOT NULL,
                district_b TEXT NOT NULL,
                distance_km REAL NOT NULL,
                PRIMARY KEY (district_a, district_b),
                FOREIGN KEY (district_a) REFERENCES districts(name),
                FOREIGN KEY (district_b) REFERENCES districts(name)
            );
            CREATE TABLE IF NOT EXISTS couriers (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                pin TEXT NOT NULL,
                current_district TEXT NOT NULL,
                online INTEGER NOT NULL,
                active_order_id INTEGER
            );
            CREATE TABLE IF NOT EXISTS active_jobs (
                order_id INTEGER PRIMARY KEY,
                courier_id TEXT NOT NULL UNIQUE,
                restaurant_district TEXT NOT NULL,
                customer_district TEXT,
                FOREIGN KEY (courier_id) REFERENCES couriers(id)
            );
            CREATE TABLE IF NOT EXISTS waiting_queue (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL UNIQUE,
                restaurant_district TEXT NOT NULL,
                customer_district TEXT
            );
            """
        )

    def _read_json(self, path: Path) -> dict:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DataAccessError(f"cannot read seed file '{path}': {exc}") from exc
        if not isinstance(data, dict):
            raise DataAccessError(f"seed file '{path}' must contain a JSON object")
        return data

    def _seed_districts_if_empty(self, conn: sqlite3.Connection) -> None:
        if conn.execute("SELECT COUNT(*) FROM districts").fetchone()[0] > 0:
            return
        data = self._read_json(self._seed_districts_path)
        try:
            names = [str(n) for n in data["districts"]]
            same_km = float(data["sameDistrictKm"])
            pairs = [(str(d["a"]), str(d["b"]), float(d["km"])) for d in data["distances"]]
        except (KeyError, TypeError, ValueError) as exc:
            raise DataAccessError(f"districts seed file is malformed: {exc}") from exc
        conn.executemany("INSERT INTO districts(name) VALUES (?)", [(n,) for n in names])
        rows = [(n, n, same_km) for n in names]  # same district: (a, a, 2.0)
        for a, b, km in pairs:  # every pair is stored in BOTH directions
            rows.append((a, b, km))
            rows.append((b, a, km))
        conn.executemany(
            "INSERT INTO district_distances(district_a, district_b, distance_km) VALUES (?, ?, ?)",
            rows,
        )

    def _seed_couriers_if_empty(self, conn: sqlite3.Connection) -> None:
        if conn.execute("SELECT COUNT(*) FROM couriers").fetchone()[0] > 0:
            return
        data = self._read_json(self._seed_couriers_path)
        try:
            rows = [
                (str(c["id"]).upper(), str(c["name"]), str(c["pin"]), str(c["district"]), 0, None)
                for c in data["couriers"]
            ]
        except (KeyError, TypeError) as exc:
            raise DataAccessError(f"couriers seed file is malformed: {exc}") from exc
        conn.executemany(
            "INSERT INTO couriers(id, name, pin, current_district, online, active_order_id) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            rows,
        )
