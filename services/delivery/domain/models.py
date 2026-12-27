"""Delivery domain model (D4, Part 1a).

Two kinds of classes live here:
  * Courier        - an ENTITY with identity and rules (BR-15, BR-16).
  * everything else - frozen dataclasses: plain data carriers, no rules.
"""

from dataclasses import dataclass
from enum import StrEnum

from services.delivery.domain.errors import ConflictError, ValidationError


class Courier:
    """A delivery courier. Fields are private so that nobody can set
    ``online = False`` from outside and bypass BR-16; every change goes
    through a method that checks the rules (GRASP Information Expert)."""

    def __init__(
        self,
        courier_id: str,
        name: str,
        pin: str,
        current_district: str,
        online: bool = False,
        active_order_id: int | None = None,
    ) -> None:
        for label, value in (
            ("courier id", courier_id),
            ("name", name),
            ("pin", pin),
            ("current district", current_district),
        ):
            if not value or not value.strip():
                raise ValidationError(f"{label} must not be blank")
        if active_order_id is not None and not online:
            # A courier who is carrying an order cannot be offline.
            raise ValidationError("a courier with an active order must be online")
        self._id = courier_id
        self._name = name
        self._pin = pin
        self._current_district = current_district
        self._online = online
        self._active_order_id = active_order_id

    # ---- read-only properties (no setters on purpose) -----------------
    @property
    def id(self) -> str:
        return self._id

    @property
    def name(self) -> str:
        return self._name

    @property
    def current_district(self) -> str:
        return self._current_district

    @property
    def online(self) -> bool:
        return self._online

    @property
    def active_order_id(self) -> int | None:
        return self._active_order_id

    @property
    def is_available(self) -> bool:
        """BR-15: only an online courier WITHOUT a job can receive an order."""
        return self._online and self._active_order_id is None

    # ---- behaviour -----------------------------------------------------
    def verify_pin(self, candidate: str) -> bool:
        return self._pin == candidate

    def go_online(self) -> None:
        self._refuse_if_busy("go online")
        self._online = True

    def go_offline(self) -> None:
        self._refuse_if_busy("go offline")  # BR-16
        self._online = False

    def assign(self, order_id: int) -> None:
        if not self.is_available:
            raise ConflictError(
                f"courier {self._id} cannot take order #{order_id}: "
                "must be online and have no active job (BR-16)"
            )
        self._active_order_id = order_id

    def complete_delivery(self, destination_district: str) -> None:
        """The courier finished its job: it is now standing in the customer's
        district and is free again (BR-15 uses this location next time)."""
        if self._active_order_id is None:
            raise ConflictError(f"courier {self._id} has no active job")
        if not destination_district or not destination_district.strip():
            raise ValidationError("destination district must not be blank")
        self._current_district = destination_district
        self._active_order_id = None

    def _refuse_if_busy(self, action: str) -> None:
        if self._active_order_id is not None:
            raise ConflictError(
                f"courier {self._id} cannot {action} while delivering "
                f"order #{self._active_order_id} (BR-16)"
            )


# ---- value objects: pure data, no rules ----------------------------------
@dataclass(frozen=True)
class DeliveryJob:
    order_id: int
    courier_id: str
    restaurant_district: str
    customer_district: str | None


@dataclass(frozen=True)
class WaitingEntry:
    order_id: int
    restaurant_district: str
    customer_district: str | None


@dataclass(frozen=True)
class DeliveredOrder:
    order_id: int
    customer_district: str


class AssignmentStatus(StrEnum):
    ASSIGNED = "ASSIGNED"
    WAITING = "WAITING"


@dataclass(frozen=True)
class AssignmentResult:
    order_id: int
    courier_id: str | None
    status: AssignmentStatus


@dataclass(frozen=True)
class CourierStatus:
    courier: Courier
    assigned_order_id: int | None


@dataclass(frozen=True)
class DeliveryOutcome:
    courier: Courier
    order_id: int
    next_assigned_order_id: int | None
