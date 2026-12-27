"""HTTP calls from the console client to the three FoodFlow services.

Owner: Ediz Sivrikaya

The client holds no business rules. Every method sends one HTTP request to the
service that owns the rule (see docs/design/i3-api-contract.md) and returns the
JSON answer. Errors become one of two exceptions so the console can print a
friendly message:

* ApiError           - the service answered with 400 / 404 / 409 / 503.
* ServiceUnavailable - the service did not answer at all (down or timeout).

GRASP: Pure Fabrication + Indirection - the console (cli.py) never touches
httpx; it only talks to this class.
"""

from __future__ import annotations

import os
from typing import Any

import httpx


class ApiError(Exception):
    """A service answered, but refused the request."""

    def __init__(self, status_code: int, detail: str, code: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.code = code


class ServiceUnavailable(Exception):
    """A service did not answer (it is stopped or too slow)."""

    def __init__(self, service_name: str) -> None:
        super().__init__(f"The {service_name} service is not available right now. Please try again later.")
        self.service_name = service_name


class FoodFlowApi:
    """One method per endpoint the console needs."""

    def __init__(
        self,
        catalog_url: str,
        ordering_url: str,
        delivery_url: str,
        http: httpx.Client,
    ) -> None:
        self._catalog_url = catalog_url
        self._ordering_url = ordering_url
        self._delivery_url = delivery_url
        self._http = http

    @classmethod
    def from_environment(cls) -> FoodFlowApi:
        """Build the client with the URLs and timeout of run.sh / docker-compose."""
        catalog_url = os.getenv("CATALOG_URL", "http://localhost:8001")
        ordering_url = os.getenv("ORDERING_URL", "http://localhost:8002")
        delivery_url = os.getenv("DELIVERY_URL", "http://localhost:8003")
        timeout = float(os.getenv("HTTP_TIMEOUT_SECONDS", "3.0"))
        return cls(catalog_url, ordering_url, delivery_url, httpx.Client(timeout=timeout))

    # ------------------------------------------------------------ Catalog (8001)

    def list_restaurants(self, cuisine: str | None, district: str | None) -> list[dict[str, Any]]:
        params = {}
        if cuisine:
            params["cuisine"] = cuisine
        if district:
            params["district"] = district
        return self._send("Catalog", self._catalog_url, "GET", "/restaurants", params=params)

    def get_menu(self, restaurant_id: str) -> dict[str, Any]:
        return self._send("Catalog", self._catalog_url, "GET", f"/restaurants/{restaurant_id}/menu")

    def login_owner(self, restaurant_id: str, pin: str) -> dict[str, Any]:
        body = {"restaurantId": restaurant_id, "pin": pin}
        return self._send("Catalog", self._catalog_url, "POST", "/owners/login", body=body)

    def add_menu_item(self, restaurant_id: str, name: str, category: str, price: str) -> dict[str, Any]:
        body = {"name": name, "category": category, "price": price}
        return self._send("Catalog", self._catalog_url, "POST", f"/restaurants/{restaurant_id}/menu", body=body)

    def change_price(self, restaurant_id: str, item_id: str, price: str) -> dict[str, Any]:
        path = f"/restaurants/{restaurant_id}/menu/{item_id}"
        return self._send("Catalog", self._catalog_url, "PATCH", path, body={"price": price})

    def set_available(self, restaurant_id: str, item_id: str, available: bool) -> dict[str, Any]:
        path = f"/restaurants/{restaurant_id}/menu/{item_id}"
        return self._send("Catalog", self._catalog_url, "PATCH", path, body={"available": available})

    # ----------------------------------------------------------- Ordering (8002)

    def register_customer(self, name: str, email: str, district: str, street: str) -> dict[str, Any]:
        body = {"name": name, "email": email, "district": district, "street": street}
        return self._send("Ordering", self._ordering_url, "POST", "/customers", body=body)

    def login_customer(self, email: str) -> dict[str, Any]:
        return self._send("Ordering", self._ordering_url, "POST", "/customers/login", body={"email": email})

    def add_to_cart(self, customer_id: int, item_id: str, quantity: int) -> dict[str, Any]:
        body = {"itemId": item_id, "quantity": quantity}
        path = f"/customers/{customer_id}/cart/items"
        return self._send("Ordering", self._ordering_url, "POST", path, body=body)

    def change_quantity(self, customer_id: int, item_id: str, quantity: int) -> dict[str, Any]:
        path = f"/customers/{customer_id}/cart/items/{item_id}"
        return self._send("Ordering", self._ordering_url, "PATCH", path, body={"quantity": quantity})

    def remove_from_cart(self, customer_id: int, item_id: str) -> dict[str, Any]:
        path = f"/customers/{customer_id}/cart/items/{item_id}"
        return self._send("Ordering", self._ordering_url, "DELETE", path)

    def clear_cart(self, customer_id: int) -> dict[str, Any]:
        return self._send("Ordering", self._ordering_url, "DELETE", f"/customers/{customer_id}/cart")

    def get_cart(self, customer_id: int) -> dict[str, Any]:
        return self._send("Ordering", self._ordering_url, "GET", f"/customers/{customer_id}/cart")

    def place_order(self, customer_id: int) -> dict[str, Any]:
        return self._send("Ordering", self._ordering_url, "POST", f"/customers/{customer_id}/orders")

    def customer_orders(self, customer_id: int) -> list[dict[str, Any]]:
        return self._send("Ordering", self._ordering_url, "GET", f"/customers/{customer_id}/orders")

    def cancel_order(self, order_id: int, customer_id: int) -> dict[str, Any]:
        path = f"/orders/{order_id}/cancel"
        return self._send("Ordering", self._ordering_url, "POST", path, body={"customerId": customer_id})

    def get_order(self, order_id: int) -> dict[str, Any]:
        return self._send("Ordering", self._ordering_url, "GET", f"/orders/{order_id}")

    def restaurant_orders(self, restaurant_id: str) -> list[dict[str, Any]]:
        return self._send("Ordering", self._ordering_url, "GET", f"/restaurants/{restaurant_id}/orders")

    def accept_order(self, order_id: int, restaurant_id: str, prep_minutes: int) -> dict[str, Any]:
        body = {"prepMinutes": prep_minutes, "restaurantId": restaurant_id}
        return self._send("Ordering", self._ordering_url, "POST", f"/orders/{order_id}/accept", body=body)

    def reject_order(self, order_id: int, restaurant_id: str, reason: str) -> dict[str, Any]:
        body = {"reason": reason, "restaurantId": restaurant_id}
        return self._send("Ordering", self._ordering_url, "POST", f"/orders/{order_id}/reject", body=body)

    def mark_ready(self, order_id: int, restaurant_id: str) -> dict[str, Any]:
        body = {"restaurantId": restaurant_id}
        return self._send("Ordering", self._ordering_url, "POST", f"/orders/{order_id}/ready", body=body)

    # ----------------------------------------------------------- Delivery (8003)

    def list_couriers(self) -> list[dict[str, Any]]:
        return self._send("Delivery", self._delivery_url, "GET", "/couriers")

    def login_courier(self, courier_id: str, pin: str) -> dict[str, Any]:
        body = {"courierId": courier_id, "pin": pin}
        return self._send("Delivery", self._delivery_url, "POST", "/couriers/login", body=body)

    def go_online(self, courier_id: str) -> dict[str, Any]:
        return self._send("Delivery", self._delivery_url, "POST", f"/couriers/{courier_id}/online")

    def go_offline(self, courier_id: str) -> dict[str, Any]:
        return self._send("Delivery", self._delivery_url, "POST", f"/couriers/{courier_id}/offline")

    def current_job(self, courier_id: str) -> dict[str, Any]:
        return self._send("Delivery", self._delivery_url, "GET", f"/couriers/{courier_id}/job")

    def pick_up(self, courier_id: str, order_id: int) -> dict[str, Any]:
        path = f"/couriers/{courier_id}/pickup/{order_id}"
        return self._send("Delivery", self._delivery_url, "POST", path)

    def deliver(self, courier_id: str, order_id: int) -> dict[str, Any]:
        path = f"/couriers/{courier_id}/deliver/{order_id}"
        return self._send("Delivery", self._delivery_url, "POST", path)

    # ------------------------------------------------------------------ helper

    def _send(
        self,
        service_name: str,
        base_url: str,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
    ) -> Any:
        """Send one request and return its JSON, or raise ApiError / ServiceUnavailable."""
        try:
            response = self._http.request(method, base_url + path, json=body, params=params)
        except httpx.TransportError:
            # Connection refused, timeout, DNS error ... the service did not answer.
            raise ServiceUnavailable(service_name)

        if response.status_code >= 400:
            detail = f"{service_name} service answered with error {response.status_code}."
            code = "UNKNOWN"
            try:
                data = response.json()
                detail = data.get("detail", detail)
                code = data.get("code", code)
            except ValueError:
                pass
            raise ApiError(response.status_code, str(detail), str(code))

        return response.json()
