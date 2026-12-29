"""Cross-service API contract tests (Optional Bonus — Owner: Furkan Ali Çetin).

Verifies all three live microservice boundaries without mocks or network sockets by
wiring each consumer's real httpx gateway directly to the provider's real FastAPI app:
  1. Ordering (HttpxCatalogGateway)  -> Catalog  (8001)
  2. Ordering (HttpxDeliveryGateway) -> Delivery (8003)
  3. Delivery (HttpxOrderingGateway) -> Ordering (8002)
  4. Full 3-service happy path across Catalog, Ordering, and Delivery together.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from services.catalog.main import create_app as create_catalog_app
from services.delivery.dal.gateways import HttpxOrderingGateway
from services.delivery.domain.errors import ConflictError as DeliveryConflictError
from services.delivery.main import create_app as create_delivery_app
from services.ordering.dal.gateways import HttpxCatalogGateway, HttpxDeliveryGateway
from services.ordering.domain.errors import (
    ConflictError as OrderingConflictError,
    NotFoundError as OrderingNotFoundError,
)
from services.ordering.main import create_app as create_ordering_app


class _FixedClock:
    def __init__(self, instant: datetime) -> None:
        self._instant = instant

    def now(self) -> datetime:
        return self._instant


class _ClientBridgeTransport(httpx.BaseTransport):
    """Forwards synchronous httpx requests directly into a FastAPI TestClient."""

    def __init__(self, client: TestClient) -> None:
        self._client = client

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        return self._client.request(
            method=request.method,
            url=request.url.raw_path.decode("ascii"),
            headers=dict(request.headers),
            content=request.content,
        )


def _bridge_http_client(client: TestClient) -> httpx.Client:
    return httpx.Client(base_url="http://testserver", transport=_ClientBridgeTransport(client))


DEMO_TIME = datetime(2026, 11, 20, 21, 30)


def test_contract_ordering_gateway_to_real_catalog_service(tmp_path: Path) -> None:
    """Contract 1: Ordering's HttpxCatalogGateway parses real Catalog responses & errors."""
    clock = _FixedClock(DEMO_TIME)
    catalog_app = create_catalog_app(
        db_path=tmp_path / "catalog.db",
        log_path=tmp_path / "catalog.log",
        clock=clock,
    )
    catalog_client = TestClient(catalog_app)

    # Owner updates R01-01 price and marks R01-04 unavailable (BR-17 live side)
    assert catalog_client.patch("/restaurants/R01/menu/R01-01", json={"price": "150.00"}).status_code == 200
    assert catalog_client.patch("/restaurants/R01/menu/R01-04", json={"available": False}).status_code == 200

    with _bridge_http_client(catalog_client) as http_client:
        gateway = HttpxCatalogGateway("http://testserver", client=http_client)

        # GET /items/{itemId}
        item = gateway.get_item_with_restaurant("R01-01")
        assert item.restaurant_id == "R01"
        assert item.restaurant_district == "Kadıköy"
        assert item.minimum_basket == Decimal("150.00")
        assert item.restaurant_open is True
        assert item.price == Decimal("150.00")
        assert item.available is True

        # GET /restaurants/{id}/menu reflects live unavailability
        menu = gateway.get_restaurant_menu("R01")
        assert menu.restaurant_id == "R01"
        by_id = {m.item_id: m for m in menu.items}
        assert by_id["R01-01"].price == Decimal("150.00")
        assert by_id["R01-04"].available is False

        # GET /restaurants/{id}/open
        assert gateway.is_restaurant_open("R01", at=DEMO_TIME) is True

        # 404 unknown item translates into Ordering NotFoundError
        with pytest.raises(OrderingNotFoundError):
            gateway.get_item_with_restaurant("R99-99")


def test_contract_ordering_gateway_to_real_delivery_service(tmp_path: Path) -> None:
    """Contract 2: Ordering's HttpxDeliveryGateway parses real Delivery /assignments responses."""
    clock = _FixedClock(DEMO_TIME)
    delivery_app = create_delivery_app(
        db_path=tmp_path / "delivery.db",
        log_path=tmp_path / "delivery.log",
        clock=clock,
    )
    delivery_client = TestClient(delivery_app)

    with _bridge_http_client(delivery_client) as http_client:
        gateway = HttpxDeliveryGateway("http://testserver", client=http_client)

        # All couriers start offline -> Delivery enqueues order and returns WAITING
        waiting = gateway.request_assignment(1001, "Kadıköy", "Kadıköy")
        assert waiting.order_id == 1001
        assert waiting.courier_id is None
        assert waiting.status == "WAITING"

        # Duplicate assignment for the same order -> 409 Conflict translated to OrderingConflictError
        with pytest.raises(OrderingConflictError):
            gateway.request_assignment(1001, "Kadıköy", "Kadıköy")

    # Bring C01 & C06 online (fresh Delivery DB with empty waiting queue)
    delivery_app2 = create_delivery_app(
        db_path=tmp_path / "delivery2.db",
        log_path=tmp_path / "delivery2.log",
        clock=clock,
    )
    delivery_client2 = TestClient(delivery_app2)
    assert delivery_client2.post("/couriers/C01/online").status_code == 200
    assert delivery_client2.post("/couriers/C06/online").status_code == 200

    with _bridge_http_client(delivery_client2) as http_client2:
        gateway2 = HttpxDeliveryGateway("http://testserver", client=http_client2)
        assigned = gateway2.request_assignment(1002, "Kadıköy", "Kadıköy")
        assert assigned.order_id == 1002
        assert assigned.courier_id == "C01"  # Tie-break by lowest courier ID (BR-15)
        assert assigned.status == "ASSIGNED"


def test_contract_delivery_gateway_to_real_ordering_and_full_3_service_flow(tmp_path: Path) -> None:
    """Contract 3 & 4: Delivery's HttpxOrderingGateway + full Catalog/Ordering/Delivery workflow."""
    clock = _FixedClock(DEMO_TIME)

    catalog_app = create_catalog_app(
        db_path=tmp_path / "catalog.db",
        log_path=tmp_path / "catalog.log",
        clock=clock,
    )
    catalog_client = TestClient(catalog_app)

    ordering_client_holder: dict[str, TestClient] = {}

    class _LazyOrderingTransport(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            return _ClientBridgeTransport(ordering_client_holder["client"]).handle_request(request)

    delivery_gateway_to_ordering = HttpxOrderingGateway(
        "http://testserver",
        transport=_LazyOrderingTransport(),
    )
    delivery_app = create_delivery_app(
        db_path=tmp_path / "delivery.db",
        log_path=tmp_path / "delivery.log",
        clock=clock,
        ordering_gateway=delivery_gateway_to_ordering,
    )
    delivery_client = TestClient(delivery_app)

    with (
        _bridge_http_client(catalog_client) as catalog_http,
        _bridge_http_client(delivery_client) as delivery_http,
    ):
        ordering_app = create_ordering_app(
            db_path=tmp_path / "ordering.db",
            log_path=tmp_path / "ordering.log",
            clock=clock,
            catalog_gateway=HttpxCatalogGateway("http://testserver", client=catalog_http),
            delivery_gateway=HttpxDeliveryGateway("http://testserver", client=delivery_http),
        )
        ordering_client = TestClient(ordering_app)
        ordering_client_holder["client"] = ordering_client

        try:
            # 1. Couriers C01 & C06 go online in Delivery
            assert delivery_client.post("/couriers/C01/online").status_code == 200
            assert delivery_client.post("/couriers/C06/online").status_code == 200

            # 2. Customer registers, adds Lahmacun x2 at R01 (Ordering -> Catalog), places order
            cust = ordering_client.post(
                "/customers",
                json={
                    "name": "Ali Yılmaz",
                    "email": "ali@example.com",
                    "district": "Kadıköy",
                    "street": "Moda Cad. 5",
                },
            )
            assert cust.status_code == 201
            cid = cust.json()["id"]

            add = ordering_client.post(f"/customers/{cid}/cart/items", json={"itemId": "R01-01", "quantity": 2})
            assert add.status_code == 200
            assert add.json()["deliveryFee"] == "29.00"

            order = ordering_client.post(f"/customers/{cid}/orders")
            assert order.status_code == 201
            oid = order.json()["id"]
            assert oid == 1001

            # 3. Owner accepts -> Ordering calls real Delivery /assignments -> assigns C01
            accepted = ordering_client.post(
                f"/orders/{oid}/accept",
                json={"prepMinutes": 20, "restaurantId": "R01"},
            )
            assert accepted.status_code == 200
            assert accepted.json()["status"] == "ACCEPTED"
            assert accepted.json()["assignedCourierId"] == "C01"

            # 4. Delivery -> Ordering contract: pickup before READY raises DeliveryConflictError (409)
            with pytest.raises(DeliveryConflictError):
                delivery_gateway_to_ordering.mark_picked_up(oid, "C01")

            # 5. Owner marks READY -> C01 picks up and delivers via Delivery (Delivery -> Ordering)
            assert ordering_client.post(f"/orders/{oid}/ready", json={"restaurantId": "R01"}).status_code == 200
            assert delivery_client.post(f"/couriers/C01/pickup/{oid}").status_code == 200

            delivered = delivery_client.post(f"/couriers/C01/deliver/{oid}")
            assert delivered.status_code == 200
            assert delivered.json()["status"] == "DELIVERED"
            assert delivered.json()["currentDistrict"] == "Kadıköy"

            # Verify final order state persisted in Ordering
            final_order = ordering_client.get(f"/orders/{oid}").json()
            assert final_order["status"] == "DELIVERED"
        finally:
            delivery_gateway_to_ordering.close()
