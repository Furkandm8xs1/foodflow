"""DAL tests against a REAL temporary SQLite file (BR-18: persistence)."""

from __future__ import annotations

from pathlib import Path

import pytest

from services.delivery.dal.database import DataAccessError, DeliveryDatabase
from services.delivery.dal.repositories import (
    SqliteCourierRepository,
    SqliteDistrictRepository,
    SqliteWaitingQueueRepository,
)
from services.delivery.domain.errors import ConflictError, ValidationError
from services.delivery.domain.models import DeliveryJob, WaitingEntry

DATA = Path(__file__).resolve().parents[3] / "data"


def open_db(tmp_path: Path) -> DeliveryDatabase:
    db = DeliveryDatabase(tmp_path / "delivery.db", DATA / "couriers.json", DATA / "districts.json")
    db.initialize()
    return db


def test_couriers_are_seeded_offline_and_without_jobs(tmp_path):
    couriers = SqliteCourierRepository(open_db(tmp_path)).find_all()
    assert len(couriers) == 6
    assert all(not c.online and c.active_order_id is None for c in couriers)


def test_job_survives_a_restart_round_trip(tmp_path):
    db = open_db(tmp_path)
    repo = SqliteCourierRepository(db)
    courier = repo.find_by_id("C01")
    courier.go_online()
    courier.assign(1001)
    repo.assign_job(courier, DeliveryJob(1001, "C01", "Kadıköy", "Şişli"))

    reopened = SqliteCourierRepository(open_db(tmp_path))  # "restart": new objects, same file
    again = reopened.find_by_id("C01")
    assert (again.online, again.active_order_id) == (True, 1001)
    assert reopened.find_job_by_order(1001) == DeliveryJob(1001, "C01", "Kadıköy", "Şişli")


def test_seeding_runs_only_once_so_runtime_changes_are_kept(tmp_path):
    db = open_db(tmp_path)
    repo = SqliteCourierRepository(db)
    courier = repo.find_by_id("C02")
    courier.go_online()
    repo.save(courier)
    db.initialize()  # a second start-up must not reset anything
    assert repo.find_by_id("C02").online is True


def test_complete_job_frees_the_courier_and_removes_the_job(tmp_path):
    repo = SqliteCourierRepository(open_db(tmp_path))
    courier = repo.find_by_id("C01")
    courier.go_online()
    courier.assign(1001)
    repo.assign_job(courier, DeliveryJob(1001, "C01", "Kadıköy", None))
    courier.complete_delivery("Şişli")
    repo.complete_job(courier, 1001)
    stored = repo.find_by_id("C01")
    assert (stored.current_district, stored.active_order_id) == ("Şişli", None)
    assert repo.find_job_by_order(1001) is None


def test_a_failed_assign_job_rolls_back_the_courier_row(tmp_path):
    repo = SqliteCourierRepository(open_db(tmp_path))
    first = repo.find_by_id("C01")
    first.go_online(); first.assign(1001)
    repo.assign_job(first, DeliveryJob(1001, "C01", "Kadıköy", None))
    second = repo.find_by_id("C02")
    second.go_online(); second.assign(1001)  # same order id -> job insert must fail
    with pytest.raises(DataAccessError):
        repo.assign_job(second, DeliveryJob(1001, "C02", "Kadıköy", None))
    assert repo.find_by_id("C02").active_order_id is None  # courier update rolled back


def test_waiting_queue_is_fifo_and_rejects_duplicates(tmp_path):
    queue = SqliteWaitingQueueRepository(open_db(tmp_path))
    queue.enqueue(WaitingEntry(1002, "Kadıköy", None))
    queue.enqueue(WaitingEntry(1001, "Şişli", "Kadıköy"))
    assert queue.peek().order_id == 1002  # oldest first, not lowest id
    with pytest.raises(ConflictError):
        queue.enqueue(WaitingEntry(1001, "Şişli", None))
    queue.remove(1002)
    assert queue.peek().order_id == 1001 and queue.contains(1001)


def test_districts_are_seeded_in_both_directions_with_a_same_district_distance(tmp_path):
    districts = SqliteDistrictRepository(open_db(tmp_path))
    assert districts.is_known_district("Kadıköy") and not districts.is_known_district("Mars")
    assert districts.distance_km("Kadıköy", "Kadıköy") == 2.0
    assert districts.distance_km("Kadıköy", "Beşiktaş") == districts.distance_km("Beşiktaş", "Kadıköy")
    with pytest.raises(ValidationError):
        districts.distance_km("Kadıköy", "Mars")


def test_corrupt_database_file_is_reported(tmp_path):
    (tmp_path / "delivery.db").write_text("this is not a sqlite file")
    with pytest.raises(DataAccessError):
        open_db(tmp_path)
