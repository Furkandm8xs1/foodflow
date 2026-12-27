"""DeliveryService - GRASP Controller of the Delivery service.

Rule of thumb in every method:
    1. check local rules in memory (Courier),
    2. call Ordering (OrderingGateway),
    3. only then write to our own database.
A failure in step 2 therefore leaves delivery.db unchanged (no half-save).

No FastAPI, sqlite3 or httpx in this file (three-tier rule).
"""

from __future__ import annotations

import logging
from datetime import datetime

from services.delivery.domain.dispatcher import CourierDispatcher
from services.delivery.domain.errors import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from services.delivery.domain.models import (
    AssignmentResult,
    AssignmentStatus,
    Courier,
    CourierStatus,
    DeliveryJob,
    DeliveryOutcome,
    WaitingEntry,
)
from services.delivery.domain.ports import (
    Clock,
    CourierRepository,
    DistrictRepository,
    OrderingGateway,
    WaitingQueueRepository,
)

log = logging.getLogger("foodflow.delivery")


class DeliveryService:
    def __init__(
        self,
        couriers: CourierRepository,
        queue: WaitingQueueRepository,
        districts: DistrictRepository,
        dispatcher: CourierDispatcher,
        ordering: OrderingGateway,
        clock: Clock,
    ) -> None:
        self._couriers = couriers
        self._queue = queue
        self._districts = districts
        self._dispatcher = dispatcher
        self._ordering = ordering
        self._clock = clock

    # ------------------------------------------------------------------ reads
    def current_time(self) -> datetime:
        return self._clock.now()

    def list_couriers(self) -> list[Courier]:
        return self._couriers.find_all()

    def login(self, courier_id: str, pin: str) -> Courier:
        courier = self._require_courier(courier_id)
        if not courier.verify_pin(pin):
            raise ValidationError("wrong PIN")
        return courier

    def get_job(self, courier_id: str) -> DeliveryJob | None:
        courier = self._require_courier(courier_id)
        if courier.active_order_id is None:
            return None
        return self._couriers.find_job_by_order(courier.active_order_id)

    # ------------------------------------------------- go online / go offline
    def go_offline(self, courier_id: str) -> CourierStatus:
        courier = self._require_courier(courier_id)
        courier.go_offline()  # ConflictError while busy (BR-16)
        self._couriers.save(courier)
        return CourierStatus(courier, None)

    def go_online(self, courier_id: str) -> CourierStatus:
        courier = self._require_courier(courier_id)
        courier.go_online()  # in memory only; ConflictError while busy
        # If Ordering is down here, ServiceUnavailableError escapes BEFORE any
        # save: the courier stays offline in the database (invariant I-Q).
        assigned_order_id = self._dispatch_waiting_to(courier)
        if assigned_order_id is None:
            self._couriers.save(courier)
        return CourierStatus(courier, assigned_order_id)

    # ------------------------------------------------------------ assignment
    def assign_order(
        self,
        order_id: int,
        restaurant_district: str,
        customer_district: str | None = None,
    ) -> AssignmentResult:
        if not self._districts.is_known_district(restaurant_district):
            raise ValidationError(f"unknown district '{restaurant_district}'")
        if customer_district is not None and not self._districts.is_known_district(
            customer_district
        ):
            raise ValidationError(f"unknown district '{customer_district}'")
        if self._couriers.find_job_by_order(order_id) is not None or self._queue.contains(order_id):
            raise ConflictError(f"order #{order_id} is already assigned or waiting")

        self._serve_waiting_orders()  # older waiting orders go first (FIFO)

        courier = None
        if self._next_waiting_entry() is None:  # never overtake the queue
            courier = self._dispatcher.find_nearest_available(restaurant_district)
        if courier is None:
            self._queue.enqueue(WaitingEntry(order_id, restaurant_district, customer_district))
            return AssignmentResult(order_id, None, AssignmentStatus.WAITING)

        job = DeliveryJob(order_id, courier.id, restaurant_district, customer_district)
        courier.assign(order_id)
        self._couriers.assign_job(courier, job)
        return AssignmentResult(order_id, courier.id, AssignmentStatus.ASSIGNED)

    # ------------------------------------------------------ pick up / deliver
    def pick_up(self, courier_id: str, order_id: int) -> DeliveryJob:
        courier = self._require_courier(courier_id)
        job = self._require_own_job(courier, order_id)
        self._ordering.mark_picked_up(order_id, courier.id)  # Ordering enforces READY
        return job  # nothing changes locally: the courier keeps the job

    def deliver(self, courier_id: str, order_id: int) -> DeliveryOutcome:
        courier = self._require_courier(courier_id)
        self._require_own_job(courier, order_id)
        # Step 2: remote call first. If it fails, NOTHING was written.
        delivered = self._ordering.mark_delivered(order_id, courier.id)
        # Step 3: one atomic local write (courier row + job row).
        courier.complete_delivery(delivered.customer_district)
        self._couriers.complete_job(courier, order_id)
        # Step 4: best effort. The delivery already happened, so a failure here
        # must NOT turn the answer into an error (V1).
        next_order_id: int | None = None
        try:
            next_order_id = self._dispatch_waiting_to(courier)
        except ServiceUnavailableError:
            log.warning(
                "delivery of order #%s done, but waiting-queue sync failed "
                "(Ordering unreachable); courier %s stays free",
                order_id,
                courier.id,
            )
        return DeliveryOutcome(courier, order_id, next_order_id)

    # --------------------------------------------------------------- helpers
    def _require_courier(self, courier_id: str) -> Courier:
        courier = self._couriers.find_by_id(courier_id.strip().upper())
        if courier is None:
            raise NotFoundError(f"unknown courier '{courier_id}'")
        return courier

    def _require_own_job(self, courier: Courier, order_id: int) -> DeliveryJob:
        if courier.active_order_id == order_id:
            job = self._couriers.find_job_by_order(order_id)
            if job is not None:
                return job
        owner = self._couriers.find_job_by_order(order_id)
        if owner is not None:
            raise ConflictError(f"order #{order_id} is assigned to {owner.courier_id} (BR-16)")
        raise ConflictError(f"order #{order_id} is not assigned to a courier")

    def _next_waiting_entry(self) -> WaitingEntry | None:
        return self._queue.peek()

    def _dispatch_waiting_to(self, courier: Courier) -> int | None:
        """Give the OLDEST waiting order to `courier` (who must be free).

        Order of writes: Ordering first, then 'assign', then 'dequeue'.
        An entry that Ordering refuses (e.g. order cancelled meanwhile) or that
        is already assigned (crash between assign and dequeue) is dropped.
        ServiceUnavailableError is NOT caught here: callers decide.
        """
        while True:
            entry = self._queue.peek()
            if entry is None:
                return None
            if self._couriers.find_job_by_order(entry.order_id) is not None:
                self._queue.remove(entry.order_id)  # stale: already assigned
                continue
            try:
                self._ordering.assign_courier(entry.order_id, courier.id)
            except (ConflictError, NotFoundError, ValidationError) as refusal:
                log.warning("dropping stale queue entry #%s: %s", entry.order_id, refusal.message)
                self._queue.remove(entry.order_id)
                continue
            job = DeliveryJob(
                entry.order_id, courier.id, entry.restaurant_district, entry.customer_district
            )
            courier.assign(entry.order_id)
            self._couriers.assign_job(courier, job)  # assign first ...
            self._queue.remove(entry.order_id)  # ... dequeue second
            return entry.order_id

    def _serve_waiting_orders(self) -> None:
        """Repair step: invariant 'queue not empty => no free online courier'.
        Best effort; if Ordering is down we simply try again next time."""
        try:
            while (entry := self._queue.peek()) is not None:
                courier = self._dispatcher.find_nearest_available(entry.restaurant_district)
                if courier is None:
                    return
                if self._dispatch_waiting_to(courier) is None:
                    return
        except ServiceUnavailableError:
            log.warning("could not serve the waiting queue: Ordering unreachable")
