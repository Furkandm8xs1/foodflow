"""FastAPI TestClient API contract and error-mapping tests for the Ordering service.

Owner: Furkan Ali Çetin
Verifies camelCase JSON serialization, 200/201/400/404/409/503 HTTP responses,
RequestValidationError -> 400 mapping (Semih V5), OpenAPI path coverage, and
request/refusal logging to logs/ordering.log using an injected fake OrderingUseCases.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from services.ordering.domain.errors import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from services.ordering.domain.models import (
    CartLineView,
    CartSummary,
    Customer,
    DeliveryAddress,
    Order,
    OrderLine,
    OrderStatus,
)
from services.ordering.main import create_app


class _FixedClock:
    def __init__(self, instant: datetime) -> None:
        self._instant = instant

    def now(self) -> datetime:
        return self._instant


def _sample_order(status: OrderStatus = OrderStatus.PLACED, courier: str | None = None) -> Order:
    return Order(
        id=1001,
        status=status,
        customer_id=1,
        customer_email="ali@example.com",
        delivery_address=DeliveryAddress(district="Kadıköy", street="Moda Cad. 5"),
        restaurant_id="R01",
        restaurant_name="Kebapçı Mehmet",
        restaurant_district="Kadıköy",
        lines=[
            OrderLine(
                item_id="R01-01",
                item_name="Lahmacun",
                unit_price=Decimal("150.00"),
                quantity=2,
                line_total=Decimal("300.00"),
            )
        ],
        subtotal=Decimal("300.00"),
        delivery_fee=Decimal("29.00"),
        total=Decimal("329.00"),
        prep_minutes=20 if status != OrderStatus.PLACED else None,
        assigned_courier_id=courier,
    )


class _FakeOrderingService:
    """In-memory fake implementing OrderingUseCases to test the thin API tier in isolation."""

    def __init__(self) -> None:
        self.fail_accept_with_503 = False

    def register_customer(self, name: str, email: str, district: str, street: str) -> Customer:
        if district == "Mars":
            raise ValidationError("We do not deliver to 'Mars'.", code="UNKNOWN_DISTRICT")
        return Customer(
            id=1,
            name=name,
            email=email.lower(),
            address=DeliveryAddress(district=district, street=street),
        )

    def login_customer(self, email: str) -> Customer:
        if email != "ali@example.com":
            raise NotFoundError(f"No customer with e-mail '{email}'.")
        return Customer(
            id=1,
            name="Ali Yılmaz",
            email="ali@example.com",
            address=DeliveryAddress(district="Kadıköy", street="Moda Cad. 5"),
        )

    def add_cart_item(self, customer_id: int, item_id: str, quantity: int) -> CartSummary:
        if item_id == "R01-04":
            raise ConflictError("'Künefe' is currently unavailable.", code="ITEM_UNAVAILABLE")
        return CartSummary(
            customer_id=customer_id,
            restaurant_id="R01",
            restaurant_name="Kebapçı Mehmet",
            restaurant_district="Kadıköy",
            minimum_basket=Decimal("150.00"),
            lines=[
                CartLineView(
                    item_id=item_id,
                    item_name="Lahmacun",
                    unit_price=Decimal("150.00"),
                    quantity=quantity,
                    line_total=Decimal("150.00") * quantity,
                    available=True,
                )
            ],
            subtotal=Decimal("150.00") * quantity,
            delivery_fee=Decimal("29.00"),
            total=Decimal("150.00") * quantity + Decimal("29.00"),
        )

    def get_cart(self, customer_id: int) -> CartSummary:
        return CartSummary.empty(customer_id)

    def update_cart_item(self, customer_id: int, item_id: str, quantity: int) -> CartSummary:
        return self.add_cart_item(customer_id, item_id, quantity)

    def remove_cart_item(self, customer_id: int, item_id: str) -> CartSummary:
        return CartSummary.empty(customer_id)

    def clear_cart(self, customer_id: int) -> CartSummary:
        return CartSummary.empty(customer_id)

    def place_order(self, customer_id: int) -> Order:
        return _sample_order(OrderStatus.PLACED)

    def list_customer_orders(self, customer_id: int) -> list[Order]:
        return [_sample_order(OrderStatus.PLACED)]

    def get_order(self, order_id: int) -> Order:
        if order_id != 1001:
            raise NotFoundError(f"Order #{order_id} not found.")
        return _sample_order(OrderStatus.PLACED)

    def cancel_order(
        self,
        order_id: int,
        *,
        customer_id: int | None = None,
        customer_email: str | None = None,
    ) -> Order:
        return _sample_order(OrderStatus.CANCELLED)

    def list_restaurant_orders(
        self,
        restaurant_id: str,
        status: OrderStatus | None = None,
    ) -> list[Order]:
        return [_sample_order(status or OrderStatus.PLACED)]

    def accept_order(
        self,
        order_id: int,
        prep_minutes: int,
        restaurant_id: str | None = None,
    ) -> Order:
        if self.fail_accept_with_503:
            raise ServiceUnavailableError(
                "Delivery service is unavailable. Order #1001 was not accepted."
            )
        return _sample_order(OrderStatus.ACCEPTED, courier="C01")

    def reject_order(
        self,
        order_id: int,
        reason: str,
        restaurant_id: str | None = None,
    ) -> Order:
        order = _sample_order(OrderStatus.REJECTED)
        order.rejection_reason = reason
        return order

    def mark_ready(self, order_id: int, restaurant_id: str | None = None) -> Order:
        return _sample_order(OrderStatus.READY, courier="C01")

    def mark_picked_up(self, order_id: int, courier_id: str) -> Order:
        return _sample_order(OrderStatus.PICKED_UP, courier=courier_id)

    def mark_delivered(self, order_id: int, courier_id: str) -> Order:
        return _sample_order(OrderStatus.DELIVERED, courier=courier_id)

    def assign_courier(self, order_id: int, courier_id: str) -> Order:
        return _sample_order(OrderStatus.ACCEPTED, courier=courier_id)


def _client(tmp_path: Path, fake: _FakeOrderingService) -> tuple[TestClient, Path]:
    log_file = tmp_path / "ordering.log"
    app = create_app(
        db_path=tmp_path / "ordering.db",
        log_path=log_file,
        clock=_FixedClock(datetime(2026, 11, 20, 21, 30)),
        service=fake,
    )
    return TestClient(app), log_file


def test_health_and_customer_cart_order_happy_paths(tmp_path: Path) -> None:
    fake = _FakeOrderingService()
    client, log_file = _client(tmp_path, fake)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "service": "ordering", "time": "2026-11-20T21:30"}

    reg = client.post(
        "/customers",
        json={
            "name": "Ali Yılmaz",
            "email": "ali@example.com",
            "district": "Kadıköy",
            "street": "Moda Cad. 5",
        },
    )
    assert reg.status_code == 201
    assert reg.json()["id"] == 1

    added = client.post("/customers/1/cart/items", json={"itemId": "R01-01", "quantity": 2})
    assert added.status_code == 200
    cart_body = added.json()
    assert cart_body["deliveryFee"] == "29.00"
    assert cart_body["subtotal"] == "300.00"
    assert cart_body["total"] == "329.00"
    assert cart_body["lines"][0]["itemId"] == "R01-01"

    placed = client.post("/customers/1/orders")
    assert placed.status_code == 201
    assert placed.json()["id"] == 1001
    assert placed.json()["deliveryFee"] == "29.00"

    accepted = client.post("/orders/1001/accept", json={"prepMinutes": 20, "restaurantId": "R01"})
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "ACCEPTED"
    assert accepted.json()["assignedCourierId"] == "C01"

    delivered = client.post("/orders/1001/delivered", json={"courierId": "C01"})
    assert delivered.status_code == 200
    assert delivered.json()["status"] == "DELIVERED"
    assert delivered.json()["customerDistrict"] == "Kadıköy"

    log_text = log_file.read_text(encoding="utf-8")
    assert "REQUEST POST /customers" in log_text
    assert "REQUEST POST /orders/1001/accept" in log_text


def test_error_status_mapping_400_404_409_503_and_minimal_api_bodies(tmp_path: Path) -> None:
    fake = _FakeOrderingService()
    client, log_file = _client(tmp_path, fake)

    bad_district = client.post(
        "/customers",
        json={"name": "Ali", "email": "a@b.com", "district": "Mars", "street": "1"},
    )
    assert bad_district.status_code == 400
    assert bad_district.json()["code"] == "UNKNOWN_DISTRICT"

    bad_status = client.get("/restaurants/R01/orders?status=BOGUS")
    assert bad_status.status_code == 400
    assert bad_status.json()["code"] == "INVALID_STATUS"

    missing = client.get("/orders/9999")
    assert missing.status_code == 404
    assert missing.json()["code"] == "NOT_FOUND"

    unavailable = client.post("/customers/1/cart/items", json={"itemId": "R01-04", "quantity": 1})
    assert unavailable.status_code == 409
    assert unavailable.json()["code"] == "ITEM_UNAVAILABLE"

    fake.fail_accept_with_503 = True
    down = client.post("/orders/1001/accept", json={"prepMinutes": 20})
    assert down.status_code == 503
    assert down.json()["code"] == "SERVICE_UNAVAILABLE"

    # Semih V5: FastAPI RequestValidationError maps to 400 INVALID_REQUEST (not 422)
    malformed = client.post("/orders/1001/accept", json={"prepMinutes": "not-an-int"})
    assert malformed.status_code == 400
    assert malformed.json()["code"] == "INVALID_REQUEST"

    # Brief minimal API compatibility: ready & cancel work even without a JSON body
    assert client.post("/orders/1001/ready").status_code == 200
    assert client.post("/orders/1001/cancel").status_code == 200

    log_text = log_file.read_text(encoding="utf-8")
    assert "REFUSAL POST /orders/1001/accept -> 503" in log_text
    assert "REFUSAL POST /orders/1001/accept -> 400 [INVALID_REQUEST]" in log_text


def test_ordering_default_boot_and_openapi_contract_paths(tmp_path: Path) -> None:
    app = create_app(
        db_path=tmp_path / "ordering.db",
        log_path=tmp_path / "ordering.log",
        clock=_FixedClock(datetime(2026, 11, 20, 21, 30)),
    )
    client = TestClient(app)
    assert client.get("/health").status_code == 200

    paths = set(client.get("/openapi.json").json()["paths"].keys())
    expected = {
        "/health",
        "/customers",
        "/customers/login",
        "/customers/{customer_id}/cart/items",
        "/customers/{customer_id}/cart",
        "/customers/{customer_id}/cart/items/{item_id}",
        "/customers/{customer_id}/orders",
        "/orders/{order_id}",
        "/orders/{order_id}/cancel",
        "/restaurants/{restaurant_id}/orders",
        "/orders/{order_id}/accept",
        "/orders/{order_id}/reject",
        "/orders/{order_id}/ready",
        "/orders/{order_id}/picked-up",
        "/orders/{order_id}/delivered",
        "/orders/{order_id}/assign-courier",
    }
    assert expected.issubset(paths)
