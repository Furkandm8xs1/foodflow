"""Domain tests: DeliveryService and CourierDispatcher with FAKE ports.

No database, no HTTP: the fakes below replace the repositories and the
OrderingGateway (this is what the domain-owned Protocols make possible).
"""

from __future__ import annotations

import copy
from datetime import datetime

import pytest

from services.delivery.domain.dispatcher import CourierDispatcher
from services.delivery.domain.errors import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from services.delivery.domain.models import (
    AssignmentStatus,
    Courier,
    DeliveredOrder,
    DeliveryJob,
    WaitingEntry,
)
from services.delivery.domain.service import DeliveryService

# distances (km) between the districts used in these tests
_KM = {("A", "A"): 2.0, ("B", "B"): 2.0, ("C", "C"): 2.0,
       ("A", "B"): 5.0, ("A", "C"): 9.0, ("B", "C"): 4.0}


class FakeDistricts:
    def is_known_district(self, name: str) -> bool:
        return name in {"A", "B", "C"}

    def distance_km(self, from_district: str, to_district: str) -> float:
        return _KM.get((from_district, to_district)) or _KM[(to_district, from_district)]


class FakeCouriers:
    """Like the real SQLite repository, it hands out COPIES: a change made in
    memory is only 'stored' when the service calls save / assign_job / complete_job."""

    def __init__(self, couriers: list[Courier]) -> None:
        self.by_id = {c.id: copy.copy(c) for c in couriers}
        self.jobs: dict[int, DeliveryJob] = {}

    def find_by_id(self, courier_id):
        stored = self.by_id.get(courier_id)
        return copy.copy(stored) if stored else None

    def find_all(self): return [copy.copy(c) for _, c in sorted(self.by_id.items())]
    def find_job_by_order(self, order_id): return self.jobs.get(order_id)
    def save(self, courier): self.by_id[courier.id] = copy.copy(courier)

    def assign_job(self, courier, job):
        self.by_id[courier.id] = copy.copy(courier)
        self.jobs[job.order_id] = job

    def complete_job(self, courier, order_id):
        self.by_id[courier.id] = copy.copy(courier)
        self.jobs.pop(order_id, None)


class FakeQueue:
    def __init__(self) -> None:
        self.items: list[WaitingEntry] = []

    def enqueue(self, entry): self.items.append(entry)
    def peek(self): return self.items[0] if self.items else None
    def remove(self, order_id): self.items = [e for e in self.items if e.order_id != order_id]
    def contains(self, order_id): return any(e.order_id == order_id for e in self.items)


class FakeOrdering:
    """Records calls; can be told to be down or to refuse an order."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, int, str]] = []
        self.down_for: set[str] = set()
        self.refuse_assign: set[int] = set()
        self.customer_district = "B"

    def _maybe_down(self, name: str) -> None:
        if name in self.down_for:
            raise ServiceUnavailableError("Ordering service is unavailable")

    def assign_courier(self, order_id, courier_id):
        self._maybe_down("assign_courier")
        if order_id in self.refuse_assign:
            raise ConflictError(f"order #{order_id} was cancelled")
        self.calls.append(("assign_courier", order_id, courier_id))

    def mark_picked_up(self, order_id, courier_id):
        self._maybe_down("mark_picked_up")
        self.calls.append(("mark_picked_up", order_id, courier_id))

    def mark_delivered(self, order_id, courier_id):
        self._maybe_down("mark_delivered")
        self.calls.append(("mark_delivered", order_id, courier_id))
        return DeliveredOrder(order_id, self.customer_district)


class FixedClock:
    def now(self) -> datetime:
        return datetime(2026, 12, 27, 12, 0)


def build(*couriers: Courier):
    repo, queue, ordering = FakeCouriers(list(couriers)), FakeQueue(), FakeOrdering()
    districts = FakeDistricts()
    service = DeliveryService(repo, queue, districts, CourierDispatcher(repo, districts), ordering, FixedClock())
    return service, repo, queue, ordering


def courier(cid: str, district: str, online: bool = True, job: int | None = None) -> Courier:
    return Courier(cid, f"name-{cid}", "1111", district, online=online, active_order_id=job)


# --------------------------------------------------------------- dispatcher
def test_dispatcher_picks_the_nearest_online_free_courier():
    repo = FakeCouriers([courier("C01", "C"), courier("C02", "B")])
    assert CourierDispatcher(repo, FakeDistricts()).find_nearest_available("A").id == "C02"


def test_dispatcher_breaks_a_distance_tie_with_the_lowest_id():
    repo = FakeCouriers([courier("C02", "B"), courier("C01", "B")])
    assert CourierDispatcher(repo, FakeDistricts()).find_nearest_available("A").id == "C01"


def test_dispatcher_ignores_offline_and_busy_couriers():
    repo = FakeCouriers([courier("C01", "A", online=False), courier("C02", "A", job=9)])
    assert CourierDispatcher(repo, FakeDistricts()).find_nearest_available("A") is None


# ------------------------------------------------------------ assign_order
def test_assign_order_gives_the_job_to_the_nearest_courier():
    service, repo, queue, _ = build(courier("C01", "C"), courier("C02", "B"))
    result = service.assign_order(1001, "A", "B")
    assert (result.courier_id, result.status) == ("C02", AssignmentStatus.ASSIGNED)
    assert repo.by_id["C02"].active_order_id == 1001
    assert repo.jobs[1001].courier_id == "C02"


def test_assign_order_without_a_free_courier_queues_the_order():
    service, _, queue, _ = build(courier("C01", "A", online=False))
    result = service.assign_order(1001, "A")
    assert (result.courier_id, result.status) == (None, AssignmentStatus.WAITING)
    assert queue.contains(1001)


def test_assign_order_rejects_unknown_district_and_duplicates():
    service, *_ = build(courier("C01", "A"))
    with pytest.raises(ValidationError):
        service.assign_order(1001, "Atlantis")
    service.assign_order(1001, "A")
    with pytest.raises(ConflictError):
        service.assign_order(1001, "A")


def test_a_new_order_never_overtakes_the_waiting_queue():  # FIFO (BR-15)
    service, repo, queue, ordering = build(courier("C01", "A"))
    queue.enqueue(WaitingEntry(1000, "A", None))
    ordering.down_for.add("assign_courier")  # the repair step cannot run
    result = service.assign_order(1001, "A")
    assert result.status == AssignmentStatus.WAITING
    assert [e.order_id for e in queue.items] == [1000, 1001]
    assert repo.by_id["C01"].is_available  # still free, still waiting for order 1000


# ----------------------------------------------------------------- go online
def test_go_online_takes_the_oldest_waiting_order():
    service, repo, queue, ordering = build(courier("C01", "A", online=False))
    queue.enqueue(WaitingEntry(1000, "A", None))
    queue.enqueue(WaitingEntry(1001, "A", None))
    status = service.go_online("c01")
    assert status.assigned_order_id == 1000
    assert [e.order_id for e in queue.items] == [1001]
    assert ("assign_courier", 1000, "C01") in ordering.calls


def test_go_online_with_ordering_down_keeps_courier_offline_and_queue_intact():  # V4
    service, repo, queue, ordering = build(courier("C01", "A", online=False))
    queue.enqueue(WaitingEntry(1000, "A", None))
    ordering.down_for.add("assign_courier")
    with pytest.raises(ServiceUnavailableError):
        service.go_online("C01")
    assert repo.by_id["C01"].online is False
    assert queue.contains(1000)


def test_go_online_drops_a_stale_queue_entry_and_tries_the_next():
    service, _, queue, ordering = build(courier("C01", "A", online=False))
    queue.enqueue(WaitingEntry(1000, "A", None))
    queue.enqueue(WaitingEntry(1001, "A", None))
    ordering.refuse_assign.add(1000)  # e.g. cancelled while waiting
    assert service.go_online("C01").assigned_order_id == 1001
    assert queue.items == []


def test_busy_courier_cannot_go_offline():  # BR-16
    service, *_ = build(courier("C01", "A", job=1001))
    with pytest.raises(ConflictError):
        service.go_offline("C01")


# ------------------------------------------------------------ pickup/deliver
def test_pick_up_by_the_wrong_courier_is_a_conflict_that_names_the_owner():
    service, repo, _, ordering = build(courier("C01", "A"), courier("C02", "A"))
    service.assign_order(1001, "A")  # -> C01
    with pytest.raises(ConflictError, match="assigned to C01"):
        service.pick_up("C02", 1001)
    assert ordering.calls == []  # Ordering was never bothered


def test_unknown_courier_is_not_found_and_wrong_pin_is_a_validation_error():
    service, *_ = build(courier("C01", "A"))
    with pytest.raises(NotFoundError):
        service.pick_up("C99", 1001)
    with pytest.raises(ValidationError):
        service.login("C01", "0000")


def test_deliver_moves_the_courier_and_frees_it():
    service, repo, _, ordering = build(courier("C01", "A"))
    service.assign_order(1001, "A")
    service.pick_up("C01", 1001)
    outcome = service.deliver("C01", 1001)
    assert outcome.courier.current_district == "B"  # Ordering's customerDistrict is authoritative (V3)
    assert outcome.next_assigned_order_id is None
    assert repo.by_id["C01"].is_available and 1001 not in repo.jobs


def test_deliver_hands_the_next_waiting_order_to_the_free_courier():
    service, _, queue, _ = build(courier("C01", "A"))
    service.assign_order(1001, "A")
    service.assign_order(1002, "A")  # waits
    outcome = service.deliver("C01", 1001)
    assert outcome.next_assigned_order_id == 1002
    assert queue.items == []


def test_deliver_with_ordering_down_writes_nothing():  # remote call before local write
    service, repo, _, ordering = build(courier("C01", "A"))
    service.assign_order(1001, "A")
    ordering.down_for.add("mark_delivered")
    with pytest.raises(ServiceUnavailableError):
        service.deliver("C01", 1001)
    assert repo.by_id["C01"].active_order_id == 1001 and 1001 in repo.jobs


def test_deliver_succeeds_even_if_the_queue_sync_fails():  # V1
    service, repo, queue, ordering = build(courier("C01", "A"))
    service.assign_order(1001, "A")
    service.assign_order(1002, "A")  # waits
    ordering.down_for.add("assign_courier")
    outcome = service.deliver("C01", 1001)
    assert outcome.next_assigned_order_id is None
    assert repo.by_id["C01"].is_available
    assert queue.contains(1002)  # nothing lost; repaired by the next dispatch
