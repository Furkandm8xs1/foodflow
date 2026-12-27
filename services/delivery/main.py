"""Delivery service composition root (port 8003).

The ONLY place that names concrete classes (SOLID DIP, dependency injection).
Start:  uvicorn services.delivery.main:create_app --factory --port 8003

Environment variables: FOODFLOW_TIME, DB_PATH, SEED_DATA_DIR, LOG_PATH,
ORDERING_URL, HTTP_TIMEOUT_SECONDS.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI

from services.delivery.api.routes import create_delivery_router, register_error_handling
from services.delivery.dal.database import DeliveryDatabase
from services.delivery.dal.gateways import HttpxOrderingGateway
from services.delivery.dal.repositories import (
    SqliteCourierRepository,
    SqliteDistrictRepository,
    SqliteWaitingQueueRepository,
)
from services.delivery.domain.dispatcher import CourierDispatcher
from services.delivery.domain.ports import Clock, OrderingGateway
from services.delivery.domain.service import DeliveryService


class SystemClock:
    def now(self) -> datetime:
        return datetime.now()


class OffsetClock:
    """Starts at FOODFLOW_TIME and then keeps moving in real time."""

    def __init__(self, start: datetime) -> None:
        self._offset = start - datetime.now()

    def now(self) -> datetime:
        return datetime.now() + self._offset


def make_clock(foodflow_time: str | None) -> Clock:
    if foodflow_time and foodflow_time.strip():
        return OffsetClock(datetime.fromisoformat(foodflow_time.strip()))
    return SystemClock()


def configure_logger(log_path: Path) -> logging.Logger:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("foodflow.delivery")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for old in list(logger.handlers):  # re-configuring (tests) must not duplicate lines
        logger.removeHandler(old)
        old.close()
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | delivery | %(message)s"))
    logger.addHandler(handler)
    return logger


def create_app(
    *,
    db_path: Path | None = None,
    seed_data_dir: Path | None = None,
    log_path: Path | None = None,
    clock: Clock | None = None,
    ordering_gateway: OrderingGateway | None = None,
    service: DeliveryService | None = None,
) -> FastAPI:
    resolved_clock = clock or make_clock(os.getenv("FOODFLOW_TIME"))
    logger = configure_logger(log_path or Path(os.getenv("LOG_PATH", "logs/delivery.log")))

    if service is None:
        seed_dir = seed_data_dir or Path(os.getenv("SEED_DATA_DIR", "data"))
        resolved_db = db_path or Path(os.getenv("DB_PATH", "runtime/delivery/delivery.db"))
        database = DeliveryDatabase(resolved_db, seed_dir / "couriers.json", seed_dir / "districts.json")
        database.initialize()
        couriers = SqliteCourierRepository(database)
        districts = SqliteDistrictRepository(database)
        queue = SqliteWaitingQueueRepository(database)
        ordering = ordering_gateway or HttpxOrderingGateway(
            os.getenv("ORDERING_URL", "http://127.0.0.1:8002"),
            timeout=float(os.getenv("HTTP_TIMEOUT_SECONDS", "3.0")),
        )
        service = DeliveryService(
            couriers=couriers,
            queue=queue,
            districts=districts,
            dispatcher=CourierDispatcher(couriers, districts),
            ordering=ordering,
            clock=resolved_clock,
        )

    logger.info("Delivery service starting (time=%s)", resolved_clock.now().isoformat(timespec="minutes"))
    app = FastAPI(title="FoodFlow Delivery Service", version="3.0.0")
    register_error_handling(app, logger)
    app.include_router(create_delivery_router(service))
    return app
