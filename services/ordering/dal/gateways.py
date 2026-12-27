"""Synchronous HTTP gateways from Ordering (8002) to Catalog (8001) and Delivery (8003).

SOLID DIP & GRASP Protected Variations / Indirection (Anti-Corruption Layer):
  - This module is the ONLY place in Ordering that imports httpx or knows remote JSON shapes.
  - Translates transport errors, timeouts, and 5xx responses into ServiceUnavailableError (503).
  - Applies a bounded retry (max 2 retries with short backoff) ONLY on idempotent GET calls
    to Catalog (optional bonus). Non-idempotent POST /assignments to Delivery is NEVER retried.
"""

from __future__ import annotations

import time
from datetime import datetime

import httpx

from services.ordering.domain.errors import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from services.ordering.domain.models import (
    AssignmentResult,
    CatalogItemSnapshot,
    CatalogMenuItem,
    CatalogMenuSnapshot,
    quantize_money,
)


def _extract_error_detail(response: httpx.Response, fallback: str) -> tuple[str, str | None]:
    """Read {"detail", "code"} from a remote FastAPI error response when present."""
    try:
        payload = response.json()
        if isinstance(payload, dict):
            detail = str(payload.get("detail") or fallback)
            code = str(payload["code"]) if payload.get("code") else None
            return detail, code
    except ValueError:
        pass
    return fallback, None


def _raise_for_client_error(response: httpx.Response, service_name: str) -> None:
    """Map remote 4xx errors into Ordering domain exceptions without leaking HTTP details."""
    fallback = f"{service_name} service refused the request (HTTP {response.status_code})."
    detail, code = _extract_error_detail(response, fallback)
    if response.status_code == 404:
        raise NotFoundError(detail, code=code)
    if response.status_code == 409:
        raise ConflictError(detail, code=code)
    if response.status_code == 400:
        raise ValidationError(detail, code=code)
    raise ServiceUnavailableError(
        f"{service_name} service returned unexpected status {response.status_code}."
    )


class HttpxCatalogGateway:
    """httpx adapter implementing CatalogGateway with timeout and bounded GET retry."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout_seconds: float = 3.0,
        max_retries: int = 2,
        retry_delays: tuple[float, ...] = (0.1, 0.2),
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._max_retries = max(0, max_retries)
        self._retry_delays = retry_delays
        self._injected_client = client

    def get_item_with_restaurant(self, item_id: str) -> CatalogItemSnapshot:
        """Fetch live item and parent restaurant metadata via GET /items/{itemId}."""
        response = self._get_with_retry(f"/items/{item_id.strip()}")
        if response.status_code != 200:
            _raise_for_client_error(response, "Catalog")
        data = response.json()
        item = data["item"]
        return CatalogItemSnapshot(
            restaurant_id=str(data["restaurantId"]),
            restaurant_name=str(data["restaurantName"]),
            restaurant_district=str(data["restaurantDistrict"]),
            minimum_basket=quantize_money(data["minimumBasket"]),
            restaurant_open=bool(data["open"]),
            item_id=str(item["id"]),
            item_name=str(item["name"]),
            category=str(item["category"]),
            price=quantize_money(item["price"]),
            available=bool(item["available"]),
        )

    def get_restaurant_menu(self, restaurant_id: str) -> CatalogMenuSnapshot:
        """Fetch live restaurant menu and open flag via GET /restaurants/{id}/menu."""
        response = self._get_with_retry(f"/restaurants/{restaurant_id.strip()}/menu")
        if response.status_code != 200:
            _raise_for_client_error(response, "Catalog")
        data = response.json()
        items = [
            CatalogMenuItem(
                item_id=str(raw["id"]),
                name=str(raw["name"]),
                category=str(raw["category"]),
                price=quantize_money(raw["price"]),
                available=bool(raw["available"]),
            )
            for raw in data.get("items", [])
        ]
        return CatalogMenuSnapshot(
            restaurant_id=str(data["restaurantId"]),
            restaurant_name=str(data["restaurantName"]),
            restaurant_district=str(data["district"]),
            minimum_basket=quantize_money(data["minimumBasket"]),
            restaurant_open=bool(data["open"]),
            items=items,
        )

    def is_restaurant_open(self, restaurant_id: str, at: datetime | None = None) -> bool:
        """Check whether a restaurant is open via GET /restaurants/{id}/open."""
        params = {"at": at.isoformat(timespec="minutes")} if at is not None else None
        response = self._get_with_retry(f"/restaurants/{restaurant_id.strip()}/open", params=params)
        if response.status_code != 200:
            _raise_for_client_error(response, "Catalog")
        return bool(response.json()["open"])

    def _get_with_retry(
        self,
        path: str,
        params: dict[str, str] | None = None,
    ) -> httpx.Response:
        """Execute an idempotent GET with bounded retry on transport errors or 5xx responses."""
        attempts = self._max_retries + 1
        for attempt in range(attempts):
            try:
                response = self._send_get(path, params=params)
                if response.status_code < 500:
                    return response
            except httpx.HTTPError:
                response = None

            if attempt < self._max_retries:
                delay = self._retry_delays[min(attempt, len(self._retry_delays) - 1)]
                if delay > 0:
                    time.sleep(delay)

        raise ServiceUnavailableError(
            "Catalog service is unavailable. Please try again later.",
            code="CATALOG_UNAVAILABLE",
        )

    def _send_get(self, path: str, params: dict[str, str] | None = None) -> httpx.Response:
        if self._injected_client is not None:
            return self._injected_client.get(path, params=params, timeout=self._timeout)
        with httpx.Client(base_url=self._base_url, timeout=self._timeout) as client:
            return client.get(path, params=params)


class HttpxDeliveryGateway:
    """httpx adapter implementing DeliveryGateway (strict timeout, NO blind retries on POST)."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout_seconds: float = 3.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._injected_client = client

    def request_assignment(
        self,
        order_id: int,
        restaurant_district: str,
        customer_district: str,
    ) -> AssignmentResult:
        """Ask Delivery (8003) to assign a courier or enqueue the order via POST /assignments."""
        payload = {
            "orderId": order_id,
            "restaurantDistrict": restaurant_district,
            "customerDistrict": customer_district,
        }
        try:
            response = self._send_post("/assignments", payload)
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "Delivery service is unavailable. Order remains PLACED; please try again later.",
                code="DELIVERY_UNAVAILABLE",
            ) from exc

        if response.status_code >= 500:
            raise ServiceUnavailableError(
                "Delivery service is unavailable. Order remains PLACED; please try again later.",
                code="DELIVERY_UNAVAILABLE",
            )
        if response.status_code != 200:
            _raise_for_client_error(response, "Delivery")

        data = response.json()
        raw_courier = data.get("courierId")
        return AssignmentResult(
            order_id=int(data["orderId"]),
            courier_id=str(raw_courier) if raw_courier is not None else None,
            status=str(data["status"]),
        )

    def _send_post(self, path: str, payload: dict[str, object]) -> httpx.Response:
        if self._injected_client is not None:
            return self._injected_client.post(path, json=payload, timeout=self._timeout)
        with httpx.Client(base_url=self._base_url, timeout=self._timeout) as client:
            return client.post(path, json=payload)
