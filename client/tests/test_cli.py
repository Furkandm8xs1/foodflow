"""Tests of the console client with a fake HTTP layer (httpx.MockTransport).

No service is started: each test tells the fake which answer to give for a
method + path, and checks what the client printed and which requests it sent.
"""

from __future__ import annotations

from typing import Any

import httpx

from client.api_client import ApiError, FoodFlowApi
from client.cli import ConsoleClient, parse_options

CATALOG = "http://catalog.test"
ORDERING = "http://ordering.test"
DELIVERY = "http://delivery.test"

CUSTOMER = {"id": 1, "name": "Ali Yılmaz", "email": "ali@example.com", "district": "Kadıköy", "street": "Moda Cad. 5"}

ORDER = {
    "id": 1001,
    "status": "ACCEPTED",
    "customerId": 1,
    "customerEmail": "ali@example.com",
    "customerDistrict": "Kadıköy",
    "deliveryStreet": "Moda Cad. 5",
    "restaurantId": "R01",
    "restaurantName": "Kebapçı Mehmet",
    "restaurantDistrict": "Kadıköy",
    "lines": [{"itemId": "R01-01", "itemName": "Lahmacun", "unitPrice": "150.00", "quantity": 1, "lineTotal": "150.00"}],
    "subtotal": "150.00",
    "deliveryFee": "29.00",
    "total": "179.00",
    "prepMinutes": 20,
    "rejectionReason": None,
    "assignedCourierId": "C01",
}


class FakeServices:
    """Answers requests from a table {(method, url): (status, json)} and records them."""

    def __init__(self) -> None:
        self.answers: dict[tuple[str, str], tuple[int, Any]] = {}
        self.requests: list[httpx.Request] = []
        self.down: list[str] = []

    def answer(self, method: str, url: str, status: int, body: Any) -> None:
        self.answers[(method, url)] = (status, body)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        base = f"{request.url.scheme}://{request.url.host}"
        if base in self.down:
            raise httpx.ConnectError("connection refused", request=request)
        key = (request.method, base + request.url.path)
        if key not in self.answers:
            return httpx.Response(404, json={"detail": "Not found in fake.", "code": "NOT_FOUND"})
        status, body = self.answers[key]
        return httpx.Response(status, json=body)


def make_client(fake: FakeServices) -> ConsoleClient:
    http = httpx.Client(transport=httpx.MockTransport(fake.handle))
    return ConsoleClient(FoodFlowApi(CATALOG, ORDERING, DELIVERY, http))


def logged_in_customer(fake: FakeServices) -> ConsoleClient:
    fake.answer("POST", ORDERING + "/customers/login", 200, CUSTOMER)
    client = make_client(fake)
    client.handle("login customer ali@example.com")
    return client


def logged_in_owner(fake: FakeServices) -> ConsoleClient:
    fake.answer("POST", CATALOG + "/owners/login", 200, {"restaurantId": "R01", "name": "Kebapçı Mehmet"})
    client = make_client(fake)
    client.handle("login owner R01 1120")
    return client


# ---------------------------------------------------------------- parsing


def test_parse_options_joins_words_until_next_option() -> None:
    options = parse_options(["--name", "Ali", "Yılmaz", "--street", "Moda", "Cad.", "5"])
    assert options == {"name": "Ali Yılmaz", "street": "Moda Cad. 5"}


def test_register_sends_one_request_and_starts_customer_session() -> None:
    fake = FakeServices()
    fake.answer("POST", ORDERING + "/customers", 201, CUSTOMER)
    client = make_client(fake)

    output = client.handle("register --name Ali Yılmaz --email ali@example.com --district Kadıköy --street Moda Cad. 5")

    assert output == "Registered Ali Yılmaz <ali@example.com>. You are logged in."
    assert client.prompt() == "customer ali@example.com > "
    assert len(fake.requests) == 1
    assert b'"street":"Moda Cad. 5"' in fake.requests[0].content


def test_bad_number_is_refused_without_calling_a_service() -> None:
    fake = FakeServices()
    client = logged_in_customer(fake)
    calls_before = len(fake.requests)

    output = client.handle("add R01-01 two")

    assert output == "Sorry: QUANTITY must be a whole number, not 'two'."
    assert len(fake.requests) == calls_before


# ----------------------------------------------------------- role switching


def test_customer_command_needs_customer_login() -> None:
    fake = FakeServices()
    client = make_client(fake)

    output = client.handle("add R01-01 1")

    assert output.startswith("Sorry: Please log in as a customer first")
    assert fake.requests == []


def test_owner_cannot_use_courier_commands_and_logout_resets_prompt() -> None:
    fake = FakeServices()
    client = logged_in_owner(fake)
    assert client.prompt() == "owner R01 > "

    assert client.handle("pickup 1001").startswith("Sorry: Please log in as a courier first")

    assert client.handle("logout") == "Logged out."
    assert client.prompt() == "> "


def test_owner_orders_go_to_the_restaurant_endpoint() -> None:
    fake = FakeServices()
    fake.answer("GET", ORDERING + "/restaurants/R01/orders", 200, [ORDER])
    client = logged_in_owner(fake)

    output = client.handle("orders")

    assert "#1001" in output
    assert "[courier: C01]" in output


# ------------------------------------------------------- friendly errors


def test_refusal_409_prints_the_service_detail() -> None:
    fake = FakeServices()
    fake.answer(
        "POST",
        ORDERING + "/customers/1/cart/items",
        409,
        {"detail": "'Künefe' is currently unavailable and cannot be added to the cart.", "code": "ITEM_UNAVAILABLE"},
    )
    client = logged_in_customer(fake)

    output = client.handle("add R01-04 1")

    assert output == "Sorry: 'Künefe' is currently unavailable and cannot be added to the cart."


def test_503_from_ordering_shows_that_delivery_is_down() -> None:
    fake = FakeServices()
    fake.answer(
        "POST",
        ORDERING + "/orders/1002/accept",
        503,
        {"detail": "Delivery service is unavailable. The order was not accepted.", "code": "SERVICE_UNAVAILABLE"},
    )
    client = logged_in_owner(fake)

    output = client.handle("accept 1002 20")

    assert output == "Sorry: Delivery service is unavailable. The order was not accepted."
    assert client.running


def test_stopped_service_gives_friendly_message_and_keeps_session() -> None:
    fake = FakeServices()
    client = logged_in_customer(fake)
    fake.down.append(ORDERING)

    output = client.handle("cart")

    assert output == "Sorry: The Ordering service is not available right now. Please try again later."
    assert client.prompt() == "customer ali@example.com > "


def test_api_error_keeps_status_and_code() -> None:
    fake = FakeServices()
    fake.answer("POST", CATALOG + "/owners/login", 400, {"detail": "Wrong PIN.", "code": "INVALID_PIN"})
    api = FoodFlowApi(CATALOG, ORDERING, DELIVERY, httpx.Client(transport=httpx.MockTransport(fake.handle)))

    try:
        api.login_owner("R01", "0000")
        assert False, "ApiError expected"
    except ApiError as error:
        assert error.status_code == 400
        assert error.code == "INVALID_PIN"
        assert error.detail == "Wrong PIN."


# ------------------------------------------------------------ cross-call


def test_accept_without_free_courier_says_order_is_waiting() -> None:
    fake = FakeServices()
    waiting = dict(ORDER)
    waiting["assignedCourierId"] = None
    fake.answer("POST", ORDERING + "/orders/1001/accept", 200, waiting)
    client = logged_in_owner(fake)

    output = client.handle("accept 1001 20")

    assert output == "Order #1001 accepted (ready in 20 min). No courier is free; the order is waiting for one."
    assert b'"restaurantId":"R01"' in fake.requests[-1].content


def test_courier_job_shows_order_receipt_from_ordering() -> None:
    fake = FakeServices()
    fake.answer("POST", DELIVERY + "/couriers/login", 200, {"id": "C01", "name": "Ahmet Kaya", "currentDistrict": "Kadıköy", "online": True, "activeOrderId": 1001})
    fake.answer("GET", DELIVERY + "/couriers/C01/job", 200, {"courierId": "C01", "activeOrderId": 1001})
    fake.answer("GET", ORDERING + "/orders/1001", 200, ORDER)
    client = make_client(fake)
    client.handle("login courier C01 1111")

    output = client.handle("job")

    assert "Order #1001  status: ACCEPTED" in output
    assert "29.00 TL" in output
