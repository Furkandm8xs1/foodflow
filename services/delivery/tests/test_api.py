"""API tests with FastAPI TestClient: real service + real (temporary) SQLite,
FAKE Ordering gateway. Checks JSON shape, status codes and the log file."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.delivery.domain.errors import ServiceUnavailableError
from services.delivery.domain.models import DeliveredOrder
from services.delivery.main import create_app

DATA = Path(__file__).resolve().parents[3] / "data"


class FixedClock:
    def now(self) -> datetime:
        return datetime(2026, 12, 27, 12, 0)


class FakeOrdering:
    def __init__(self) -> None:
        self.down = False

    def _check(self) -> None:
        if self.down:
            raise ServiceUnavailableError("Ordering service is unavailable")

    def assign_courier(self, order_id, courier_id): self._check()
    def mark_picked_up(self, order_id, courier_id): self._check()

    def mark_delivered(self, order_id, courier_id):
        self._check()
        return DeliveredOrder(order_id, "Şişli")


@pytest.fixture
def env(tmp_path):
    ordering = FakeOrdering()
    app = create_app(
        db_path=tmp_path / "delivery.db",
        seed_data_dir=DATA,
        log_path=tmp_path / "delivery.log",
        clock=FixedClock(),
        ordering_gateway=ordering,
    )
    return TestClient(app), ordering, tmp_path / "delivery.log"


def test_health_and_courier_list_use_camel_case(env):
    client, _, _ = env
    assert client.get("/health").json() == {"status": "ok", "service": "delivery", "time": "2026-12-27T12:00"}
    first = client.get("/couriers").json()[0]
    assert first == {"id": "C01", "name": "Ahmet Kaya", "currentDistrict": "Kadıköy",
                     "online": False, "activeOrderId": None}


def test_login_accepts_lowercase_id_and_rejects_a_bad_pin(env):
    client, _, _ = env
    assert client.post("/couriers/login", json={"courierId": "c01", "pin": "1111"}).json()["id"] == "C01"
    bad = client.post("/couriers/login", json={"courierId": "C01", "pin": "0000"})
    assert bad.status_code == 400 and bad.json()["code"] == "VALIDATION_ERROR"
    assert client.post("/couriers/login", json={"courierId": "C99", "pin": "1"}).status_code == 404


def test_missing_field_is_400_invalid_request_not_422(env):
    client, _, _ = env
    response = client.post("/assignments", json={"orderId": 1001})
    assert response.status_code == 400 and response.json()["code"] == "INVALID_REQUEST"


def test_full_delivery_flow_over_http(env):
    client, _, _ = env
    assert client.post("/couriers/C01/online").json()["online"] is True
    body = {"orderId": 1001, "restaurantDistrict": "Kadıköy", "customerDistrict": "Şişli"}
    assert client.post("/assignments", json=body).json() == {
        "orderId": 1001, "courierId": "C01", "status": "ASSIGNED"}
    assert client.get("/couriers/C01/job").json()["activeOrderId"] == 1001
    assert client.post("/couriers/C01/pickup/1001").json()["status"] == "PICKED_UP"
    done = client.post("/couriers/C01/deliver/1001").json()
    assert done == {"courierId": "C01", "orderId": 1001, "status": "DELIVERED",
                    "currentDistrict": "Şişli", "nextAssignedOrderId": None}
    assert client.get("/couriers/C01/job").json()["activeOrderId"] is None


def test_order_without_a_free_courier_waits_then_goes_to_the_next_courier_that_comes_online(env):
    client, _, _ = env
    body = {"orderId": 1001, "restaurantDistrict": "Kadıköy"}
    assert client.post("/assignments", json=body).json()["status"] == "WAITING"
    assert client.post("/assignments", json=body).status_code == 409  # already waiting
    assert client.post("/couriers/C02/online").json()["assignedOrderId"] == 1001


def test_wrong_courier_gets_409_and_busy_courier_cannot_go_offline(env):
    client, _, _ = env
    client.post("/couriers/C01/online")
    client.post("/couriers/C02/online")
    client.post("/assignments", json={"orderId": 1001, "restaurantDistrict": "Kadıköy"})
    wrong = client.post("/couriers/C02/pickup/1001")
    assert wrong.status_code == 409 and "assigned to C01" in wrong.json()["detail"]
    assert client.post("/couriers/C01/offline").status_code == 409


def test_ordering_down_gives_503_and_keeps_the_job(env):
    client, ordering, _ = env
    client.post("/couriers/C01/online")
    client.post("/assignments", json={"orderId": 1001, "restaurantDistrict": "Kadıköy"})
    ordering.down = True
    refused = client.post("/couriers/C01/deliver/1001")
    assert refused.status_code == 503 and refused.json()["code"] == "SERVICE_UNAVAILABLE"
    assert client.get("/couriers/C01/job").json()["activeOrderId"] == 1001


def test_refusals_and_requests_are_written_to_the_log_file(env):
    client, _, log_file = env
    client.post("/couriers/C99/online")
    text = log_file.read_text(encoding="utf-8")
    assert "REFUSAL POST /couriers/C99/online -> 404" in text
    assert "REQUEST POST /couriers/C99/online -> 404" in text


def test_openapi_lists_all_delivery_endpoints(env):
    client, _, _ = env
    paths = client.get("/openapi.json").json()["paths"]
    for path in ("/health", "/couriers", "/couriers/login", "/couriers/{courier_id}/online",
                 "/couriers/{courier_id}/offline", "/assignments", "/couriers/{courier_id}/job",
                 "/couriers/{courier_id}/pickup/{order_id}", "/couriers/{courier_id}/deliver/{order_id}"):
        assert path in paths
