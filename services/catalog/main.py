"""Catalog service composition root (Port 8001).

Wires FOODFLOW_TIME OffsetClock, dedicated file logging (logs/catalog.log),
hand-written sqlite3 CatalogDatabase + SqliteRestaurantRepository, CatalogService,
and thin FastAPI routes.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI

from services.catalog.api.routes import create_catalog_router, register_exception_handlers
from services.catalog.dal.database import CatalogDatabase
from services.catalog.dal.repository import SqliteRestaurantRepository
from services.catalog.domain.ports import Clock
from services.catalog.domain.service import CatalogService


class OffsetClock:
    """Clock starting at FOODFLOW_TIME (when set) and advancing smoothly in real time."""

    def __init__(self, start_time: datetime | None = None) -> None:
        self._offset = (start_time - datetime.now()) if start_time is not None else timedelta(0)

    def now(self) -> datetime:
        return datetime.now() + self._offset


def parse_foodflow_time(raw: str | None) -> datetime | None:
    if raw is None or not raw.strip():
        return None
    return datetime.fromisoformat(raw.strip())


def configure_logger(log_path: Path) -> logging.Logger:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(f"foodflow.catalog.{log_path.resolve()}")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        handler = logging.FileHandler(log_path, encoding="utf-8")
        handler.setFormatter(
            logging.Formatter("%(asctime)s | %(levelname)s | catalog | %(message)s")
        )
        logger.addHandler(handler)
    return logger


class CatalogAppFactory:
    """Composition root assembling Catalog's API, Domain, and SQLite DAL tiers (SOLID DIP)."""

    @staticmethod
    def create_app(
        db_path: Path | None = None,
        seed_data_dir: Path | None = None,
        log_path: Path | None = None,
        clock: Clock | None = None,
    ) -> FastAPI:
        resolved_clock = clock or OffsetClock(parse_foodflow_time(os.getenv("FOODFLOW_TIME")))
        resolved_log = log_path or Path(os.getenv("LOG_PATH", "logs/catalog.log"))
        resolved_db = db_path or Path(os.getenv("DB_PATH", "runtime/catalog/catalog.db"))
        resolved_seed_dir = seed_data_dir or Path(os.getenv("SEED_DATA_DIR", "data"))

        logger = configure_logger(resolved_log)

        db = CatalogDatabase(resolved_db, resolved_seed_dir / "restaurants.json")
        db.initialize()
        repository = SqliteRestaurantRepository(db)
        service = CatalogService(repo=repository, clock=resolved_clock)

        logger.info(
            "Catalog service starting (db=%s, seed=%s, time=%s)",
            resolved_db,
            resolved_seed_dir,
            resolved_clock.now().isoformat(timespec="minutes"),
        )

        app = FastAPI(title="FoodFlow Catalog Service", version="3.0.0")
        register_exception_handlers(app, logger)
        app.include_router(create_catalog_router(service, logger))
        return app


def create_app(
    *,
    db_path: Path | None = None,
    seed_data_dir: Path | None = None,
    log_path: Path | None = None,
    clock: Clock | None = None,
) -> FastAPI:
    """Factory entrypoint used by uvicorn --factory and cross-service contract tests."""
    return CatalogAppFactory.create_app(
        db_path=db_path,
        seed_data_dir=seed_data_dir,
        log_path=log_path,
        clock=clock,
    )
