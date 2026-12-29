"""Ordering service composition root (Port 8002).

Owner: Furkan Ali Çetin
SOLID DIP & Composition Root:
  - Wires OffsetClock (FOODFLOW_TIME), dedicated file logging (logs/ordering.log),
    hand-written sqlite3 OrderingDatabase + repositories, HttpxCatalogGateway &
    HttpxDeliveryGateway, OrderingService, and thin FastAPI routes.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI

from services.ordering.api.routes import create_ordering_router, register_exception_handlers
from services.ordering.dal.database import OrderingDatabase
from services.ordering.dal.gateways import HttpxCatalogGateway, HttpxDeliveryGateway
from services.ordering.dal.repositories import (
    SqliteCartRepository,
    SqliteCustomerRepository,
    SqliteDistrictRepository,
    SqliteOrderRepository,
)
from services.ordering.domain.ports import (
    CatalogGateway,
    Clock,
    DeliveryGateway,
    OrderingUseCases,
)
from services.ordering.domain.service import OrderingService


class OffsetClock:
    """Starts at FOODFLOW_TIME (if configured) and advances smoothly in real time."""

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
    logger = logging.getLogger(f"foodflow.ordering.{log_path.resolve()}")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        handler = logging.FileHandler(log_path, encoding="utf-8")
        handler.setFormatter(
            logging.Formatter("%(asctime)s | %(levelname)s | ordering | %(message)s")
        )
        logger.addHandler(handler)
    return logger


def create_app(
    *,
    db_path: Path | None = None,
    seed_data_dir: Path | None = None,
    log_path: Path | None = None,
    clock: Clock | None = None,
    catalog_gateway: CatalogGateway | None = None,
    delivery_gateway: DeliveryGateway | None = None,
    service: OrderingUseCases | None = None,
) -> FastAPI:
    """Composition root assembling Ordering's three tiers (SOLID DIP)."""
    resolved_clock = clock or OffsetClock(parse_foodflow_time(os.getenv("FOODFLOW_TIME")))
    resolved_log = log_path or Path(os.getenv("LOG_PATH", "logs/ordering.log"))
    resolved_db = db_path or Path(os.getenv("DB_PATH", "runtime/ordering/ordering.db"))
    resolved_seed_dir = seed_data_dir or Path(os.getenv("SEED_DATA_DIR", "data"))
    timeout = float(os.getenv("HTTP_TIMEOUT_SECONDS", "3.0"))

    logger = configure_logger(resolved_log)

    resolved_service: OrderingUseCases
    if service is not None:
        resolved_service = service
    else:
        db = OrderingDatabase(resolved_db, resolved_seed_dir / "districts.json")
        db.initialize()
        resolved_catalog = catalog_gateway or HttpxCatalogGateway(
            os.getenv("CATALOG_URL", "http://127.0.0.1:8001"),
            timeout_seconds=timeout,
        )
        resolved_delivery = delivery_gateway or HttpxDeliveryGateway(
            os.getenv("DELIVERY_URL", "http://127.0.0.1:8003"),
            timeout_seconds=timeout,
        )
        resolved_service = OrderingService(
            customers=SqliteCustomerRepository(db),
            carts=SqliteCartRepository(db),
            orders=SqliteOrderRepository(db),
            districts=SqliteDistrictRepository(db),
            catalog_gateway=resolved_catalog,
            delivery_gateway=resolved_delivery,
            clock=resolved_clock,
        )

    logger.info(
        "Ordering service starting (db=%s, time=%s)",
        resolved_db,
        resolved_clock.now().isoformat(timespec="minutes"),
    )

    app = FastAPI(title="FoodFlow Ordering Service", version="3.0.0")
    register_exception_handlers(app, logger)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "service": "ordering",
            "time": resolved_clock.now().isoformat(timespec="minutes"),
        }

    app.include_router(create_ordering_router(resolved_service, logger))
    return app
