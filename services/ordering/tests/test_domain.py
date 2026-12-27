"""Unit tests for Ordering domain rules (BR-1..BR-14, BR-17), fake gateways, and httpx adapters.

Owner: Necip Toksöz
Tests run purely in memory with FakeCatalogGateway, FakeDeliveryGateway, FixedClock,
and httpx.MockTransport — never touching the real clock, real SQLite files, or real network.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import httpx
import pytest

from services.ordering.dal.gateways import HttpxCatalogGateway, HttpxDeliveryGateway
from services.ordering.domain.errors import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from services.ordering.domain.fee import DeliveryFeeCalculator
from services.ordering.domain.models import (
    AssignmentResult,
    Cart,
    CatalogItemSnapshot,
    CatalogMenuItem,
    CatalogMenuSnapshot,
    Customer,
    Order,
    OrderStatus,
)
from services.ordering.domain.service import OrderingService

# ---------------------------------------------------------------------------
# In-memory test doubles (SOLID DIP / Week 8)
# ---------------------------------------------------------------------------


class _FixedClock:
    def __init__(self, instant: datetime) -> None:
        self._instant = instant

    def now(self) -> datetime:
        return self._instant


class _FakeCustomerRepo:
    def __init__(self) -> None:
        self._items: dict[int, Customer] = {}
        self._next_id = 1

    def find_by_id(self, customer_id: int) -> Customer | None:
        return self._items.get(customer_id)

    def find_by_email(self, email: str) -> Customer | None:
        lower = email.strip().lower()
        for customer in self._items.values():
            if customer.email.lower() == lower:
                return customer
        return None

    def exists_by_email(self, email: str) -> bool:
        return self.find_by_email(email) is not None

    def create(self, customer: Customer) -> Customer:
        saved = Customer(
            id=self._next_id,
            name=customer.name,
            email=customer.email,
            address=customer.address,
        )
        self._items[self._next_id] = saved
        self._next_id += 1
        return saved


class _FakeCartRepo:
    def __init__(self) -> None:
        self._carts: dict[int, Cart] = {}

    def find_by_customer_id(self, customer_id: int) -> Cart | None:
        cart = self._carts.get(customer_id)
        if cart is None:
            return None
        return Cart(
            customer_id=cart.customer_id,
            restaurant_id=cart.restaurant_id,
            restaurant_name=cart.restaurant_name,
            restaurant_district=cart.restaurant_district,
            items=list(cart.items),
        )

    def save(self, cart: Cart) -> None:
        self._carts[cart.customer_id] = Cart(
            customer_id=cart.customer_id,
            restaurant_id=cart.restaurant_id,
            restaurant_name=cart.restaurant_name,
            restaurant_district=cart.restaurant_district,
            items=list(cart.items),
        )

    def clear(self, customer_id: int) -> None:
        self._carts.pop(customer_id, None)


class _FakeOrderRepo:
    def __init__(self, cart_repo: _FakeCartRepo) -> None:
        self._cart_repo = cart_repo
        self._orders: dict[int, Order] = {}
        self._next_id = 1001
        self.save_calls = 0

    def find_by_id(self, order_id: int) -> Order | None:
        return self._orders.get(order_id)

    def find_by_customer_id(self, customer_id: int) -> list[Order]:
        return [o for o in self._orders.values() if o.customer_id == customer_id]

    def find_by_restaurant_id(
        self,
        restaurant_id: str,
        status: OrderStatus | None = None,
    ) -> list[Order]:
        wanted = restaurant_id.strip().upper()
        result = [o for o in self._orders.values() if o.restaurant_id.upper() == wanted]
        if status is not None:
            result = [o for o in result if o.status == status]
        return result

    def next_order_id(self) -> int:
        order_id = self._next_id
        self._next_id += 1
        return order_id

    def save(self, order: Order) -> None:
        self.save_calls += 1
        self._orders[order.id] = order

    def save_order_and_clear_cart(self, order: Order, customer_id: int) -> None:
        self.save(order)
        self._cart_repo.clear(customer_id)


class _FakeDistrictRepo:
    def __init__(self) -> None:
        self._canonical = {
            "kadikoy": "Kadıköy",
            "kadıköy": "Kadıköy",
            "uskudar": "Üsküdar",
            "üsküdar": "Üsküdar",
            "besiktas": "Beşiktaş",
            "beşiktaş": "Beşiktaş",
        }
        self._distances = {
            ("Kadıköy", "Kadıköy"): 2.0,
            ("Üsküdar", "Kadıköy"): 5.2,
            ("Kadıköy", "Üsküdar"): 5.2,
            ("Beşiktaş", "Kadıköy"): 9.5,
            ("Kadıköy", "Beşiktaş"): 9.5,
        }

    def is_known_district(self, name: str) -> bool:
        return self.canonical_name(name) is not None

    def canonical_name(self, name: str) -> str | None:
        return self._canonical.get(name.strip().lower())

    def distance_km(self, from_district: str, to_district: str) -> float:
        src = self.canonical_name(from_district)
        dst = self.canonical_name(to_district)
        if src is None or dst is None:
            raise ValidationError("Unknown district.")
        return self._distances[(src, dst)]


class _FakeCatalogGateway:
    def __init__(self) -> None:
        self.down = False
        self.r01_open = True
        self.r02_open = True
        self.items: dict[str, CatalogItemSnapshot] = {
            "R01-01": CatalogItemSnapshot(
                restaurant_id="R01",
                restaurant_name="Kebapçı Mehmet",
                restaurant_district="Kadıköy",
                minimum_basket=Decimal("150.00"),
                restaurant_open=True,
                item_id="R01-01",
                item_name="Lahmacun",
                category="Main",
                price=Decimal("150.00"),
                available=True,
            ),
            "R01-04": CatalogItemSnapshot(
                restaurant_id="R01",
                restaurant_name="Kebapçı Mehmet",
                restaurant_district="Kadıköy",
                minimum_basket=Decimal("150.00"),
                restaurant_open=True,
                item_id="R01-04",
                item_name="Künefe",
                category="Dessert",
                price=Decimal("110.00"),
                available=False,
            ),
            "R01-05": CatalogItemSnapshot(
                restaurant_id="R01",
                restaurant_name="Kebapçı Mehmet",
                restaurant_district="Kadıköy",
                minimum_basket=Decimal("150.00"),
                restaurant_open=True,
                item_id="R01-05",
                item_name="Ayran",
                category="Drink",
                price=Decimal("40.00"),
                available=True,
            ),
            "R02-01": CatalogItemSnapshot(
                restaurant_id="R02",
                restaurant_name="Pizzeria Napoli",
                restaurant_district="Beşiktaş",
                minimum_basket=Decimal("200.00"),
                restaurant_open=True,
                item_id="R02-01",
                item_name="Margherita",
                category="Pizza",
                price=Decimal("220.00"),
                available=True,
            ),
        }

    def set_price(self, item_id: str, new_price: Decimal) -> None:
        old = self.items[item_id]
        self.items[item_id] = CatalogItemSnapshot(
            restaurant_id=old.restaurant_id,
            restaurant_name=old.restaurant_name,
            restaurant_district=old.restaurant_district,
            minimum_basket=old.minimum_basket,
            restaurant_open=old.restaurant_open,
            item_id=old.item_id,
            item_name=old.item_name,
            category=old.category,
            price=new_price,
            available=old.available,
        )

    def set_available(self, item_id: str, available: bool) -> None:
        old = self.items[item_id]
        self.items[item_id] = CatalogItemSnapshot(
            restaurant_id=old.restaurant_id,
            restaurant_name=old.restaurant_name,
            restaurant_district=old.restaurant_district,
            minimum_basket=old.minimum_basket,
            restaurant_open=old.restaurant_open,
            item_id=old.item_id,
            item_name=old.item_name,
            category=old.category,
            price=old.price,
            available=available,
        )

    def get_item_with_restaurant(self, item_id: str) -> CatalogItemSnapshot:
        if self.down:
            raise ServiceUnavailableError("Catalog service is unavailable.")
        snap = self.items.get(item_id.strip().upper())
        if snap is None:
            raise NotFoundError(f"Unknown menu item '{item_id}'.")
        is_open = self.r01_open if snap.restaurant_id == "R01" else self.r02_open
        return CatalogItemSnapshot(
            restaurant_id=snap.restaurant_id,
            restaurant_name=snap.restaurant_name,
            restaurant_district=snap.restaurant_district,
            minimum_basket=snap.minimum_basket,
            restaurant_open=is_open,
            item_id=snap.item_id,
            item_name=snap.item_name,
            category=snap.category,
            price=snap.price,
            available=snap.available,
        )

    def get_restaurant_menu(self, restaurant_id: str) -> CatalogMenuSnapshot:
        if self.down:
            raise ServiceUnavailableError("Catalog service is unavailable.")
        rid = restaurant_id.strip().upper()
        matching = [s for s in self.items.values() if s.restaurant_id == rid]
        if not matching:
            raise NotFoundError(f"Unknown restaurant '{restaurant_id}'.")
        first = matching[0]
        is_open = self.r01_open if rid == "R01" else self.r02_open
        return CatalogMenuSnapshot(
            restaurant_id=first.restaurant_id,
            restaurant_name=first.restaurant_name,
            restaurant_district=first.restaurant_district,
            minimum_basket=first.minimum_basket,
            restaurant_open=is_open,
            items=[
                CatalogMenuItem(
                    item_id=s.item_id,
                    name=s.item_name,
                    category=s.category,
                    price=s.price,
                    available=s.available,
                )
                for s in matching
            ],
        )

    def is_restaurant_open(self, restaurant_id: str, at: datetime | None = None) -> bool:
        if self.down:
            raise ServiceUnavailableError("Catalog service is unavailable.")
        return self.r01_open if restaurant_id.strip().upper() == "R01" else self.r02_open


class _FakeDeliveryGateway:
    def __init__(self) -> None:
        self.down = False
        self.next_courier: str | None = "C01"
        self.calls: list[tuple[int, str, str]] = []

    def request_assignment(
        self,
        order_id: int,
        restaurant_district: str,
        customer_district: str,
    ) -> AssignmentResult:
        self.calls.append((order_id, restaurant_district, customer_district))
        if self.down:
            raise ServiceUnavailableError("Delivery service is unavailable.")
        if self.next_courier is None:
            return AssignmentResult(order_id=order_id, courier_id=None, status="WAITING")
        return AssignmentResult(order_id=order_id, courier_id=self.next_courier, status="ASSIGNED")


def _build_service() -> tuple[
    OrderingService,
    _FakeCustomerRepo,
    _FakeCartRepo,
    _FakeOrderRepo,
    _FakeCatalogGateway,
    _FakeDeliveryGateway,
]:
    customers = _FakeCustomerRepo()
    carts = _FakeCartRepo()
    orders = _FakeOrderRepo(carts)
    districts = _FakeDistrictRepo()
    catalog = _FakeCatalogGateway()
    delivery = _FakeDeliveryGateway()
    clock = _FixedClock(datetime(2026, 11, 20, 21, 30))
    service = OrderingService(
        customers=customers,
        carts=carts,
        orders=orders,
        districts=districts,
        catalog_gateway=catalog,
        delivery_gateway=delivery,
        clock=clock,
    )
    return service, customers, carts, orders, catalog, delivery


# ---------------------------------------------------------------------------
# BR-12: DeliveryFeeCalculator worked examples
# ---------------------------------------------------------------------------


def test_delivery_fee_matches_brief_worked_examples_BR12() -> None:
    calc = DeliveryFeeCalculator(_FakeDistrictRepo())
    assert calc.calculate_fee("Kadıköy", "Kadıköy") == Decimal("29.00")
    assert calc.calculate_fee("Üsküdar", "Kadıköy") == Decimal("57.00")
    assert calc.calculate_fee("Beşiktaş", "Kadıköy") == Decimal("85.00")
    with pytest.raises(ValidationError):
        DeliveryFeeCalculator.started_kilometres(0.0)


# ---------------------------------------------------------------------------
# F1, BR-4, BR-8: Customer registration & login
# ---------------------------------------------------------------------------


def test_customer_registration_validates_email_district_and_uniqueness_BR4_BR8() -> None:
    service, *_ = _build_service()

    with pytest.raises(ValidationError):
        service.register_customer("Ali", "ali@example.com", "Ankara", "Kızılay 1")
    with pytest.raises(ValidationError):
        service.register_customer("Ali", "invalid-email", "Kadıköy", "Moda 5")

    ali = service.register_customer("Ali Yılmaz", "ALI@Example.com", "kadikoy", "Moda Cad. 5")
    assert ali.id == 1
    assert ali.email == "ali@example.com"
    assert ali.address.district == "Kadıköy"

    with pytest.raises(ConflictError):
        service.register_customer("Other", "ali@example.com", "Kadıköy", "Street 2")

    assert service.login_customer("ALI@EXAMPLE.COM").id == 1
    with pytest.raises(NotFoundError):
        service.login_customer("nobody@example.com")


# ---------------------------------------------------------------------------
# F5-F7, BR-1..7, BR-10, BR-11, BR-17: Cart & Place Order with FakeCatalogGateway
# ---------------------------------------------------------------------------


def test_cart_enforces_quantity_single_restaurant_open_hours_and_availability() -> None:
    service, _, _, _, catalog, _ = _build_service()
    ali = service.register_customer("Ali", "ali@example.com", "Kadıköy", "Moda 5")
    assert ali.id is not None

    with pytest.raises(ValidationError):
        service.add_cart_item(ali.id, "R01-01", 0)
    with pytest.raises(ValidationError):
        service.add_cart_item(ali.id, "R01-01", 21)

    # BR-17: unavailable item refused
    with pytest.raises(ConflictError):
        service.add_cart_item(ali.id, "R01-04", 1)

    # BR-10: closed restaurant refused
    catalog.r01_open = False
    with pytest.raises(ConflictError):
        service.add_cart_item(ali.id, "R01-01", 1)
    catalog.r01_open = True

    # BR-3: adding same item merges quantities; BR-2: second restaurant refused
    summary = service.add_cart_item(ali.id, "R01-01", 1)
    assert summary.subtotal == Decimal("150.00")
    assert summary.delivery_fee == Decimal("29.00")
    assert summary.total == Decimal("179.00")

    summary = service.add_cart_item(ali.id, "R01-01", 2)
    assert summary.lines[0].quantity == 3
    with pytest.raises(ConflictError):
        service.add_cart_item(ali.id, "R02-01", 1)

    # Removing the last item frees the cart for another restaurant
    empty = service.remove_cart_item(ali.id, "R01-01")
    assert empty.lines == []
    pizza = service.add_cart_item(ali.id, "R02-01", 1)
    assert pizza.restaurant_id == "R02"
    assert pizza.delivery_fee == Decimal("85.00")


def test_place_order_checks_minimum_basket_availability_snapshot_and_catalog_503() -> None:
    service, _, carts, orders, catalog, _ = _build_service()
    ali = service.register_customer("Ali", "ali@example.com", "Kadıköy", "Moda 5")
    assert ali.id is not None

    # BR-11: below minimum basket (40.00 < 150.00) refused without consuming order ID
    service.add_cart_item(ali.id, "R01-05", 1)
    with pytest.raises(ValidationError):
        service.place_order(ali.id)

    # Exact minimum basket (150.00) succeeds after adding Lahmacun and removing Ayran
    service.add_cart_item(ali.id, "R01-01", 1)
    service.remove_cart_item(ali.id, "R01-05")

    # BR-17: item becoming unavailable blocks checkout until removed
    catalog.set_available("R01-01", False)
    with pytest.raises(ConflictError):
        service.place_order(ali.id)
    catalog.set_available("R01-01", True)

    # Catalog down (503) leaves cart untouched and creates no order
    catalog.down = True
    with pytest.raises(ServiceUnavailableError):
        service.place_order(ali.id)
    assert orders.find_by_customer_id(ali.id) == []
    assert carts.find_by_customer_id(ali.id) is not None
    catalog.down = False

    placed = service.place_order(ali.id)
    assert placed.id == 1001
    assert placed.status == OrderStatus.PLACED
    assert placed.subtotal == Decimal("150.00")
    assert placed.delivery_fee == Decimal("29.00")
    assert placed.total == Decimal("179.00")
    assert carts.find_by_customer_id(ali.id) is None

    # BR-7 & BR-17: later Catalog price edit never alters the placed order snapshot
    catalog.set_price("R01-01", Decimal("250.00"))
    assert orders.find_by_id(1001) is not None
    assert orders.find_by_id(1001).lines[0].unit_price == Decimal("150.00")
    assert orders.find_by_id(1001).total == Decimal("179.00")


# ---------------------------------------------------------------------------
# BR-13, BR-14, BR-15, Demo Step 6 (503 no-half-save): Order Lifecycle & DeliveryGateway
# ---------------------------------------------------------------------------


def test_accept_order_refuses_delivery_503_without_half_saving_DemoStep6() -> None:
    service, _, _, orders, _, delivery = _build_service()
    ali = service.register_customer("Ali", "ali@example.com", "Kadıköy", "Moda 5")
    assert ali.id is not None
    service.add_cart_item(ali.id, "R01-01", 1)
    order = service.place_order(ali.id)
    saves_before = orders.save_calls

    # BR-13 invalid prepMinutes (4 and 91) refused locally BEFORE calling Delivery
    with pytest.raises(ValidationError):
        service.accept_order(order.id, 4, restaurant_id="R01")
    with pytest.raises(ValidationError):
        service.accept_order(order.id, 91, restaurant_id="R01")
    assert delivery.calls == []

    # Demo Step 6: Delivery is stopped -> 503 raised and order stays PLACED (zero DB writes)
    delivery.down = True
    with pytest.raises(ServiceUnavailableError):
        service.accept_order(order.id, 20, restaurant_id="R01")
    assert orders.save_calls == saves_before
    stored = orders.find_by_id(order.id)
    assert stored is not None
    assert stored.status == OrderStatus.PLACED
    assert stored.prep_minutes is None
    assert stored.assigned_courier_id is None

    # Once Delivery is back, owner retries and order transitions cleanly to ACCEPTED + C01
    delivery.down = False
    accepted = service.accept_order(order.id, 20, restaurant_id="R01")
    assert accepted.status == OrderStatus.ACCEPTED
    assert accepted.prep_minutes == 20
    assert accepted.assigned_courier_id == "C01"


def test_order_state_machine_transitions_cancel_reject_and_late_fifo_assign_BR13_BR14() -> None:
    service, _, _, _, _, delivery = _build_service()
    ali = service.register_customer("Ali", "ali@example.com", "Kadıköy", "Moda 5")
    veli = service.register_customer("Veli", "veli@example.com", "Kadıköy", "Moda 9")
    assert ali.id is not None and veli.id is not None

    # Order 1: Waiting queue (no free courier), marked READY, then late FIFO courier assigned -> DELIVERED
    service.add_cart_item(ali.id, "R01-01", 1)
    order1 = service.place_order(ali.id)

    delivery.next_courier = None
    accepted = service.accept_order(order1.id, 5, restaurant_id="R01")
    assert accepted.assigned_courier_id is None

    # Cannot cancel after ACCEPTED (BR-13)
    with pytest.raises(ConflictError):
        service.cancel_order(order1.id, customer_id=ali.id)

    service.mark_ready(order1.id, restaurant_id="R01")
    service.assign_courier(order1.id, "C01")

    # Wrong courier cannot pick up (BR-16)
    with pytest.raises(ValidationError):
        service.mark_picked_up(order1.id, "C06")

    service.mark_picked_up(order1.id, "C01")
    delivered = service.mark_delivered(order1.id, "C01")
    assert delivered.status == OrderStatus.DELIVERED
    assert delivered.status.is_terminal

    # Terminal state refuses further transitions (BR-14)
    with pytest.raises(ConflictError):
        service.mark_ready(order1.id, restaurant_id="R01")

    # Order 2: Reject with blank reason refused; valid reason -> REJECTED
    service.add_cart_item(ali.id, "R01-01", 1)
    order2 = service.place_order(ali.id)
    with pytest.raises(ValidationError):
        service.reject_order(order2.id, "   ", restaurant_id="R01")
    rejected = service.reject_order(order2.id, "Out of ingredients", restaurant_id="R01")
    assert rejected.status == OrderStatus.REJECTED
    assert rejected.rejection_reason == "Out of ingredients"

    # Order 3: Customer can cancel own PLACED order, not someone else's (BR-13)
    service.add_cart_item(ali.id, "R01-01", 1)
    order3 = service.place_order(ali.id)
    with pytest.raises(ValidationError):
        service.cancel_order(order3.id, customer_id=veli.id)
    cancelled = service.cancel_order(order3.id, customer_id=ali.id)
    assert cancelled.status == OrderStatus.CANCELLED


# ---------------------------------------------------------------------------
# HttpxCatalogGateway (bounded GET retry) & HttpxDeliveryGateway (no POST retry)
# ---------------------------------------------------------------------------


def test_httpx_catalog_gateway_retries_transient_get_error_and_maps_404() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if request.url.path == "/items/R99-99":
            return httpx.Response(404, json={"detail": "Item not found", "code": "NOT_FOUND"})
        if attempts == 1:
            raise httpx.ConnectError("transient failure")
        return httpx.Response(
            200,
            json={
                "restaurantId": "R01",
                "restaurantName": "Kebapçı Mehmet",
                "restaurantDistrict": "Kadıköy",
                "minimumBasket": "150.00",
                "open": True,
                "item": {
                    "id": "R01-01",
                    "name": "Lahmacun",
                    "category": "Main",
                    "price": "150.00",
                    "available": True,
                },
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://catalog")
    gateway = HttpxCatalogGateway(
        "http://catalog",
        timeout_seconds=1.0,
        max_retries=2,
        retry_delays=(0.0, 0.0),
        client=client,
    )

    snap = gateway.get_item_with_restaurant("R01-01")
    assert attempts == 2
    assert snap.item_name == "Lahmacun"
    assert snap.price == Decimal("150.00")

    with pytest.raises(NotFoundError):
        gateway.get_item_with_restaurant("R99-99")


def test_httpx_delivery_gateway_never_retries_post_and_raises_503() -> None:
    attempts = 0

    def failing_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ConnectError("Delivery stopped")

    failing_client = httpx.Client(
        transport=httpx.MockTransport(failing_handler),
        base_url="http://delivery",
    )
    gateway = HttpxDeliveryGateway("http://delivery", timeout_seconds=1.0, client=failing_client)

    with pytest.raises(ServiceUnavailableError):
        gateway.request_assignment(1001, "Kadıköy", "Kadıköy")
    assert attempts == 1

    def ok_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"orderId": 1001, "courierId": "C01", "status": "ASSIGNED"},
        )

    ok_client = httpx.Client(transport=httpx.MockTransport(ok_handler), base_url="http://delivery")
    ok_gateway = HttpxDeliveryGateway("http://delivery", timeout_seconds=1.0, client=ok_client)
    res = ok_gateway.request_assignment(1001, "Kadıköy", "Kadıköy")
    assert res == AssignmentResult(order_id=1001, courier_id="C01", status="ASSIGNED")
