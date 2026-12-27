"""Ports of the Delivery domain (SOLID DIP).

The DOMAIN owns these interfaces; the dal tier implements them. They are
`typing.Protocol` classes: a class satisfies one just by having the same
methods (no `implements` keyword in Python). Unit tests pass fakes instead.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from services.delivery.domain.models import (
    Courier,
    DeliveredOrder,
    DeliveryJob,
    WaitingEntry,
)


class Clock(Protocol):
    def now(self) -> datetime: ...


class CourierRepository(Protocol):
    def find_by_id(self, courier_id: str) -> Courier | None: ...
    def find_all(self) -> list[Courier]: ...
    def find_job_by_order(self, order_id: int) -> DeliveryJob | None: ...
    def save(self, courier: Courier) -> None: ...
    def assign_job(self, courier: Courier, job: DeliveryJob) -> None:
        """Persist the courier row AND the job row in ONE atomic step."""
        ...

    def complete_job(self, courier: Courier, order_id: int) -> None:
        """Persist the courier row AND remove the job row in ONE atomic step."""
        ...


class WaitingQueueRepository(Protocol):
    def enqueue(self, entry: WaitingEntry) -> None: ...
    def peek(self) -> WaitingEntry | None:
        """Oldest entry (FIFO, BR-15) or None."""
        ...

    def remove(self, order_id: int) -> None: ...
    def contains(self, order_id: int) -> bool: ...


class DistrictRepository(Protocol):
    def is_known_district(self, name: str) -> bool: ...
    def distance_km(self, from_district: str, to_district: str) -> float: ...


class OrderingGateway(Protocol):
    """Calls to the Ordering service (port 8002). Failures arrive as domain
    errors: ServiceUnavailableError (503) or Ordering's own refusal."""

    def assign_courier(self, order_id: int, courier_id: str) -> None: ...
    def mark_picked_up(self, order_id: int, courier_id: str) -> None: ...
    def mark_delivered(self, order_id: int, courier_id: str) -> DeliveredOrder: ...
